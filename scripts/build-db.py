#!/usr/bin/env python3
"""Build the Kanji Lookup offline dictionary DB from Yomitan dictionaries.

Downloads the Yomitan-format dictionaries Yomitan itself recommends
(Jitendex, JMdict, JMnedict, KANJIDIC, JPDB frequency, BCCWJ frequency),
plus the two community companions Yomitan users add for the same popup:
JLPT word levels (stephenmk/yomitan-jlpt-vocab) and Kanjium pitch accent
(mifunetoshiro/kanjium). Zips are cached in
~/.local/share/kanji-lookup/src/ (skipped if already present), then
compiled into one SQLite DB at ~/.local/share/kanji-lookup/jmdict.db.

Which dictionaries are installed is chosen with scripts/pick-dictionaries.sh
and remembered in ~/.local/share/kanji-lookup/dictionaries.json; the
builder only downloads and imports the selected ones (default: all).

Schema (version 2 — no migration: the old jmdict-simplified DB is simply
rebuilt, and lookup-json.py reports DB_OUTDATED for it):

    words(id INTEGER PRIMARY KEY, kanji TEXT, reading TEXT, glosses TEXT,
          reading_rules TEXT, source TEXT, seq INTEGER, tags TEXT,
          extra TEXT)
      One row per dictionary entry, merged by JMdict sequence: Yomitan
      ships one term entry per (expression, reading) pair, so the
      spellings/readings of one sequence are joined with ";" exactly like
      the old format, and reading_rules is rebuilt from the pairs
      themselves (a reading only lists the spellings it actually occurs
      with). Jitendex is the primary word source; JMdict only fills
      sequences Jitendex lacks; JMnedict names are separate rows.
      glosses is "sense1, gloss, gloss | sense2, ..." (same shape as
      before), tags is space-separated tag codes (part of speech, misc,
      name type), extra is JSON {"examples": [{"ja", "en"}], "notes": [...]}.
      Jitendex redirect entries (variant spellings pointing at a
      canonical entry) become words rows carrying the target's
      definitions, with a "Variant of <target>" note; entries that
      define themselves only in an info-gloss box (iteration marks)
      use that text as the sense.
    kanji(char TEXT PRIMARY KEY, meanings TEXT, "on" TEXT, kun TEXT,
          strokes INTEGER, grade INTEGER, freq INTEGER)
    term_meta(term TEXT, reading TEXT, source TEXT, kind TEXT, value TEXT,
              PRIMARY KEY(term, reading, source, kind))
      kind is "freq" (value {"rank", "display"}), "jlpt" (value
      {"level": 1..5}) or "pitch" (value {"position": 0..n}, 0 = flat).
      Frequency files are rank-ordered and first-wins: for JPDB the first
      entry per (term, reading) is the word-form rank and later ones are
      the kana-form rank (displayValue ending in ㋕); for BCCWJ the first
      is the better (lower) of the SUW/LUW ranks.
    meta(key TEXT PRIMARY KEY, value TEXT)
      schema_version, selection, dictionaries (per-source revision/size),
      built_at.

Bank files are parsed streaming (iter_json_array): the JSON is read in
chunks and decoded one entry at a time, so peak memory is one chunk plus
one entry regardless of how big a release grows (the BCCWJ meta bank
alone is ~1M entries).

All dictionary data is CC BY-SA 4.0 (JMdict/JMnedict/KANJIDIC © EDRDG,
Jitendex © Stephen Kraus, Kanjium © Uros O.) — see LICENSE-EDRDG and the
README attribution. No Yomitan code is used here: the importer was
written from the documented dictionary format
(https://github.com/yomidevs/yomitan/blob/master/docs/making-yomitan-dictionaries.md)
and the JSON schemas in the same repository.
Stdlib only: codecs, json, sqlite3, subprocess, urllib, zipfile.
"""
import codecs
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import zipfile

SCHEMA_VERSION = "2"
JMDICT_YOMITAN_REPO = "yomidevs/jmdict-yomitan"
# Largest legit asset today is the ~39 MB Jitendex zip / 38 MB Kanjium
# sqlite; caps exist so a huge or zip-bomb release asset cannot exhaust
# disk or RAM. Generous headroom.
MAX_ZIP_BYTES = 256 * 1024 * 1024
MAX_JSON_BYTES = 1024 * 1024 * 1024
# Real entries are a few KB; bounds one buffered element so a single huge
# value cannot balloon memory even under the JSON cap.
MAX_ENTRY_BYTES = 16 * 1024 * 1024
READ_CHUNK = 1 << 16
SHARE = os.path.expanduser("~/.local/share/kanji-lookup")
SRC = os.path.join(SHARE, "src")
DB = os.path.join(SHARE, "jmdict.db")
SELECTION_FILE = os.path.join(SHARE, "dictionaries.json")

