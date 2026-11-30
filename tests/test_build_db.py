"""Parsers of scripts/build-db.py: Yomitan v3 dictionary zips -> DB rows,
fed from tiny one-file zips shaped like the real releases, plus the
atomic rebuild behaviour of main()."""

import importlib.util
import json
from pathlib import Path
import os
from unittest import mock
import random
import sqlite3
import tempfile
import time
import unittest
import zipfile


BUILD_DB = Path(__file__).resolve().parents[1] / "scripts" / "build-db.py"
_spec = importlib.util.spec_from_file_location("build_db", BUILD_DB)
build_db = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_db)

# Real Jitendex glossary for 今日は (2026-11-23 release): sense-groups
# with tag spans, an example-sentence box (ruby in the Japanese line)
# and a sense-note box.
JITENDEX_KONNICHIWA_GLOSSARY = [{
    "type": "structured-content",
    "content": {
        "tag": "div",
        "data": {"content": "sense-groups"},
        "content": [
            {"tag": "li", "data": {"content": "sense-group"}, "content": [
                {"tag": "span", "data": {"class": "tag", "code": "int",
                                         "content": "tag"},
                 "content": "interjection"},
                {"tag": "ol", "content": [
                    {"tag": "li", "data": {"content": "sense"}, "content": [
                        {"tag": "ul", "data": {"content": "glossary",
                                               "lang": "en",
                                               "listStyleType": "circle"},
                         "content": [
                             {"tag": "li", "content": "good day"},
                             {"tag": "li", "content": "good afternoon"},
                             {"tag": "li", "content": "hello"},
                         ]},
                        {"tag": "div", "data": {"content": "extra-info"}, "content": [
                            {"tag": "div", "data": {"content": "example-sentence"}, "content": [
                                {"tag": "div", "data": {"content": "example-sentence-a"}, "content": [
                                    {"tag": "ruby", "content": [
                                        {"tag": "rb", "content": "今日"},
                                        {"tag": "rt", "content": "こんにち"},
                                    ]},
                                    {"tag": "span", "content": "は、お元気ですか。"},
                                ]},
                                {"tag": "div", "data": {"content": "example-sentence-b"},
                                 "content": "Hello, how are you?"},
                            ]},
                            {"tag": "div", "data": {"content": "sense-note"}, "content": [
                                {"tag": "div", "data": {"content": "sense-note-label"},
                                 "content": "Note"},
                                {"tag": "div", "data": {"content": "sense-note-content"},
                                 "content": "This word is often written in hiragana (こんにちは)."},
                            ]},
                        ]},
                    ]},
                ]},
            ]},
            {"tag": "li", "data": {"content": "sense-group"}, "content": [
                {"tag": "span", "data": {"class": "tag", "code": "uk",
                                         "content": "tag"},
                 "content": "usually kana"},
                {"tag": "ol", "content": [
                    {"tag": "li", "data": {"content": "sense"}, "content": [
                        {"tag": "ul", "data": {"content": "glossary",
                                               "lang": "en",
                                               "listStyleType": "circle"},
                         "content": [
                             {"tag": "li", "content": "now"},
                             {"tag": "li", "content": "nowadays"},
                             {"tag": "li", "content": "these days"},
                         ]},
                    ]},
                ]},
            ]},
        ],
    },
}]

# Real JMdict structured glossary for 今日は (2026-11-29 release): two
# top-level items, a glossary list and a notes list, no sense wrapper.
JMDICT_KONNICHIWA_GLOSSARY = [
    {"type": "structured-content", "content": [
        {"tag": "ul", "data": {"content": "glossary", "lang": "en",
                               "listStyleType": "circle"}, "content": [
            {"tag": "li", "content": "good day"},
            {"tag": "li", "content": "good afternoon"},
            {"tag": "li", "content": "hello"},
        ]},
        {"tag": "ul", "data": {"content": "notes", "listStyleType": "circle"},
         "content": [
             {"tag": "li", "content": "Usually written using kana alone"},
         ]},
    ]},
]


