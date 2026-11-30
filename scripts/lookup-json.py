#!/usr/bin/env python3
"""Return one offline dictionary lookup as JSON for the QML panel.

Usage: python3 lookup-json.py QUERY [--entry-id ID]
       python3 lookup-json.py --check-db
The database is the one built by build-db.py, or KANJI_LOOKUP_DB when set.
"""

import argparse
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
import unicodedata
from urllib.parse import quote


RESULT_LIMIT = 25
CANDIDATE_LIMIT = 500
# English gloss search narrows with a LIKE scan first, so its candidate
# limit is separate and much larger (see find_english).
ENGLISH_CANDIDATE_LIMIT = 5000
KANJI_LIMIT = 32
QUERY_LIMIT = 4096
# Every word-row query selects the same columns: the v2 schema carries
# the dictionary source, tag codes and structured extras (examples,
# notes) alongside the searchable text.
WORD_COLUMNS = "id, kanji, reading, glosses, reading_rules, source, tags, extra"
# find_embedded's SQL pre-filter is a superset of the Python check, so
# it only needs enough distinct query characters to narrow the scan.
EMBEDDED_CHAR_LIMIT = 64


def alternatives(value):
    return [part for part in (value or "").split(";") if part]


def is_ideograph(char):
    return unicodedata.name(char, "").startswith((
        "CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH"
    ))


def ideographs(text):
    """At most KANJI_LIMIT distinct CJK ideographs, in source order."""
    seen, result = set(), []
    for char in text:
        if is_ideograph(char) and char not in seen:
            seen.add(char)
            result.append(char)
            if len(result) == KANJI_LIMIT:
                break
    return result


def is_kana(char):
    return unicodedata.name(char, "").startswith(("HIRAGANA", "KATAKANA"))


def has_japanese(text):
    return any(is_ideograph(char) or is_kana(char) for char in text)


def fix_one_vs_prolonged(query):
    """OCR swaps kanji 一 and the look-alike prolonged-sound mark ー (ー生懸命,
    ラ一メン). Context-blind — legitimate words keep them adjacent too (コーヒー豆,
    一ヶ月) — so only trust the variant when it matches the dictionary and the
    original does not."""
    out = []
    for i, char in enumerate(query):
        near = [query[j] for j in (i - 1, i + 1) if 0 <= j < len(query)]
        if char == "ー" and any(is_ideograph(c) for c in near):
            out.append("一")
        elif char == "一" and any(
                unicodedata.name(c, "").startswith("KATAKANA") for c in near):
            out.append("ー")
        else:
            out.append(char)
    return "".join(out)


def like_literal(text):
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def empty_result(query):
    return {"query": query, "matchKind": "none", "main": None,
            "kanji": [], "related": []}


def load_jlpt_levels():
    """Optional modern JLPT estimates, independent of KANJIDIC grade."""
    path = Path(__file__).resolve().parents[1] / "resources" / "jlpt-levels.json"
    try:
        with path.open(encoding="utf-8") as source:
            levels = json.load(source)
    except (OSError, ValueError):
        return {}
    if not isinstance(levels, dict):
        return {}
    return {char: level for char, level in levels.items()
            if isinstance(char, str) and len(char) == 1
            and type(level) is int and 1 <= level <= 5}


class KanjiResolver:
    def __init__(self, con):
        self.con = con
        self.cache = {}
        self.jlpt_levels = load_jlpt_levels()

    def one(self, char):
        if char not in self.cache:
            row = self.con.execute(
                'SELECT char, meanings, "on", kun, strokes, grade, freq FROM kanji WHERE char = ?',
                (char,),
            ).fetchone()
            if row is None:
                self.cache[char] = {
                    "char": char, "meanings": "", "on": "", "kun": "",
                    "strokes": None, "grade": None, "freq": None,
                    "jlpt": self.jlpt_levels.get(char),
                    "unavailable": True,
                }
            else:
                self.cache[char] = {
                    "char": row["char"], "meanings": row["meanings"] or "",
                    "on": row["on"] or "", "kun": row["kun"] or "",
                    "strokes": row["strokes"], "grade": row["grade"],
                    "freq": row["freq"],
                    "jlpt": self.jlpt_levels.get(char),
                }
        return self.cache[char]

    def in_text(self, text):
        return [self.one(char) for char in ideographs(text)]