# The dictionaries, in import order. "kind" is what the builder does
# with the file: "terms" (term banks -> words), "kanji" (kanji banks),
# "meta" (term_meta banks -> term_meta), "pitch" (Kanjium sqlite).
# Sizes are the downloads measured 2026-11-30; the picker shows them.
SOURCES = [
    {"id": "jitendex", "title": "Jitendex",
     "desc": "Improved JMdict: words, example sentences, notes",
     "size": "39 MB", "kind": "terms",
     "url": "https://github.com/stephenmk/stephenmk.github.io/releases/latest/download/jitendex-yomitan.zip"},
    {"id": "jmdict", "title": "JMdict (English)",
     "desc": "JMdict words Jitendex does not have",
     "size": "15 MB", "kind": "terms", "repo_asset": "JMdict_english_without_proper_names.zip"},
    {"id": "jmnedict", "title": "JMnedict",
     "desc": "Person, place and organisation names",
     "size": "11 MB", "kind": "terms", "repo_asset": "JMnedict.zip"},
    {"id": "kanjidic", "title": "KANJIDIC",
     "desc": "Kanji readings, meanings, grade, strokes",
     "size": "0.7 MB", "kind": "kanji", "repo_asset": "KANJIDIC_english.zip"},
    {"id": "jpdb", "title": "JPDB frequency",
     "desc": "Word frequency ranks (jpdb.io media corpus)",
     "size": "6 MB", "kind": "meta",
     "url": "https://github.com/Kuuuube/yomitan-dictionaries/raw/main/dictionaries/JPDB_v2.2_Frequency_Kana_2024-10-13.zip"},
    {"id": "bccwj", "title": "BCCWJ frequency",
     "desc": "Word frequency ranks (written Japanese corpus)",
     "size": "19 MB", "kind": "meta",
     "url": "https://github.com/Kuuuube/yomitan-dictionaries/raw/main/dictionaries/BCCWJ_SUW_LUW_combined.zip"},
    {"id": "jlpt", "title": "JLPT word levels",
     "desc": "JLPT N5–N1 levels for words (community lists)",
     "size": "0.1 MB", "kind": "meta",
     "url": "https://github.com/stephenmk/yomitan-jlpt-vocab/releases/download/2025.08.01.0/jlpt.zip"},
    {"id": "kanjium", "title": "Kanjium pitch accent",
     "desc": "Pitch-accent positions for common words",
     "size": "38 MB", "kind": "pitch",
     "url": "https://raw.githubusercontent.com/mifunetoshiro/kanjium/master/data/kanjidb.sqlite"},
]

# JMdict proper names live in JMnedict too; the _without_proper_names
# build is the one to use when both are installed (per jmdict-yomitan).
META_KIND = {"jpdb": "freq", "bccwj": "freq", "jlpt": "jlpt"}


def default_selection():
    return {s["id"]: True for s in SOURCES}