class FlattenGlossaryTests(unittest.TestCase):
    """flatten_glossary: senses, examples, notes and tags out of a
    Yomitan glossary list, in definition order."""

    def test_jitendex_structured_content(self):
        flat = build_db.flatten_glossary(JITENDEX_KONNICHIWA_GLOSSARY)
        self.assertEqual(flat["senses"], [
            "good day, good afternoon, hello",
            "now, nowadays, these days",
        ])
        self.assertEqual(flat["examples"], [
            {"ja": "今日は、お元気ですか。", "en": "Hello, how are you?"},
        ])
        self.assertEqual(flat["notes"], [
            "This word is often written in hiragana (こんにちは).",
        ])
        self.assertEqual(flat["tags"], ["int", "uk"])

    def test_jmdict_glossary_and_notes_lists(self):
        flat = build_db.flatten_glossary(JMDICT_KONNICHIWA_GLOSSARY)
        self.assertEqual(flat["senses"], ["good day, good afternoon, hello"])
        self.assertEqual(flat["notes"], ["Usually written using kana alone"])
        self.assertEqual(flat["examples"], [])
        self.assertEqual(flat["tags"], [])

    def test_plain_strings_and_text_items_are_senses(self):
        flat = build_db.flatten_glossary([
            "Luoyang, China",
            {"type": "text", "text": "  to read  "},
            "",  # empty strings contribute nothing
            {"type": "text", "text": ""},
        ])
        self.assertEqual(flat["senses"], ["Luoyang, China", "to read"])

    def test_forms_table_and_images_and_deinflection_records_are_skipped(self):
        flat = build_db.flatten_glossary([
            {"type": "structured-content", "content": {
                "tag": "table", "data": {"content": "formsTable"},
                "content": [{"tag": "tr", "content": "今日は こんにちは"}],
            }},
            {"type": "image", "path": "kanji.svg"},
            ["今日は", ["dictionary form"]],  # deinflection record
            "real sense",
        ])
        self.assertEqual(flat["senses"], ["real sense"])
        self.assertEqual(flat["examples"], [])
        self.assertEqual(flat["notes"], [])

    def test_examples_and_notes_are_capped_at_two(self):
        def example(n):
            return {"type": "structured-content", "content": {
                "tag": "div", "data": {"content": "example-sentence"}, "content": [
                    {"tag": "div", "data": {"content": "example-sentence-a"},
                     "content": f"Japanese {n}"},
                    {"tag": "div", "data": {"content": "example-sentence-b"},
                     "content": f"English {n}"},
                ]}}

        flat = build_db.flatten_glossary([example(n) for n in range(4)])
        self.assertEqual(len(flat["examples"]), 2)
        self.assertEqual(flat["examples"][0]["ja"], "Japanese 0")

    def test_info_gloss_box_becomes_the_sense(self):
        # Iteration marks (ヾ) have no glossary list; the definition
        # lives in an "Explanation" box instead.
        flat = build_db.flatten_glossary([{
            "type": "structured-content",
            "content": [{"tag": "div", "data": {"content": "sense-group"}, "content": [
                {"tag": "span", "data": {"class": "tag", "code": "unc",
                                         "content": "part-of-speech-info"},
                 "content": "unclass"},
                {"tag": "div", "data": {"content": "sense"}, "content": {
                    "tag": "div", "data": {"content": "extra-info"}, "content": {
                        "tag": "div", "content": {"tag": "div", "data": {
                            "class": "extra-box", "content": "info-gloss"}, "content": [
                            {"tag": "div", "data": {"class": "extra-label",
                                                    "content": "info-gloss-label"},
                             "content": "Explanation"},
                            {"tag": "div", "data": {"class": "extra-content",
                                                    "content": "info-gloss-content"},
                             "content": "voiced repetition mark in katakana"},
                        ]},
                    },
                }},
            ]},
        ]}])
        self.assertEqual(flat["senses"], ["voiced repetition mark in katakana"])
        self.assertEqual(flat["tags"], ["unc"])


# Real Jitendex redirect glossary for Ｎ響 (2026-11-23 release): the
# variant spelling points at the canonical Ｎ響 entry.
REDIRECT_GLOSSARY = [
    {"type": "structured-content", "content": {
        "tag": "div", "lang": "ja", "data": {"content": "redirect-glossary"},
        "content": ["⟶", {"tag": "a",
                          "href": "?query=%EF%BC%AE%E9%9F%BF&wildcards=off&primary_reading=%E3%82%A8%E3%83%8C%E3%81%8D%E3%82%87%E3%81%86",
                          "content": [{"tag": "ruby", "content": [
                              {"tag": "rb", "content": "Ｎ"},
                              {"tag": "rt", "content": "エヌ"}]},
                          {"tag": "ruby", "content": [
                              {"tag": "rb", "content": "響"},
                              {"tag": "rt", "content": "きょう"}]}]}],
    }},
    ["Ｎ響", ["redirected from Ｎ響"]],
]


class ParseRedirectTests(unittest.TestCase):
    """parse_redirect: (target term, reading) out of a redirect entry,
    None for a normal entry."""

    def test_redirect_gives_target_and_reading(self):
        self.assertEqual(build_db.parse_redirect(REDIRECT_GLOSSARY),
                         ("Ｎ響", "エヌきょう"))

    def test_redirect_without_link_uses_the_deinflection_record(self):
        glossary = [["阿吽の呼吸", ["redirected from あ・うんの呼吸"]]]
        self.assertEqual(build_db.parse_redirect(glossary),
                         ("阿吽の呼吸", ""))

    def test_normal_entry_is_not_a_redirect(self):
        self.assertIsNone(build_db.parse_redirect(
            JITENDEX_KONNICHIWA_GLOSSARY))
        self.assertIsNone(build_db.parse_redirect(["a sense"]))