def word_object(row, query, resolver):
    spellings = alternatives(row["kanji"])
    readings = alternatives(row["reading"])
    rules = json.loads(row["reading_rules"] or "{}")

    def applies(reading, spelling):
        allowed = rules.get(reading, ["*"])
        return "*" in allowed or spelling in allowed

    if query in readings and query not in spellings:
        reading = query
        term = next((part for part in spellings if applies(reading, part)), query)
    elif spellings:
        term = query if query in spellings else spellings[0]
        reading = next((part for part in readings if applies(part, term)), "")
    else:
        reading = query if query in readings else (readings[0] if readings else "")
        term = reading
    try:
        extra = json.loads(row["extra"] or "{}")
    except ValueError:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    return {
        "id": str(row["id"]), "term": term, "reading": reading,
        "glosses": row["glosses"] or "", "spellings": spellings,
        "readings": readings, "kanji": resolver.in_text(term),
        "source": row["source"] or "", "tags": row["tags"] or "",
        "examples": extra.get("examples") or [],
        "notes": extra.get("notes") or [],
        # Filled in by attach_meta after the search: pitch position
        # (0 = flat), per-source frequency ranks, word JLPT level.
        "pitch": None, "freq": {}, "jlpt": None,
    }


def attach_meta(con, words):
    """Attach pitch, frequency and JLPT level from term_meta to the
    word objects, in one query for all of them. A meta row matches its
    word's (term, reading); rows stored with an empty reading (frequency
    lists that give no reading, e.g. JPDB's の) match any reading of
    that term, with an exact-reading row winning over the fallback."""
    pairs = [(word["term"], word["reading"]) for word in words]
    if not pairs:
        return
    terms = sorted({term for term, _ in pairs})
    placeholders = ", ".join("?" for _ in terms)
    by_pair = {}
    fallback = {}
    for row in con.execute(
            f"SELECT term, reading, source, kind, value FROM term_meta WHERE term IN ({placeholders})",
            terms):
        try:
            value = json.loads(row["value"])
        except ValueError:
            continue
        if not isinstance(value, dict):
            continue
        key = (row["term"], row["reading"])
        if row["reading"]:
            by_pair.setdefault(key, []).append((row["source"], row["kind"], value))
        else:
            fallback.setdefault(row["term"], []).append((row["source"], row["kind"], value))
    for word in words:
        entries = by_pair.get((word["term"], word["reading"])) \
            or fallback.get(word["term"], [])
        for source, kind, value in entries:
            if kind == "pitch" and isinstance(value.get("position"), int):
                word["pitch"] = value["position"]
            elif kind == "freq" and isinstance(value.get("rank"), int):
                word["freq"][source] = {"rank": value["rank"],
                                        "display": value.get("display") or str(value["rank"])}
            elif kind == "jlpt" and isinstance(value.get("level"), int):
                word["jlpt"] = value["level"]


def find_exact(con, query):
    rows = con.execute(
        f"""SELECT {WORD_COLUMNS} FROM words
           WHERE instr(';' || COALESCE(kanji, '') || ';', ';' || ? || ';') > 0
              OR instr(';' || COALESCE(reading, '') || ';', ';' || ? || ';') > 0
           ORDER BY CASE WHEN instr(';' || COALESCE(kanji, '') || ';',
                                    ';' || ? || ';') > 0 THEN 0 ELSE 1 END, id
           LIMIT ?""",
        (query, query, query, CANDIDATE_LIMIT),
    ).fetchall()
    # The WHERE clause guarantees every row is a whole-alternative match and the
    # ORDER BY puts kanji matches before reading matches, then id — rows[0]
    # is the best exact match.
    return rows[0] if rows else None


def direct_rank(row, query):
    spellings = alternatives(row["kanji"])
    readings = alternatives(row["reading"])
    if query in spellings:
        return (0, len(query), row["id"])
    if query in readings:
        return (1, len(query), row["id"])
    lengths = [len(part) for part in spellings + readings if query in part]
    return (2, min(lengths), row["id"]) if lengths else None