def load_selection():
    try:
        with open(SELECTION_FILE, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return default_selection()
    if not isinstance(saved, dict):
        return default_selection()
    selection = default_selection()
    for key, value in saved.items():
        if key in selection and isinstance(value, bool):
            selection[key] = value
    return selection


def save_selection(selection):
    os.makedirs(SHARE, exist_ok=True)
    tmp = SELECTION_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(selection, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, SELECTION_FILE)


def source_urls():
    """Download URL per selected source id. The jmdict-yomitan assets
    come from that repo's latest release; everything else is a fixed URL."""
    urls = {}
    wanted = [s for s in SOURCES if s.get("repo_asset")]
    if wanted:
        try:
            out = subprocess.run(
                ["/usr/bin/gh", "api", f"repos/{JMDICT_YOMITAN_REPO}/releases/latest",
                 "--jq", ".assets[].browser_download_url"],
                capture_output=True, text=True, timeout=60, check=True,
            ).stdout
            remote = out.split()
        except Exception as exc:
            print(f"kanji-lookup: gh failed ({exc}); falling back to curl", file=sys.stderr)
            out = subprocess.run(
                ["curl", "-fsSL", f"https://api.github.com/repos/{JMDICT_YOMITAN_REPO}/releases/latest"],
                capture_output=True, text=True, timeout=60, check=True,
            ).stdout
            remote = [a["browser_download_url"] for a in json.loads(out)["assets"]]
        by_name = {u.rsplit("/", 1)[-1]: u for u in remote}
        for s in wanted:
            if s["repo_asset"] not in by_name:
                sys.exit(f"kanji-lookup: no {s['repo_asset']} asset in latest {JMDICT_YOMITAN_REPO} release")
            urls[s["id"]] = by_name[s["repo_asset"]]
    for s in SOURCES:
        if "url" in s:
            urls[s["id"]] = s["url"]
    return urls


def download(url, dest):
    if os.path.exists(dest):
        print(f"kanji-lookup: {os.path.basename(dest)} already downloaded, skipping")
        return
    print(f"kanji-lookup: downloading {url}")
    # On a terminal curl's own meter shows percent, speed, and time left; -s
    # would hide it. Silence it everywhere else (pipes, cron, tests). A
    # .part name keeps an interrupted download from looking complete.
    quiet = [] if sys.stderr.isatty() else ["-s"]
    part = dest + ".part"
    subprocess.run(["curl", "-fSL", *quiet, "--max-filesize", str(MAX_ZIP_BYTES),
                    "-o", part, url], check=True)
    # --max-filesize is a no-op when the server sends no Content-Length.
    size = os.path.getsize(part)
    if size > MAX_ZIP_BYTES:
        os.remove(part)
        sys.exit(f"kanji-lookup: {os.path.basename(dest)} is {size} bytes"
                 f" (> {MAX_ZIP_BYTES}); refusing to continue")
    os.replace(part, dest)


def iter_json_array(zip_path, member):
    """Yield decoded elements of the top-level JSON array in `member` of
    the zip at zip_path, streaming: chunked reads, incremental UTF-8
    decode, one element at a time, so peak memory stays bounded
    regardless of entry size."""
    dec = codecs.getincrementaldecoder("utf-8")()
    tok = json.JSONDecoder()
    malformed = (f"kanji-lookup: {os.path.basename(zip_path)}:{member} is not"
                 f" valid JSON; refusing to continue")

    with zipfile.ZipFile(zip_path) as z, z.open(member) as f:
        buf, eof, total = "", False, 0

        def feed():
            nonlocal buf, eof, total
            if eof:
                return False
            chunk = f.read(READ_CHUNK)
            total += len(chunk)
            if total > MAX_JSON_BYTES:
                sys.exit(f"kanji-lookup: {os.path.basename(zip_path)}:{member}"
                         f" unpacks past {MAX_JSON_BYTES} bytes;"
                         f" refusing to continue")
            # final=True flushes a multibyte char split across the last chunks
            buf += dec.decode(chunk) if chunk else dec.decode(b"", final=True)
            # buf holds only the current value plus at most one chunk tail
            # (consumed prefixes are sliced off), so this aborts an oversized
            # element while it accumulates, never after parsing it.
            if len(buf) > MAX_ENTRY_BYTES:
                sys.exit(f"kanji-lookup: {os.path.basename(zip_path)}:{member}"
                         f" has a single entry past {MAX_ENTRY_BYTES} bytes;"
                         f" refusing to continue")
            eof = not chunk
            return bool(chunk)

        def skip_ws(i):
            # raw_decode does not skip leading whitespace; only these four
            # characters count as JSON whitespace.
            while True:
                while i < len(buf) and buf[i] in " \t\n\r":
                    i += 1
                if i < len(buf) or not feed():
                    return i

        def decode(i):
            # raw_decode at i, feeding more chunks while the value is
            # truncated: a value ending at the buffer edge is retried ("123"
            # cut mid-number), and so is one followed by a non-structural
            # char ("0." cut mid-float parses as the shorter number 0).
            nonlocal buf
            while True:
                try:
                    value, end = tok.raw_decode(buf, i)
                except json.JSONDecodeError:
                    if not feed():
                        sys.exit(malformed)
                    continue
                if (end == len(buf) or buf[end] not in " \t\n\r,]}:") and feed():
                    continue
                return value, end

        i = skip_ws(0)
        if i >= len(buf) or buf[i] != "[":
            sys.exit(malformed)
        i = skip_ws(i + 1)
        while True:
            if i >= len(buf):
                sys.exit(malformed)
            if buf[i] == "]":
                return
            elem, end = decode(i)
            buf, i = buf[end:], 0
            yield elem
            i = skip_ws(i)
            if i >= len(buf) or buf[i] not in ",]":
                sys.exit(malformed)
            if buf[i] == ",":
                i = skip_ws(i + 1)


def bank_members(zip_path, prefix):
    with zipfile.ZipFile(zip_path) as z:
        return sorted(n for n in z.namelist()
                      if n.startswith(prefix) and n.endswith(".json"))


def zip_index(zip_path):
    with zipfile.ZipFile(zip_path) as z:
        return json.loads(z.read("index.json"))


def tag_notes(zip_path):
    """{tag name: notes} from the zip's tag banks (small: load whole)."""
    notes = {}
    for member in bank_members(zip_path, "tag_bank_"):
        with zipfile.ZipFile(zip_path) as z:
            for name, _category, _order, note, _score in json.loads(z.read(member)):
                notes[name] = note
    return notes


def is_kana_only(text):
    return bool(text) and all(
        unicodedata.name(c, "").startswith(("HIRAGANA", "KATAKANA")) for c in text)


def collect_text(node):
    """Plain text of a structured-content node: string leaves joined,
    ruby readings (rt) dropped, whitespace collapsed."""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(collect_text(child) for child in node)
    if isinstance(node, dict):
        if node.get("tag") == "rt":
            return ""
        content = node.get("content")
        return collect_text(content) if content is not None else ""
    return ""


def clean_text(text):
    return " ".join(str(text).split())


def walk_structured(node, senses, examples, notes, tags, skip_glossary=False):
    """Walk one structured-content node. Senses come from "glossary" lists
    (li texts, one sense per list), examples from "example-sentence"
    boxes, notes from "sense-note"/"notes", tag codes from spans whose
    data.class is "tag". Anything else is recursed into; "formsTable"
    subtrees (alternate-form tables, not definitions) are skipped."""
    if isinstance(node, list):
        for child in node:
            walk_structured(child, senses, examples, notes, tags, skip_glossary)
        return
    if not isinstance(node, dict):
        return
    data = node.get("data") or {}
    role = data.get("content")
    if role == "formsTable":
        return
    if role == "glossary":
        if skip_glossary:
            return
        items = []
        content = node.get("content")
        children = content if isinstance(content, list) else [content]
        for child in children:
            if isinstance(child, dict) and child.get("tag") == "li":
                text = clean_text(collect_text(child.get("content")))
                if text:
                    items.append(text)
        if items:
            senses.append(", ".join(items))
        return
    if role == "example-sentence":
        ja = en = ""
        for part in _descendants(node):
            if not isinstance(part, dict):
                continue
            part_role = (part.get("data") or {}).get("content")
            if part_role == "example-sentence-a":
                ja = clean_text(collect_text(part.get("content")))
            elif part_role == "example-sentence-b":
                en = clean_text(collect_text(part.get("content")))
        if ja:
            examples.append({"ja": ja, "en": en})
        return
    if role == "sense-note":
        text = ""
        for part in _descendants(node):
            if isinstance(part, dict) and (part.get("data") or {}).get("content") == "sense-note-content":
                text = clean_text(collect_text(part.get("content")))
                break
        if not text:
            text = clean_text(collect_text(node.get("content")))
            if text.startswith("Note"):
                text = text[len("Note"):].strip()
        if text:
            notes.append(text)
        return
    if role == "info-gloss":
        # Entries with no glossary list at all (iteration marks, etc.)
        # define themselves in an "Explanation" box instead.
        text = ""
        for part in _descendants(node):
            if isinstance(part, dict) and (part.get("data") or {}).get("content") == "info-gloss-content":
                text = clean_text(collect_text(part.get("content")))
                break
        if not text:
            text = clean_text(collect_text(node.get("content")))
        if text:
            senses.append(text)
        return
    if role == "notes":
        content = node.get("content")
        children = content if isinstance(content, list) else [content]
        for child in children:
            if isinstance(child, dict) and child.get("tag") == "li":
                text = clean_text(collect_text(child.get("content")))
                if text:
                    notes.append(text)
        return
    if role == "sense":
        # The sense's own glossary list, then everything else in the
        # sense except that list (examples/notes live beside it).
        content = node.get("content")
        children = content if isinstance(content, list) else [content]
        for child in children:
            if isinstance(child, dict) and (child.get("data") or {}).get("content") == "glossary":
                walk_structured(child, senses, examples, notes, tags)
        for child in children:
            if isinstance(child, dict) and (child.get("data") or {}).get("content") == "glossary":
                continue
            walk_structured(child, senses, examples, notes, tags, skip_glossary=True)
        return
    if data.get("class") == "tag" and data.get("code"):
        tags.append(str(data["code"]))
    content = node.get("content")
    if content is not None:
        walk_structured(content, senses, examples, notes, tags, skip_glossary)


def _descendants(node):
    if isinstance(node, list):
        for child in node:
            yield from _descendants(child)
    elif isinstance(node, dict):
        yield node
        content = node.get("content")
        if content is not None:
            yield from _descendants(content)


def flatten_glossary(glossary):
    """One Yomitan glossary list -> {"senses", "examples", "notes",
    "tags"}: senses are plain definition strings (" | "-joined later),
    examples are {"ja", "en"} pairs (max 2), notes are short strings
    (max 2), tags are tag codes in first-seen order."""
    senses, examples, notes, tags = [], [], [], []
    for item in glossary or []:
        if isinstance(item, str):
            text = item.strip()
            if text:
                senses.append(text)
        elif isinstance(item, dict):
            kind = item.get("type")
            if kind == "text":
                text = (item.get("text") or "").strip()
                if text:
                    senses.append(text)
            elif kind == "structured-content":
                walk_structured(item.get("content"), senses, examples, notes, tags)
            # "image" glossary items and [term, [rules]] deinflection
            # records carry no definition text; ignore them.
    seen = set()
    unique_tags = []
    for tag in tags:
        if tag not in seen:
            seen.add(tag)
            unique_tags.append(tag)
    return {"senses": senses, "examples": examples[:2],
            "notes": notes[:2], "tags": unique_tags}


def parse_redirect(glossary):
    """A Jitendex redirect entry's (target term, reading), or None: the
    glossary is a "redirect-glossary" box linking to the canonical entry
    (query=target, primary_reading=reading) plus a deinflection record
    [target, ["redirected from <variant>"]]. Redirects are variant
    spellings — old kanji forms, dotted variants — that Jitendex points
    at a canonical entry instead of defining; main() resolves them to
    words rows carrying the target's definitions so they stay searchable."""
    target = reading = None
    for item in glossary or []:
        if isinstance(item, list) and len(item) == 2 and isinstance(item[1], list):
            if any(isinstance(rule, str) and rule.startswith("redirected from")
                   for rule in item[1]):
                target = item[0]
        elif isinstance(item, dict) and item.get("type") == "structured-content":
            for node in _descendants(item.get("content")):
                if isinstance(node, dict) and node.get("tag") == "a":
                    href = node.get("href") or ""
                    if href.startswith("?query="):
                        params = urllib.parse.parse_qs(href[1:])
                        if "query" in params:
                            target = params["query"][0]
                        if "primary_reading" in params:
                            reading = params["primary_reading"][0]
    if target:
        return (target, reading or "")
    return None


def progress(message):
    """One build-progress line, flushed immediately so a terminal (or a
    piped log) shows it as the build reaches it, not at the end.
    Compiling ~130 MB of dictionaries takes minutes; without these
    lines the build looks frozen after the downloads finish."""
    print(message, flush=True)


def redirect_bank_rows(zip_path, source):
    """Yield (variant, target, reading) for redirect entries in a term
    dictionary. The reading is the variant's own where it has one (a
    repetition mark is read as itself, not as its target's reading);
    otherwise the redirect link's primary_reading, which is the
    target's reading and matches the variant's for spelling variants."""
    for member in bank_members(zip_path, "term_bank_"):
        count = 0
        for entry in iter_json_array(zip_path, member):
            expr, reading, _def_tags, _rules, _score, glossary, _seq, _term_tags = entry
            redirect = parse_redirect(glossary)
            if redirect:
                target, target_reading = redirect
                yield (expr, target, reading or target_reading)
                count += 1
        progress(f"kanji-lookup: {source} redirects: {member}: {count:,} redirects")


def term_bank_rows(zip_path, source, notes_by_tag):
    """Yield stage rows (seq, expr, reading, glosses, tags, extra_json,
    source) for one term dictionary. JMdict "forms" entries are alternate
    spelling tables, not definitions, and are skipped. JMnedict entries
    with no reading store the reading as their single kana gloss; the
    gloss then becomes the name-type note instead."""
    for member in bank_members(zip_path, "term_bank_"):
        count = 0
        for entry in iter_json_array(zip_path, member):
            expr, reading, def_tags, _rules, _score, glossary, seq, term_tags = entry
            if "forms" in (def_tags or "").replace("\xa0", " ").split():
                continue
            flat = flatten_glossary(glossary)
            if not flat["senses"] and not flat["examples"]:
                continue
            glosses = " | ".join(flat["senses"])
            if source == "jmnedict" and not reading and len(flat["senses"]) == 1 \
                    and is_kana_only(flat["senses"][0]):
                reading = flat["senses"][0]
                glosses = ""
            if source == "jitendex":
                tags = flat["tags"]
            elif source == "jmdict":
                tags = (def_tags or "").replace("\xa0", " ").split() \
                    + (term_tags or "").replace("\xa0", " ").split()
            else:  # jmnedict: the definition tag is the name type
                tags = (def_tags or "").replace("\xa0", " ").split()
            seen = set()
            unique_tags = []
            for tag in tags:
                if tag not in seen:
                    seen.add(tag)
                    unique_tags.append(tag)
            extra = {"examples": flat["examples"], "notes": flat["notes"]}
            yield (int(seq), expr, reading, glosses, " ".join(unique_tags),
                   json.dumps(extra, ensure_ascii=False), source)
            count += 1
        progress(f"kanji-lookup: {source}: {member}: {count:,} entries")


def kanji_bank_rows(zip_path):
    """Yield kanji rows (char, meanings, on, kun, strokes, grade, freq).
    KANJIDIC kun readings keep their "." okurigana mark, as before."""
    for member in bank_members(zip_path, "kanji_bank_"):
        count = 0
        for entry in iter_json_array(zip_path, member):
            char, onyomi, kunyomi, _tags, meanings, stats = entry
            stats = stats or {}

            def as_int(key):
                try:
                    return int(stats[key])
                except (KeyError, TypeError, ValueError):
                    return None

            yield (char, ";".join(meanings), ";".join(onyomi.split()),
                   ";".join(kunyomi.split()), as_int("strokes"),
                   as_int("grade"), as_int("freq"))
            count += 1
        progress(f"kanji-lookup: kanjidic: {member}: {count:,} entries")


def meta_bank_rows(zip_path, source):
    """Yield term_meta rows (term, reading, value_json) for a frequency
    or JLPT dictionary. JLPT levels come from the displayValue ("N1"–
    "N5"); frequencies keep the rank and its display string."""
    kind = META_KIND[source]
    for member in bank_members(zip_path, "term_meta_bank_"):
        count = 0
        for entry in iter_json_array(zip_path, member):
            term, mode, data = entry
            if mode != "freq" or not isinstance(data, dict):
                continue
            reading = data.get("reading") or ""
            freq = data.get("frequency", data)
            if kind == "jlpt":
                display = freq.get("displayValue") if isinstance(freq, dict) else None
                if not display or not display.startswith("N"):
                    continue
                try:
                    level = int(display[1:])
                except ValueError:
                    continue
                if level < 1 or level > 5:
                    continue
                yield (term, reading, json.dumps({"level": level}))
                count += 1
            else:
                if isinstance(freq, dict):
                    rank = freq.get("value")
                    display = freq.get("displayValue") or (str(rank) if rank is not None else None)
                else:
                    rank, display = freq, str(freq)
                if not isinstance(rank, int):
                    continue
                yield (term, reading, json.dumps({"rank": rank, "display": display}))
                count += 1
        progress(f"kanji-lookup: {source}: {member}: {count:,} entries")


def kanjium_pitch_rows(sqlite_path):
    """Yield (term, reading, position) pitch rows from Kanjium's
    kanjidb.sqlite: edict (single-kanji words, expression is the
    okurigana spelling), jukugo and yojijukugo (compounds), compverbs.
    acc_pos is the downstep mora as a string, "0" = flat (heiban)."""
    uri = "file:" + urllib.parse.quote(os.path.abspath(sqlite_path)) + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        queries = [
            ("edict", "SELECT COALESCE(NULLIF(okurigana, ''), kanji), reading, acc_pos FROM edict"),
            ("jukugo", "SELECT jukugo, reading, acc_pos FROM jukugo"),
            ("yojijukugo", "SELECT jukugo, reading, acc_pos FROM yojijukugo"),
            ("compverbs", "SELECT compverb, reading, acc_pos FROM compverbs"),
        ]
        for name, query in queries:
            count = 0
            for term, reading, acc_pos in con.execute(query):
                if not term or not reading or not acc_pos:
                    continue
                try:
                    position = int(str(acc_pos).strip())
                except ValueError:
                    continue
                yield (term, reading, position)
                count += 1
            progress(f"kanji-lookup: kanjium: {name}: {count:,} entries")
    finally:
        con.close()


def merge_group(rows):
    """Merge one (source group, sequence)'s stage rows into a words row:
    (kanji, reading, glosses, reading_rules, source, seq, tags, extra).
    Spellings/readings keep first-seen order; senses dedupe in order;
    reading_rules lists, per reading, only the spellings it occurs with
    (a reading that applies to every spelling is left unrestricted, as
    before); examples/notes dedupe, capped at 2 each."""
    exprs, readings = [], []
    seen_expr, seen_reading = set(), set()
    senses, seen_senses = [], set()
    examples, seen_examples = [], set()
    notes, seen_notes = [], set()
    tags, seen_tags = [], set()
    pairs = {}
    source = rows[0][6]
    for _seq, expr, reading, glosses, tag_str, extra_json, row_source in rows:
        if row_source == "jitendex":
            source = "jitendex"
        if expr not in seen_expr:
            seen_expr.add(expr)
            exprs.append(expr)
        if reading and reading not in seen_reading:
            seen_reading.add(reading)
            readings.append(reading)
        pairs.setdefault(reading, set()).add(expr)
        for sense in (glosses or "").split(" | "):
            if sense and sense not in seen_senses:
                seen_senses.add(sense)
                senses.append(sense)
        try:
            extra = json.loads(extra_json or "{}")
        except ValueError:
            extra = {}
        for example in extra.get("examples") or []:
            key = example.get("ja")
            if key and key not in seen_examples:
                seen_examples.add(key)
                examples.append(example)
        for note in extra.get("notes") or []:
            if note and note not in seen_notes:
                seen_notes.add(note)
                notes.append(note)
        for tag in (tag_str or "").split():
            if tag not in seen_tags:
                seen_tags.add(tag)
                tags.append(tag)
    rules = {}
    for reading, spellings in pairs.items():
        if reading and set(spellings) != set(exprs):
            rules[reading] = sorted(spellings)
    extra = {"examples": examples[:2], "notes": notes[:2]}
    return (";".join(exprs), ";".join(readings), " | ".join(senses),
            json.dumps(rules, ensure_ascii=False, separators=(",", ":")),
            source, rows[0][0], " ".join(tags),
            json.dumps(extra, ensure_ascii=False))


def has_current_schema(path, selection, dictionaries):
    """The DB is current only if it has the v2 schema, was built from
    this selection, and matches the cached source revisions."""
    try:
        uri = "file:" + urllib.parse.quote(os.path.abspath(path)) + "?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            columns = {row[1] for row in con.execute("PRAGMA table_info(words)")}
            if not {"source", "tags", "extra"}.issubset(columns):
                return False
            if not con.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='term_meta'"
                    ).fetchone()[0]:
                return False
            stored = dict(con.execute("SELECT key, value FROM meta").fetchall())
        finally:
            con.close()
    except sqlite3.Error:
        return False
    if stored.get("schema_version") != SCHEMA_VERSION:
        return False
    if stored.get("selection") != json.dumps(selection, sort_keys=True):
        return False
    try:
        if json.loads(stored.get("dictionaries") or "[]") != dictionaries:
            return False
    except ValueError:
        return False
    return True


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    if "--list-sources" in sys.argv:
        for s in SOURCES:
            print(f"{s['id']}|{s['title']}|{s['desc']}|{s['size']}")
        return
    os.makedirs(SRC, exist_ok=True)
    selection = load_selection()
    sources = [s for s in SOURCES if selection.get(s["id"], True)]
    if not sources:
        sys.exit("kanji-lookup: no dictionaries selected;"
                 " run scripts/pick-dictionaries.sh and pick at least one")
    urls = source_urls()
    paths = {}
    for s in sources:
        url = urls[s["id"]]
        name = urllib.parse.unquote(url.rsplit("/", 1)[-1])
        paths[s["id"]] = os.path.join(SRC, name)
        download(url, paths[s["id"]])

    # Per-source revision/size, for the up-to-date check and the meta table.
    dictionaries = []
    for s in sources:
        path = paths[s["id"]]
        if s["kind"] == "pitch":
            dictionaries.append({"id": s["id"], "file": os.path.basename(path),
                                 "sha256": file_sha256(path),
                                 "bytes": os.path.getsize(path)})
        else:
            index = zip_index(path)
            dictionaries.append({"id": s["id"], "file": os.path.basename(path),
                                 "revision": index.get("revision"),
                                 "bytes": os.path.getsize(path)})

    if (os.path.exists(DB) and os.path.getmtime(DB) >= os.path.getmtime(__file__)
            and all(os.path.getmtime(DB) >= os.path.getmtime(paths[s["id"]])
                    for s in sources)
            and has_current_schema(DB, selection, dictionaries)):
        print(f"DB up to date ({time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(DB)))});"
              " delete it or touch a source file to force rebuild")
        return

    # Build into a temp path and swap in on success only: the parsers
    # stream rows lazily, so a parse error would otherwise surface
    # mid-insert, after the working DB was gone.
    started = time.monotonic()
    progress("kanji-lookup: compiling into the database — this takes a couple of minutes")
    tmp = DB + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    try:
        # A crash mid-build only loses the temp file, so the build runs
        # without fsyncs; the finished file is swapped in atomically.
        con.execute("PRAGMA synchronous = OFF")
        con.execute("PRAGMA journal_mode = MEMORY")
        con.execute("PRAGMA cache_size = -64000")
        con.executescript(
            """
            CREATE TABLE words(id INTEGER PRIMARY KEY, kanji TEXT, reading TEXT, glosses TEXT,
                               reading_rules TEXT NOT NULL DEFAULT '{}',
                               source TEXT NOT NULL DEFAULT '', seq INTEGER,
                               tags TEXT NOT NULL DEFAULT '',
                               extra TEXT NOT NULL DEFAULT '{}');
            CREATE TABLE kanji(char TEXT PRIMARY KEY, meanings TEXT, "on" TEXT, kun TEXT,
                               strokes INTEGER, grade INTEGER, freq INTEGER);
            CREATE TABLE term_meta(term TEXT NOT NULL, reading TEXT NOT NULL DEFAULT '',
                                   source TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL,
                                   PRIMARY KEY(term, reading, source, kind));
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE stage(grp TEXT NOT NULL, seq INTEGER NOT NULL, expr TEXT NOT NULL,
                               reading TEXT NOT NULL DEFAULT '', glosses TEXT NOT NULL DEFAULT '',
                               tags TEXT NOT NULL DEFAULT '', extra TEXT NOT NULL DEFAULT '{}',
                               source TEXT NOT NULL);
            CREATE TABLE redirects(variant TEXT NOT NULL, target TEXT NOT NULL,
                                   reading TEXT NOT NULL DEFAULT '');
            CREATE TABLE spellings(spelling TEXT NOT NULL, word_id INTEGER NOT NULL);
            """
        )
        by_id = {s["id"]: s for s in SOURCES}
        jitendex_seqs = set()
        counts = {}
        for s in sources:
            progress(f"kanji-lookup: building {s['title']}…")
            path = paths[s["id"]]
            kind = s["kind"]
            if kind == "kanji":
                rows = kanji_bank_rows(path)
                con.executemany("INSERT OR REPLACE INTO kanji VALUES (?,?,?,?,?,?,?)", rows)
                counts[s["id"]] = con.execute("SELECT COUNT(*) FROM kanji").fetchone()[0]
            elif kind == "terms":
                notes = tag_notes(path)
                staged = 0
                if s["id"] == "jmdict":
                    # Gap-fill only: skip sequences Jitendex already has.
                    for row in term_bank_rows(path, s["id"], notes):
                        if row[0] in jitendex_seqs:
                            continue
                        con.execute("INSERT INTO stage VALUES ('jmdict', ?, ?, ?, ?, ?, ?, ?)", row)
                        staged += 1
                else:
                    grp = "jmnedict" if s["id"] == "jmnedict" else "jmdict"
                    for row in term_bank_rows(path, s["id"], notes):
                        con.execute(f"INSERT INTO stage VALUES ('{grp}', ?, ?, ?, ?, ?, ?, ?)", row)
                        staged += 1
                        if s["id"] == "jitendex":
                            jitendex_seqs.add(row[0])
                if s["id"] == "jitendex":
                    # Variant spellings that point at a canonical entry;
                    # resolved to words rows after the merge pass below.
                    con.executemany("INSERT INTO redirects VALUES (?,?,?)",
                                    redirect_bank_rows(path, s["id"]))
                counts[s["id"]] = staged
            elif kind == "meta":
                kind_meta = META_KIND[s["id"]]
                inserted = 0
                batch = []
                for term, reading, value in meta_bank_rows(path, s["id"]):
                    batch.append((term, reading, s["id"], kind_meta, value))
                    if len(batch) >= 5000:
                        before = con.total_changes
                        con.executemany(
                            "INSERT OR IGNORE INTO term_meta VALUES (?,?,?,?,?)", batch)
                        inserted += con.total_changes - before
                        batch = []
                if batch:
                    before = con.total_changes
                    con.executemany("INSERT OR IGNORE INTO term_meta VALUES (?,?,?,?,?)", batch)
                    inserted += con.total_changes - before
                counts[s["id"]] = inserted
            elif kind == "pitch":
                batch = []
                inserted = 0
                for term, reading, position in kanjium_pitch_rows(path):
                    batch.append((term, reading, "kanjium", "pitch",
                                  json.dumps({"position": position})))
                    if len(batch) >= 5000:
                        before = con.total_changes
                        con.executemany(
                            "INSERT OR IGNORE INTO term_meta VALUES (?,?,?,?,?)", batch)
                        inserted += con.total_changes - before
                        batch = []
                if batch:
                    before = con.total_changes
                    con.executemany("INSERT OR IGNORE INTO term_meta VALUES (?,?,?,?,?)", batch)
                    inserted += con.total_changes - before
                counts[s["id"]] = inserted
        # Merge staged term entries by (source group, sequence) into words.
        progress("kanji-lookup: merging entries into words…")
        group = None
        rows = []
        words = 0

        def flush():
            nonlocal words
            if not rows:
                return
            merged = merge_group(rows)
            cursor = con.execute("INSERT INTO words(kanji, reading, glosses, reading_rules,"
                                 " source, seq, tags, extra) VALUES (?,?,?,?,?,?,?,?)",
                                 merged)
            for spelling in merged[0].split(";"):
                con.execute("INSERT INTO spellings VALUES (?, ?)",
                            (spelling, cursor.lastrowid))
            words += 1

        cursor = con.execute("SELECT grp, seq, expr, reading, glosses, tags, extra, source"
                             " FROM stage ORDER BY grp, seq")
        for row in cursor:
            key = (row[0], row[1])
            if key != group:
                flush()
                group, rows = key, []
            rows.append((row[1], row[2], row[3], row[4], row[5], row[6], row[7]))
        flush()
        con.execute("DROP TABLE stage")
        # Resolve redirects: each variant spelling becomes a words row
        # carrying its target's definitions (reading from the redirect
        # link where given, else the target's), so variant spellings stay
        # searchable the way Yomitan follows them to the canonical entry.
        progress("kanji-lookup: resolving redirects…")
        con.execute("CREATE INDEX idx_spellings ON spellings(spelling)")
        resolved = 0
        for variant, target, reading in con.execute(
                "SELECT variant, target, reading FROM redirects"):
            found = con.execute(
                "SELECT reading, glosses, tags, extra FROM words"
                " WHERE id = (SELECT word_id FROM spellings WHERE spelling = ? LIMIT 1)",
                (target,)).fetchone()
            if not found:
                continue
            target_reading, glosses, tags, extra = found
            try:
                target_extra = json.loads(extra or "{}")
            except ValueError:
                target_extra = {}
            notes = ["Variant of " + target] + (target_extra.get("notes") or [])
            new_extra = {"examples": target_extra.get("examples") or [],
                         "notes": notes[:2]}
            con.execute("INSERT INTO words(kanji, reading, glosses, reading_rules,"
                        " source, seq, tags, extra) VALUES (?,?,?,?,?,?,?,?)",
                        (variant, reading or target_reading, glosses, "{}",
                         "jitendex", None, tags,
                         json.dumps(new_extra, ensure_ascii=False)))
            resolved += 1
        con.execute("DROP TABLE redirects")
        con.execute("DROP TABLE spellings")
        con.execute("INSERT INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        con.execute("INSERT INTO meta VALUES ('selection', ?)",
                    (json.dumps(selection, sort_keys=True),))
        con.execute("INSERT INTO meta VALUES ('dictionaries', ?)",
                    (json.dumps(dictionaries),))
        con.execute("INSERT INTO meta VALUES ('built_at', ?)",
                    (time.strftime("%Y-%m-%dT%H:%M:%S"),))
        con.commit()
        kc = con.execute("SELECT COUNT(*) FROM kanji").fetchone()[0]
        mc = con.execute("SELECT COUNT(*) FROM term_meta").fetchone()[0]
    except BaseException:
        con.close()
        os.remove(tmp)
        raise
    con.close()
    os.replace(tmp, DB)
    for s in sources:
        print(f"{s['id']}: {counts.get(s['id'], 0)} rows")
    print(f"words: {words} rows")
    print(f"redirects resolved: {resolved} rows")
    print(f"kanji: {kc} rows")
    print(f"term_meta: {mc} rows")
    print(f"kanji-lookup: wrote {DB} in {time.monotonic() - started:.0f}s")


if __name__ == "__main__":
    main()