class RedirectBankRowsTests(unittest.TestCase):
    """redirect_bank_rows: the reading is the variant's own where it has
    one, else the redirect link's primary_reading."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def zip_with(self, entries):
        path = Path(self.tmp.name) / "jitendex.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("index.json", json.dumps(
                {"title": "jitendex", "format": 3, "revision": "test"}))
            z.writestr("term_bank_1.json", json.dumps(entries, ensure_ascii=False))
        return str(path)

    def test_variant_reading_beats_target_reading(self):
        # ヽ has its own reading (itself) and a short definition, and
        # still redirects to 一の字点 for the full entry.
        rows = list(build_db.redirect_bank_rows(self.zip_with([[
            "ヽ", "ヽ", "", "", 0,
            [{"type": "text", "text": "repetition mark in katakana"},
             ["一の字点", ["redirected from ヽ"]]],
            1000010, "",
        ]]), "jitendex"))
        self.assertEqual(rows, [("ヽ", "一の字点", "ヽ")])

    def test_empty_variant_reading_falls_back_to_primary_reading(self):
        rows = list(build_db.redirect_bank_rows(
            self.zip_with([["Ｎ響", "", "", "", 0, REDIRECT_GLOSSARY, "", ""]]),
            "jitendex"))
        self.assertEqual(rows, [("Ｎ響", "Ｎ響", "エヌきょう")])


class TermBankRowsTests(unittest.TestCase):
    """term_bank_rows: one stage row per term entry, with the JMdict
    forms entries skipped and the JMnedict empty-reading quirk handled."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def zip_with(self, entries, tags=None, source="jitendex"):
        path = Path(self.tmp.name) / f"{source}.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("index.json", json.dumps(
                {"title": source, "format": 3, "revision": "test"}))
            z.writestr("term_bank_1.json", json.dumps(entries, ensure_ascii=False))
            if tags is not None:
                z.writestr("tag_bank_1.json", json.dumps(tags))
        return str(path)

    def test_jitendex_entry_keeps_span_tags_only(self):
        rows = list(build_db.term_bank_rows(self.zip_with([[
            "今日は", "こんにちは", "★ priority form", "", 200,
            JITENDEX_KONNICHIWA_GLOSSARY, 1190860, "",
        ]]), "jitendex", {}))
        self.assertEqual(len(rows), 1)
        seq, expr, reading, glosses, tags, extra, source = rows[0]
        self.assertEqual((seq, expr, reading, source), (1190860, "今日は", "こんにちは", "jitendex"))
        self.assertEqual(glosses, "good day, good afternoon, hello | now, nowadays, these days")
        self.assertEqual(tags, "int uk")  # defTags is a display string, not tags
        extra = json.loads(extra)
        self.assertEqual(extra["examples"][0]["ja"], "今日は、お元気ですか。")
        self.assertEqual(len(extra["notes"]), 1)

    def test_jmdict_entry_tags_come_from_def_and_term_tags(self):
        rows = list(build_db.term_bank_rows(self.zip_with([[
            "今日は", "こんにちは", "int uk", "", 999800,
            JMDICT_KONNICHIWA_GLOSSARY, 1190860, "⭐ ichi",
        ]], source="jmdict"), "jmdict", {}))
        self.assertEqual(rows[0][4], "int uk ⭐ ichi")
        self.assertEqual(rows[0][3], "good day, good afternoon, hello")

    def test_jmdict_forms_entry_is_skipped(self):
        rows = list(build_db.term_bank_rows(self.zip_with([[
            "今日は", "こんにちは", "forms", "", 999800,
            [{"type": "structured-content", "content": {
                "tag": "table", "data": {"content": "formsTable"}, "content": []}}],
            1190860, "",
        ]], source="jmdict"), "jmdict", {}))
        self.assertEqual(rows, [])

    def test_jmnedict_empty_reading_takes_the_kana_gloss(self):
        rows = list(build_db.term_bank_rows(self.zip_with([[
            "東京", "", "place", "", 0, ["とうきょう"], 5553194, "",
        ]], source="jmnedict"), "jmnedict", {"place": "place name"}))
        self.assertEqual(len(rows), 1)
        seq, expr, reading, glosses, tags, extra, source = rows[0]
        self.assertEqual((expr, reading), ("東京", "とうきょう"))
        self.assertEqual(glosses, "")  # the kana gloss was the reading, not a definition
        self.assertEqual(tags, "place")

    def test_entry_with_no_definitions_is_skipped(self):
        rows = list(build_db.term_bank_rows(self.zip_with([[
            "𐮷", "よし", "", "", 0, [{"type": "image", "path": "x.svg"}], 1, "",
        ]]), "jitendex", {}))
        self.assertEqual(rows, [])