def find_direct(con, query, exclude_id=None):
    # SQL limits the scan result; Python verifies whole alternatives, so a
    # substring spanning a semicolon cannot appear as a dictionary match.
    pattern = like_literal(query)
    rows = con.execute(
        f"""SELECT {WORD_COLUMNS} FROM words
           WHERE kanji LIKE ? ESCAPE '\\' OR reading LIKE ? ESCAPE '\\'
           ORDER BY CASE
             WHEN instr(';' || COALESCE(kanji, '') || ';', ';' || ? || ';') > 0 THEN 0
             WHEN instr(';' || COALESCE(reading, '') || ';', ';' || ? || ';') > 0 THEN 1
             ELSE 2 END,
             length(COALESCE(kanji, '')) + length(COALESCE(reading, '')), id
           LIMIT ?""",
        (pattern, pattern, query, query, CANDIDATE_LIMIT),
    ).fetchall()
    ranked = [(direct_rank(row, query), row) for row in rows if row["id"] != exclude_id]
    ranked = [(rank, row) for rank, row in ranked if rank is not None]
    ranked.sort(key=lambda pair: pair[0])
    return [row for _, row in ranked[:RESULT_LIMIT]]


def gloss_entries(glosses):
    """(sense index, gloss index, text) for every English gloss, in
    dictionary order: senses are joined with " | ", glosses inside a
    sense with ", " (see build-db.py)."""
    entries = []
    for sense_index, sense in enumerate((glosses or "").split(" | ")):
        for gloss_index, part in enumerate(sense.split(",")):
            text = part.strip()
            if text:
                entries.append((sense_index, gloss_index, text))
    return entries


NO_FREQ_RANK = 10 ** 9


def freq_key(meta):
    """Frequency sort key as a (JPDB rank, BCCWJ rank) pair, with
    NO_FREQ_RANK where a list has no row for the word. Ranks from
    different lists are not comparable: BCCWJ counts a surface form
    everywhere it appears, so a single kanji scores absurdly well
    (日 is BCCWJ #106 because dates and compounds contain it), while
    JPDB ranks the word itself (日-as-にち is #2901, 日本 is #803).
    Compare JPDB first; BCCWJ only breaks ties among words JPDB
    does not list. A word with no frequency data at all sorts after
    any ranked word."""
    freq = (meta or {}).get("freq") or {}

    def rank(source):
        entry = freq.get(source)
        if isinstance(entry, dict) and isinstance(entry.get("rank"), int):
            return entry["rank"]
        return NO_FREQ_RANK

    return (rank("jpdb"), rank("bccwj"))


def headword_key(row):
    """(term, reading) of a row's first spelling and reading."""
    spellings = alternatives(row["kanji"])
    readings = alternatives(row["reading"])
    return (spellings[0] if spellings else "",
            readings[0] if readings else "")


def dedupe_key(row):
    """(term, reading, glosses): two rows are the same dictionary
    entry only when all three match. Yomitan does not dedupe by
    default — its default result mode shows each dictionary's entry
    separately — so neither do we: rows that share a headword but
    list different senses (漢字 "kanji" vs "Chinese character") or
    a different reading (日本 にほん vs にっぽん) are different
    entries and both stay. Only the same entry imported twice
    (Jitendex and JMdict both carry it) collapses."""
    term, reading = headword_key(row)
    return (term, reading, row["glosses"] or "")


def dedupe_rows(rows, exclude=None):
    """Collapse rows that are the same entry (see dedupe_key),
    keeping the first — callers pass rows best-first. Optionally
    drop one entry outright (the main word's twin)."""
    seen = {exclude} if exclude is not None else set()
    out = []
    for row in rows:
        key = dedupe_key(row)
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def jlpt_key(meta):
    """Sort key for the word's JLPT level: N5 (level 5) is the most basic
    word, so it sorts first; a missing level sorts after every level."""
    level = meta.get("jlpt") if meta else None
    return -level if isinstance(level, int) else 0