class MergeGroupTests(unittest.TestCase):
    """merge_group: one (source group, sequence)'s stage rows into a
    words row, with spelling/reading restrictions rebuilt from the
    (expression, reading) pairs."""

    def test_spellings_readings_senses_and_rules(self):
        rows = [
            (1190860, "今日は", "こんにちは", "good day, good afternoon, hello",
             "int", json.dumps({"examples": [{"ja": "今日は、お元気ですか。",
                                              "en": "Hello, how are you?"}],
                                "notes": []}), "jitendex"),
            (1190860, "こんにちわ", "こんにちわ", "good day, good afternoon, hello",
             "int", json.dumps({"examples": [], "notes": []}), "jitendex"),
        ]
        kanji, reading, glosses, rules, source, seq, tags, extra = build_db.merge_group(rows)
        self.assertEqual(kanji, "今日は;こんにちわ")
        self.assertEqual(reading, "こんにちは;こんにちわ")
        self.assertEqual(glosses, "good day, good afternoon, hello")  # deduped
        self.assertEqual(json.loads(rules),
                         {"こんにちは": ["今日は"], "こんにちわ": ["こんにちわ"]})
        self.assertEqual(source, "jitendex")
        self.assertEqual(seq, 1190860)
        self.assertEqual(tags, "int")
        self.assertEqual(len(json.loads(extra)["examples"]), 1)

    def test_reading_applying_to_every_spelling_is_unrestricted(self):
        rows = [
            (1, "読む", "よむ", "to read", "", "{}", "jmdict"),
            (1, "讀む", "よむ", "to read", "", "{}", "jmdict"),
        ]
        _kanji, _reading, _glosses, rules, _source, _seq, _tags, _extra = build_db.merge_group(rows)
        self.assertEqual(json.loads(rules), {})

    def test_jmdict_gap_fill_keeps_jmdict_source(self):
        rows = [(2, "桜", "さくら", "cherry", "n", "{}", "jmdict")]
        _k, _r, _g, _rules, source, _s, _t, _e = build_db.merge_group(rows)
        self.assertEqual(source, "jmdict")


class KanjiBankRowsTests(unittest.TestCase):
    """kanji_bank_rows: one kanji row per KANJIDIC entry."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def zip_with(self, entries):
        path = Path(self.tmp.name) / "kanjidic.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("index.json", json.dumps(
                {"title": "KANJIDIC", "format": 3, "revision": "test"}))
            z.writestr("kanji_bank_1.json", json.dumps(entries, ensure_ascii=False))
        return str(path)

    def test_normal_character(self):
        rows = list(build_db.kanji_bank_rows(self.zip_with([[
            "笑", "ショウ", "わら.う え.む", "", ["laugh", "smile"],
            {"strokes": 10, "grade": 4, "freq": 913, "jlpt": 2},
        ]])))
        self.assertEqual(rows, [("笑", "laugh;smile", "ショウ", "わら.う;え.む", 10, 4, 913)])

    def test_missing_stats_become_null(self):
        rows = list(build_db.kanji_bank_rows(self.zip_with([[
            "丂", "", "", "", [], {},
        ]])))
        self.assertEqual(rows, [("丂", "", "", "", None, None, None)])


class MetaBankRowsTests(unittest.TestCase):
    """meta_bank_rows: frequency ranks and JLPT levels out of term_meta
    banks, in file order (first-wins dedup happens at insert time)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def zip_with(self, entries, source):
        path = Path(self.tmp.name) / f"{source}.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("index.json", json.dumps(
                {"title": source, "format": 3, "revision": "test"}))
            z.writestr("term_meta_bank_1.json", json.dumps(entries, ensure_ascii=False))
        return str(path)

    def test_jpdb_word_form_rank_before_kana_form_rank(self):
        rows = list(build_db.meta_bank_rows(self.zip_with([
            ["日本語", "freq", {"reading": "にほんご",
                                "frequency": {"value": 4705, "displayValue": "4705"}}],
            ["日本語", "freq", {"reading": "にほんご",
                                "frequency": {"value": 140824, "displayValue": "140824㋕"}}],
        ], "jpdb"), "jpdb"))
        self.assertEqual(rows[0], ("日本語", "にほんご", json.dumps({"rank": 4705, "display": "4705"})))
        self.assertEqual(json.loads(rows[1][2])["display"], "140824㋕")

    def test_bccwj_bare_int_frequency(self):
        rows = list(build_db.meta_bank_rows(self.zip_with([
            ["日本語", "freq", {"reading": "にほんご", "frequency": 1234}],
        ], "bccwj"), "bccwj"))
        self.assertEqual(rows, [("日本語", "にほんご", json.dumps({"rank": 1234, "display": "1234"}))])

    def test_jpdb_entry_without_reading_key(self):
        rows = list(build_db.meta_bank_rows(self.zip_with([
            ["の", "freq", {"value": 1, "displayValue": "1㋕"}],
        ], "jpdb"), "jpdb"))
        self.assertEqual(rows, [("の", "", json.dumps({"rank": 1, "display": "1㋕"}))])

    def test_jlpt_level_comes_from_display_value(self):
        rows = list(build_db.meta_bank_rows(self.zip_with([
            ["日本語", "freq", {"reading": "にほんご",
                                "frequency": {"value": -1, "displayValue": "N3"}}],
            ["行く", "freq", {"reading": "いく",
                              "frequency": {"value": -1, "displayValue": "N5"}}],
        ], "jlpt"), "jlpt"))
        self.assertEqual(rows, [
            ("日本語", "にほんご", json.dumps({"level": 3})),
            ("行く", "いく", json.dumps({"level": 5})),
        ])


class KanjiumPitchRowsTests(unittest.TestCase):
    """kanjium_pitch_rows: (term, reading, position) out of the four
    Kanjium tables, expression from okurigana where present."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "kanjidb.sqlite"
        con = sqlite3.connect(path)
        con.executescript("""
            CREATE TABLE edict(kanji TEXT, reading TEXT, okurigana TEXT, acc_pos TEXT);
            CREATE TABLE jukugo(jukugo TEXT, reading TEXT, acc_pos TEXT);
            CREATE TABLE yojijukugo(jukugo TEXT, reading TEXT, acc_pos TEXT);
            CREATE TABLE compverbs(compverb TEXT, reading TEXT, acc_pos TEXT);
            INSERT INTO edict VALUES ('一', 'ひと', '一', '2');
            INSERT INTO edict VALUES ('一', 'ひとつ', '一つ', '2');
            INSERT INTO edict VALUES ('食', 'たべる', '食べる', '0');
            INSERT INTO edict VALUES ('欠', 'かける', '欠ける', '');
            INSERT INTO jukugo VALUES ('一部', 'いちぶ', '2');
            INSERT INTO yojijukugo VALUES ('一石二鳥', 'いっせきにちょう', '4');
            INSERT INTO compverbs VALUES ('食べ始める', 'たべはじめる', '3');
        """)
        con.commit()
        con.close()
        self.path = str(path)

    def test_all_four_tables(self):
        rows = list(build_db.kanjium_pitch_rows(self.path))
        self.assertEqual(rows, [
            ("一", "ひと", 2),
            ("一つ", "ひとつ", 2),
            ("食べる", "たべる", 0),
            ("一部", "いちぶ", 2),
            ("一石二鳥", "いっせきにちょう", 4),
            ("食べ始める", "たべはじめる", 3),
        ])


class IterJsonArrayTests(unittest.TestCase):
    """iter_json_array: streams a top-level JSON array element by element
    off the zip, aborting past the size cap instead of decompressing a
    bomb wholly into memory."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._saved_chunk = build_db.READ_CHUNK
        self.addCleanup(lambda: setattr(build_db, "READ_CHUNK", self._saved_chunk))
        self._saved_cap = build_db.MAX_JSON_BYTES
        self.addCleanup(lambda: setattr(build_db, "MAX_JSON_BYTES", self._saved_cap))
        self._saved_entry_cap = build_db.MAX_ENTRY_BYTES
        self.addCleanup(
            lambda: setattr(build_db, "MAX_ENTRY_BYTES", self._saved_entry_cap))

    def zip_with(self, text, member="term_bank_1.json"):
        path = Path(self.tmp.name) / "dict.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(member, text)
        return str(path)

    def test_entries_with_json_punctuation_and_escapes(self):
        entry = {"t": 'braces {} [ ] , : "quoted" back\\slash',
                 "nested": [1, {"x": ","}, "new\nline\ttab"]}
        got = list(build_db.iter_json_array(
            self.zip_with(json.dumps([entry, {"id": 2}])), "term_bank_1.json"))
        self.assertEqual(got, [entry, {"id": 2}])

    def test_multibyte_characters_straddling_tiny_chunk_boundaries(self):
        build_db.READ_CHUNK = 7  # force every 3-byte kana / 4-byte 𠮷 to split
        entries = [{"j": "読む日本語、漢字とかな。"}, {"k": ["桜", "𠮷野"], "n": 12345}]
        got = list(build_db.iter_json_array(
            self.zip_with(json.dumps(entries)), "term_bank_1.json"))
        self.assertEqual(got, entries)

    def test_entry_unpacking_past_cap_aborts(self):
        build_db.MAX_JSON_BYTES = 10
        with self.assertRaises(SystemExit):
            list(build_db.iter_json_array(
                self.zip_with(json.dumps(["x" * 100])), "term_bank_1.json"))

    def test_single_entry_past_cap_aborts(self):
        # Chunk kept well under the cap so only the oversized element can
        # push the buffer past it, and the abort lands mid-accumulation.
        build_db.MAX_ENTRY_BYTES, build_db.READ_CHUNK = 64, 8
        with self.assertRaises(SystemExit):
            list(build_db.iter_json_array(
                self.zip_with(json.dumps(["x" * 100])), "term_bank_1.json"))

    def test_many_small_entries_just_under_cap_parse(self):
        build_db.MAX_ENTRY_BYTES, build_db.READ_CHUNK = 64, 16
        entries = [{"id": n} for n in range(50)]  # ~10 bytes each
        got = list(build_db.iter_json_array(
            self.zip_with(json.dumps(entries)), "term_bank_1.json"))
        self.assertEqual(got, entries)

    def test_non_array_aborts(self):
        with self.assertRaises(SystemExit):
            list(build_db.iter_json_array(
                self.zip_with('{"words": []}'), "term_bank_1.json"))

    def test_empty_array_yields_nothing(self):
        got = list(build_db.iter_json_array(
            self.zip_with('[]'), "term_bank_1.json"))
        self.assertEqual(got, [])