def english_rank(row, query, meta=None):
    """Rank a row by its best English gloss match: an exact whole gloss,
    then a gloss starting with the query as a whole word, then a gloss
    containing it as a whole word. Returns None when no gloss matches,
    so a substring spanning glosses (or inside a longer word) never
    counts — "hell" must not match "hello", "cat" must not match
    "catch".
    Ties break by where the match sits: an earlier sense beats a later
    one ("hello" is 今日は's first gloss but どうも's sixth), then by how
    common the word is — JPDB frequency rank first, then BCCWJ, then
    JLPT level (N5 first). A common word beats a rare one with an
    equally good gloss match ("who" is 誰, JPDB #199, not 何者,
    JPDB #1675). Only then by a fuller matching sense — a native word
    usually lists several English equivalents (火 "fire, flame, blaze")
    where a katakana loanword lists just the one borrowed meaning
    (ファイア "fire"). Then shorter gloss, then entry id."""
    wanted = query.lower()
    entries = gloss_entries(row["glosses"])
    per_sense = {}
    for sense_index, _, _ in entries:
        per_sense[sense_index] = per_sense.get(sense_index, 0) + 1
    best = None
    for sense_index, gloss_index, gloss in entries:
        text = gloss.lower()
        if text == wanted:
            kind = 0
        elif (text.startswith(wanted) and len(text) > len(wanted)
                and not text[len(wanted)].isalnum()):
            kind = 1
        elif re.search(r"\b" + re.escape(wanted) + r"\b", text):
            kind = 2
        else:
            continue
        rank = (kind, sense_index, gloss_index, freq_key(meta),
                jlpt_key(meta), -per_sense[sense_index],
                len(text), row["id"])
        if best is None or rank < best:
            best = rank
    return best


def find_english(con, query):
    # SQL narrows the scan; Python verifies whole-gloss matches, so a
    # substring spanning two glosses cannot appear as a match. LIKE is
    # case-insensitive for ASCII in SQLite, so "HELLO" finds "hello".
    # The candidate limit is far above the Japanese one: a common English
    # word matches hundreds of glosses ("fire" matches 816), and cutting
    # the scan at 500 could drop the best entry before it is ranked.
    pattern = like_literal(query)
    rows = con.execute(
        f"""SELECT {WORD_COLUMNS} FROM words
           WHERE glosses LIKE ? ESCAPE '\\'
           LIMIT ?""",
        (pattern, ENGLISH_CANDIDATE_LIMIT),
    ).fetchall()
    # Frequency and JLPT break ties between equally good gloss matches,
    # so a common word beats a rare one. The meta key is the headword +
    # first reading — the same pair word_object resolves to for an
    # English query — with empty-reading frequency rows as fallback.
    metas = []
    for row in rows:
        spellings = alternatives(row["kanji"])
        readings = alternatives(row["reading"])
        metas.append({"term": spellings[0] if spellings else "",
                      "reading": readings[0] if readings else "",
                      "pitch": None, "freq": {}, "jlpt": None})
    attach_meta(con, metas)
    ranked = [(english_rank(row, query, meta), row)
              for row, meta in zip(rows, metas)]
    ranked = [(rank, row) for rank, row in ranked if rank is not None]
    ranked.sort(key=lambda pair: pair[0])
    # One entry per identical row: the same JMdict entry imported by
    # both Jitendex and JMdict is one word, not two results. Only
    # exact duplicates collapse (see dedupe_key) — different senses
    # or readings of a word are different entries and both stay.
    seen = set()
    grouped = []
    for rank, row in ranked:
        key = dedupe_key(row)
        if key in seen:
            continue
        seen.add(key)
        grouped.append((rank, row))
    # A one-character term inside another equally good match is
    # usually that word's abbreviation (日 of 日本, 中 of 中国),
    # not the word itself — and the frequency lists cannot tell
    # them apart, because they rank the reading, not the sense
    # (中/ちゅう is JPDB #303 as "middle", not as "China"). An
    # abbreviation must not outrank its full form, so it inherits
    # the full form's frequency (and ties break for the full form);
    # otherwise it keeps its own place, so it still shows up in
    # the results instead of being pushed out of them.
    tiers = {}
    for rank, row in grouped:
        tiers.setdefault(rank[:3], []).append((headword_key(row)[0], rank[3]))
    adjusted = []
    for rank, row in grouped:
        term = headword_key(row)[0]
        containing = [freq for other, freq in tiers[rank[:3]]
                      if other != term and term in other]
        if len(term) == 1 and containing:
            eff_freq = max(rank[3], min(containing))
            adjusted.append((rank[:3] + (eff_freq, 1) + rank[4:], row))
        else:
            adjusted.append((rank[:3] + (rank[3], 0) + rank[4:], row))
    adjusted.sort(key=lambda pair: pair[0])
    return [row for _, row in adjusted[:RESULT_LIMIT]]