class IterJsonArrayFuzzTests(unittest.TestCase):
    """Differential fuzz: iter_json_array must equal json.loads on random
    arrays, read through tiny chunks full of JSON punctuation and CJK."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._saved_chunk = build_db.READ_CHUNK
        self.addCleanup(lambda: setattr(build_db, "READ_CHUNK", self._saved_chunk))

    def test_random_entries_match_json_loads(self):
        rng = random.Random(20260927)
        alphabet = ['"', "\\", "{", "}", "[", "]", ",", ":", " ", "\n", "\t",
                    "読", "む", "日", "本", "語", "桜", "a", "b", "0"]

        def payload():
            return "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 30)))

        def node(depth):
            pick = rng.randrange(8 if depth < 3 else 6)
            if pick == 0:
                return payload()
            if pick == 1:
                return rng.randrange(-10**6, 10**6)
            if pick == 2:
                return rng.random() * 10 ** rng.randrange(-3, 4)
            if pick == 3:
                return rng.choice([True, False])
            if pick == 4:
                return None
            if pick == 5:
                return [node(depth + 1) for _ in range(rng.randrange(0, 4))]
            return {payload(): node(depth + 1) for _ in range(rng.randrange(0, 4))}

        for _ in range(100):
            entries = [node(0) for _ in range(rng.randrange(1, 6))]
            path = Path(self.tmp.name) / "fuzz.zip"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("fuzz.json", json.dumps(entries))
            build_db.READ_CHUNK = rng.choice([1, 2, 3, 7, 13])
            self.assertEqual(
                list(build_db.iter_json_array(str(path), "fuzz.json")), entries,
                f"mismatch on doc: {json.dumps(entries)[:200]}")


class SelectionTests(unittest.TestCase):
    """load/save_selection: the picker file round-trips, unknown keys are
    ignored, and a missing file means all dictionaries."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        saved = build_db.SELECTION_FILE
        self.addCleanup(lambda: setattr(build_db, "SELECTION_FILE", saved))
        build_db.SELECTION_FILE = str(Path(self.tmp.name) / "dictionaries.json")

    def test_missing_file_is_all_true(self):
        self.assertEqual(build_db.load_selection(), build_db.default_selection())

    def test_round_trip_and_unknown_keys_ignored(self):
        selection = build_db.default_selection()
        selection["jitendex"] = False
        selection["bogus"] = True
        build_db.save_selection(selection)
        loaded = build_db.load_selection()
        self.assertFalse(loaded["jitendex"])
        self.assertNotIn("bogus", loaded)
        self.assertTrue(loaded["jmdict"])


class MainAtomicRebuildTests(unittest.TestCase):
    """main(): fixture zips shaped like the real releases; a legacy
    (v1) DB rebuilds, a corrupt zip aborts without losing the old DB,
    and a second run takes the up-to-date path without re-parsing."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "src"
        self.db = Path(tmp.name) / "jmdict.db"
        self.src.mkdir()
        saved = (build_db.SRC, build_db.DB, build_db.source_urls,
                 build_db.load_selection, build_db.SELECTION_FILE)
        self.addCleanup(
            lambda: (setattr(build_db, "SRC", saved[0]),
                     setattr(build_db, "DB", saved[1]),
                     setattr(build_db, "source_urls", saved[2]),
                     setattr(build_db, "load_selection", saved[3]),
                     setattr(build_db, "SELECTION_FILE", saved[4])))
        build_db.SRC, build_db.DB = str(self.src), str(self.db)
        build_db.SELECTION_FILE = str(Path(tmp.name) / "dictionaries.json")
        selection = build_db.default_selection()
        for key in selection:
            selection[key] = key in ("jitendex", "kanjidic", "jpdb", "kanjium")
        build_db.load_selection = lambda: dict(selection)
        self.jitendex = self.src / "jitendex-yomitan.zip"
        self.kanjidic = self.src / "KANJIDIC_english.zip"
        self.jpdb = self.src / "JPDB_v2.2_Frequency_Kana_2024-10-13.zip"
        self.kanjium = self.src / "kanjidb.sqlite"
        build_db.source_urls = lambda: {
            "jitendex": "https://example.invalid/jitendex-yomitan.zip",
            "kanjidic": "https://example.invalid/KANJIDIC_english.zip",
            "jpdb": "https://example.invalid/JPDB_v2.2_Frequency_Kana_2024-10-13.zip",
            "kanjium": "https://example.invalid/kanjidb.sqlite",
        }
        self.write_fixtures()

    def write_yomitan_zip(self, path, banks):
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("index.json", json.dumps(
                {"title": path.stem, "format": 3, "revision": "test"}))
            for name, entries in banks.items():
                z.writestr(name, json.dumps(entries, ensure_ascii=False))

    def write_fixtures(self):
        self.write_yomitan_zip(self.jitendex, {"term_bank_1.json": [
            ["今日は", "こんにちは", "★ priority form", "", 200,
             JITENDEX_KONNICHIWA_GLOSSARY, 1190860, ""],
            ["こんにちわ", "こんにちわ", "", "", 200,
             [{"type": "text", "text": "good day, good afternoon, hello"}],
             1190860, ""],
            ["Ｎ響", "エヌきょう", "", "", 100,
             ["NHK Symphony Orchestra"], 999001, ""],
            ["Ｎ響", "", "", "", 0, REDIRECT_GLOSSARY, "", ""],
        ]})
        self.write_yomitan_zip(self.kanjidic, {"kanji_bank_1.json": [
            ["笑", "ショウ", "わら.う え.む", "", ["laugh", "smile"],
             {"strokes": 10, "grade": 4, "freq": 913, "jlpt": 2}],
        ]})
        self.write_yomitan_zip(self.jpdb, {"term_meta_bank_1.json": [
            ["日本語", "freq", {"reading": "にほんご",
                                "frequency": {"value": 4705, "displayValue": "4705"}}],
            ["日本語", "freq", {"reading": "にほんご",
                                "frequency": {"value": 140824, "displayValue": "140824㋕"}}],
            ["の", "freq", {"value": 1, "displayValue": "1㋕"}],
        ]})
        con = sqlite3.connect(self.kanjium)
        con.executescript("""
            CREATE TABLE edict(kanji TEXT, reading TEXT, okurigana TEXT, acc_pos TEXT);
            CREATE TABLE jukugo(jukugo TEXT, reading TEXT, acc_pos TEXT);
            CREATE TABLE yojijukugo(jukugo TEXT, reading TEXT, acc_pos TEXT);
            CREATE TABLE compverbs(compverb TEXT, reading TEXT, acc_pos TEXT);
            INSERT INTO jukugo VALUES ('一部', 'いちぶ', '2');
        """)
        con.commit()
        con.close()

    def words(self):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(
                "SELECT kanji, reading, glosses, reading_rules, source, seq, tags, extra"
                " FROM words").fetchall()
        finally:
            con.close()

    def term_meta(self):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(
                "SELECT term, reading, source, kind, value FROM term_meta"
                " ORDER BY term, reading").fetchall()
        finally:
            con.close()

    def test_legacy_schema_rebuilds_and_merges_by_sequence(self):
        with sqlite3.connect(self.db) as con:
            con.execute("CREATE TABLE words(id INTEGER PRIMARY KEY, kanji TEXT, reading TEXT, glosses TEXT)")
            con.execute("INSERT INTO words VALUES (1, '', '', 'legacy')")
        newer = time.time() + 100
        os.utime(self.db, (newer, newer))
        build_db.main()
        rows = self.words()
        self.assertEqual(len(rows), 3)  # 今日は, Ｎ響, and the Ｎ響 redirect
        row = [r for r in rows if r[5] == 1190860][0]
        kanji, reading, glosses, rules, source, seq, tags, extra = row
        self.assertEqual(kanji, "今日は;こんにちわ")
        self.assertEqual(reading, "こんにちは;こんにちわ")
        self.assertEqual(glosses, "good day, good afternoon, hello | now, nowadays, these days")
        self.assertEqual(json.loads(rules),
                         {"こんにちは": ["今日は"], "こんにちわ": ["こんにちわ"]})
        self.assertEqual(source, "jitendex")
        self.assertEqual(seq, 1190860)
        self.assertEqual(tags, "int uk")
        self.assertEqual(len(json.loads(extra)["examples"]), 1)
        # The redirect variant becomes a words row with the target's
        # definitions and a "Variant of" note.
        redirect = [r for r in rows if r[0] == "Ｎ響"][0]
        self.assertEqual(redirect[1], "エヌきょう")
        self.assertEqual(redirect[2], "NHK Symphony Orchestra")
        self.assertEqual(redirect[4], "jitendex")
        self.assertIsNone(redirect[5])
        self.assertEqual(json.loads(redirect[7])["notes"], ["Variant of Ｎ響"])
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM kanji").fetchone()[0], 1)
            self.assertEqual(con.execute(
                "SELECT strokes, grade, freq FROM kanji WHERE char='笑'").fetchone(),
                (10, 4, 913))
            self.assertEqual(con.execute(
                "SELECT value FROM meta WHERE key='schema_version'").fetchone()[0], "2")
        # JPDB first-wins: word-form rank kept, kana-form rank dropped.
        meta = self.term_meta()
        self.assertIn(("日本語", "にほんご", "jpdb", "freq",
                       json.dumps({"rank": 4705, "display": "4705"})), meta)
        self.assertNotIn(("日本語", "にほんご", "jpdb", "freq",
                          json.dumps({"rank": 140824, "display": "140824㋕"})), meta)
        self.assertIn(("の", "", "jpdb", "freq",
                       json.dumps({"rank": 1, "display": "1㋕"})), meta)
        self.assertIn(("一部", "いちぶ", "kanjium", "pitch",
                       json.dumps({"position": 2})), meta)
        # Once upgraded, the existing fast up-to-date path must still work.
        with mock.patch.object(build_db, "term_bank_rows",
                               side_effect=AssertionError("unexpected rebuild")):
            build_db.main()

    def test_progress_lines_appear_during_build(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            build_db.main()
        text = out.getvalue()
        self.assertIn("compiling into the database", text)
        self.assertIn("building Jitendex", text)
        self.assertIn("building KANJIDIC", text)
        self.assertIn("jitendex: term_bank_1.json: 3 entries", text)
        self.assertIn("jitendex redirects: term_bank_1.json: 1 redirects", text)
        self.assertIn("kanjidic: kanji_bank_1.json: 1 entries", text)
        self.assertIn("jpdb: term_meta_bank_1.json: 3 entries", text)
        self.assertIn("kanjium: jukugo: 1 entries", text)
        self.assertIn("merging entries into words", text)
        self.assertIn("resolving redirects", text)
        self.assertRegex(text, r"wrote .* in \d+s")

    def test_corrupt_zip_aborts_without_losing_previous_db(self):
        build_db.main()
        self.assertEqual(len(self.words()), 3)
        self.assertFalse(Path(str(self.db) + ".tmp").exists())

        # "Corrupt" the jitendex zip: valid container and index, truncated
        # term bank, so the streaming parser dies mid-insert.
        with zipfile.ZipFile(self.jitendex, "w") as z:
            z.writestr("index.json", json.dumps(
                {"title": "jitendex", "format": 3, "revision": "test"}))
            z.writestr("term_bank_1.json", '[["今日は", "こんにちは", "", "", 200, ')
        newer = time.time() + 10  # force rebuild: zips newer than the DB
        for path in (self.jitendex, self.kanjidic, self.jpdb, self.kanjium):
            os.utime(path, (newer, newer))
        with self.assertRaises(SystemExit):
            build_db.main()
        self.assertFalse(Path(str(self.db) + ".tmp").exists())
        self.assertEqual(len(self.words()), 3)  # old DB untouched


class DownloadMeterTests(unittest.TestCase):
    """download: curl's progress meter (percent, speed, ETA) on a terminal,
    silence everywhere else so pipes and tests stay clean."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def argv_for(self, tty):
        class FakeStderr:
            def isatty(self):
                return tty

            def write(self, *_):
                pass

        ran = []
        dest = str(Path(self.tmp.name) / "asset.zip")
        with mock.patch.object(build_db.sys, "stderr", FakeStderr()), \
             mock.patch.object(build_db.subprocess, "run", self.fake_run(ran)):
            build_db.download("https://example.com/a.zip", dest)
        return ran[0]

    @staticmethod
    def fake_run(ran):
        def run(cmd, check):
            Path(cmd[-2]).write_bytes(b"stub asset")  # -o dest, url
            ran.append(cmd)
            return 0

        return run

    def test_terminal_shows_the_meter(self):
        argv = self.argv_for(tty=True)
        self.assertNotIn("-s", argv)
        self.assertIn("-fSL", argv)
        self.assertIn("--max-filesize", argv)

    def test_pipe_stays_silent(self):
        self.assertIn("-s", self.argv_for(tty=False))

    def test_interrupted_part_file_does_not_count_as_downloaded(self):
        part = Path(self.tmp.name) / "asset.zip.part"
        part.write_bytes(b"half a download")
        ran = []
        with mock.patch.object(build_db.subprocess, "run", self.fake_run(ran)):
            build_db.download("https://example.com/a.zip",
                              str(Path(self.tmp.name) / "asset.zip"))
        self.assertEqual(len(ran), 1)  # re-downloaded over the partial file
        self.assertTrue((Path(self.tmp.name) / "asset.zip").exists())
        self.assertFalse(part.exists())  # replaced by the completed download


if __name__ == "__main__":
    unittest.main()