def find_embedded(con, query):
    """OCR sentence fallback: find dictionary forms literally inside query.
    A SQL pre-filter narrows the scan to rows whose kanji contains any
    query ideograph or whose reading contains any query character — a
    superset of the Python check below, so results are identical to a
    full scan. The pre-filter fetches only id, kanji and reading (the
    glosses and extras are the bulk of the table); full rows are
    fetched afterwards, for the winners only."""
    chars = []
    seen = set()
    for char in query:
        if (is_ideograph(char) or is_kana(char)) and char not in seen:
            seen.add(char)
            chars.append(char)
            if len(chars) >= EMBEDDED_CHAR_LIMIT:
                break
    if not chars:
        return []
    where = " OR ".join(
        "(kanji LIKE ? ESCAPE '\\' OR reading LIKE ? ESCAPE '\\')" for _ in chars)
    patterns = []
    for char in chars:
        patterns.extend([like_literal(char), like_literal(char)])
    ranked = []
    for row in con.execute(
            f"SELECT id, kanji, reading FROM words WHERE {where}", patterns):
        spellings = alternatives(row["kanji"])
        # Ignore one-character matches, not whole entries: kana-only words and
        # longer alternate spellings still belong in the sentence results.
        spelling_matches = [part for part in spellings if len(part) >= 2 and part in query]
        reading_matches = [part for part in alternatives(row["reading"])
                           if len(part) >= 2 and part in query]
        if spelling_matches:
            ranked.append(((0, -max(map(len, spelling_matches)), row["id"]), row["id"]))
        elif reading_matches:
            ranked.append(((1, -max(map(len, reading_matches)), row["id"]), row["id"]))
    ranked.sort(key=lambda pair: pair[0])
    winners = [row_id for _, row_id in ranked[:RESULT_LIMIT]]
    if not winners:
        return []
    placeholders = ", ".join("?" for _ in winners)
    rows = con.execute(
        f"SELECT {WORD_COLUMNS} FROM words WHERE id IN ({placeholders})",
        winners).fetchall()
    by_id = {row["id"]: row for row in rows}
    return [by_id[row_id] for row_id in winners if row_id in by_id]


def append_unseen(target, candidates, seen):
    for row in candidates:
        if len(target) >= RESULT_LIMIT:
            break
        if row["id"] not in seen:
            target.append(row)
            seen.add(row["id"])


def fill_shared_kanji(con, term, seen, remaining):
    chars = ideographs(term)
    if not chars or remaining <= 0:
        return []
    # This runs only for a focused entry and keeps candidate materialization
    # bounded even for common characters with thousands of compounds.
    where = " OR ".join("kanji LIKE ? ESCAPE '\\'" for _ in chars)
    score = " + ".join("(CASE WHEN kanji LIKE ? ESCAPE '\\' THEN 1 ELSE 0 END)"
                       for _ in chars)
    patterns = [like_literal(char) for char in chars]
    rows = con.execute(
        f"""SELECT {WORD_COLUMNS} FROM words WHERE {where}
            ORDER BY ({score}) DESC,
                     length(COALESCE(kanji, '')) + length(COALESCE(reading, '')), id
            LIMIT ?""",
        patterns + patterns + [CANDIDATE_LIMIT],
    ).fetchall()
    wanted = set(chars)
    ranked = []
    for row in rows:
        if row["id"] in seen:
            continue
        spellings = alternatives(row["kanji"])
        shared_lengths = [(len(set(ideographs(part)) & wanted), len(part))
                          for part in spellings]
        shares = max((count for count, _ in shared_lengths), default=0)
        if shares:
            shortest = min(length for count, length in shared_lengths if count == shares)
            ranked.append(((-shares, shortest, row["id"]), row))
    ranked.sort(key=lambda pair: pair[0])
    return [row for _, row in ranked[:remaining]]


def lookup(con, query, entry_id=None):
    result = empty_result(query)
    if not query:
        return result
    resolver = KanjiResolver(con)
    english_extra = []
    english_main = False
    if entry_id is not None:
        main_row = con.execute(
            f"SELECT {WORD_COLUMNS} FROM words WHERE id = ?", (entry_id,)
        ).fetchone()
        if main_row is None:
            result["kanji"] = resolver.in_text(query)
            return result
    else:
        main_row = find_exact(con, query)
        if main_row is None:
            variant = fix_one_vs_prolonged(query)
            if variant != query:
                candidate = find_exact(con, variant)
                if candidate is not None:
                    query = variant
                    main_row = candidate
        # English (Latin-script) queries: the glosses column already holds
        # the English meanings, so no rebuild is needed. Only when the
        # query has no Japanese characters at all and no Japanese entry
        # matched, so Japanese behaviour is unchanged.
        if main_row is None and not has_japanese(query):
            english_rows = find_english(con, query)
            if english_rows:
                main_row = english_rows[0]
                english_extra = english_rows[1:]
                english_main = True

    if main_row is not None:
        main = word_object(main_row, query, resolver)
        is_reading_match = (entry_id is None and query not in main["spellings"]
                            and query in main["readings"])
        result["matchKind"] = ("english" if english_main else
                               "reading" if is_reading_match else "exact")
        result["main"] = main
        result["kanji"] = main["kanji"]
        focus = main["term"]
        related = []
        seen = {main_row["id"]}
        if entry_id is None:
            # Reading homophones need not share any character with main.term.
            homophones = [row for row in find_direct(con, query, main_row["id"])
                          if query in alternatives(row["reading"])]
            append_unseen(related, homophones, seen)
        if english_main:
            # The other English matches are the point of the search; the
            # compounds of the main word come after them, not before.
            append_unseen(related, english_extra, seen)
        if len(related) < RESULT_LIMIT:
            append_unseen(related, find_direct(con, focus, main_row["id"]), seen)
        if len(related) < RESULT_LIMIT:
            append_unseen(related, fill_shared_kanji(
                con, focus, seen, RESULT_LIMIT - len(related)), seen)
    else:
        result["kanji"] = resolver.in_text(query)
        related = find_direct(con, query)
        if related:
            result["matchKind"] = "partial"
        elif len(query) > 4:
            related = find_embedded(con, query)
            if related:
                result["matchKind"] = "embedded"

    # Exact duplicates here too: compounds and shared-kanji fills can
    # return the twin of the main word (or of each other) from another
    # dictionary. Only identical entries collapse (see dedupe_key).
    main_key = dedupe_key(main_row) if main_row is not None else None
    related = dedupe_rows(related, exclude=main_key)

    result["related"] = []
    for row in related:
        original_rank = direct_rank(row, query)
        display_query = (query if original_rank is not None and original_rank[0] < 2
                         else (focus if main_row else query))
        result["related"].append(word_object(row, display_query, resolver))
    attach_meta(con, ([result["main"]] if result["main"] else []) + result["related"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", metavar="QUERY", nargs="?")
    parser.add_argument("--entry-id", metavar="ID")
    parser.add_argument("--check-db", action="store_true", help="check dictionary schema without a lookup")
    args = parser.parse_args()
    if args.query is None and not args.check_db:
        parser.error("QUERY is required unless --check-db is used")
    if args.query == "" and not args.check_db:
        print(json.dumps(empty_result(args.query), ensure_ascii=False,
                         separators=(",", ":")))
        return 0
    if not args.check_db and len(args.query) > QUERY_LIMIT:
        print(f"Text is too long. Select up to {QUERY_LIMIT} characters.", file=sys.stderr)
        return 2
    db = os.environ.get("KANJI_LOOKUP_DB") or os.path.expanduser(
        "~/.local/share/kanji-lookup/jmdict.db")
    if not os.path.isfile(db):
        print("DB_MISSING", file=sys.stderr)
        return 2
    try:
        # Read-only mode prevents SQLite from making an empty DB for a typo.
        con = sqlite3.connect("file:" + quote(os.path.abspath(db)) + "?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            columns = {row["name"] for row in con.execute("PRAGMA table_info(words)")}
            if not {"source", "tags", "extra"}.issubset(columns):
                print("DB_OUTDATED", file=sys.stderr)
                return 2
            has_meta = con.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('term_meta', 'meta')"
            ).fetchone()[0] == 2
            version = None
            if has_meta:
                row = con.execute(
                    "SELECT value FROM meta WHERE key='schema_version'").fetchone()
                version = row[0] if row else None
            if not has_meta or version != "2":
                print("DB_OUTDATED", file=sys.stderr)
                return 2
            if args.check_db:
                return 0
            result = lookup(con, args.query, args.entry_id)
        finally:
            con.close()
    except sqlite3.Error as exc:
        print(f"kanji-lookup: database error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
