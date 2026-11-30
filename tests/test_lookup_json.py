"""End-to-end JSON lookup tests against the build-db.py SQLite schema."""

import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "lookup-json.py"

WORDS = [
    (1, "読む;讀む", "よむ;ヨム", "to read"),
    (2, "読書", "どくしょ", "reading"),
    (3, "桜", "さくら;サクラ", "cherry blossom"),
    (4, "桜並木", "さくらなみき", "cherry-lined road"),
    (5, "日本語", "にほんご", "Japanese language"),
    (6, "勉強", "べんきょう", "study"),
    (7, "話す", "はなす", "to speak"),
    (8, "", "なにか;ナニカ", "something"),
    (9, "漢字;汉字", "かんじ;カンジ", "kanji"),
    (10, "漢語", "かんご", "Sino-Japanese word"),
    (11, "漢字", "かんじ", "Chinese character"),
    (12, "日本", "にほん", "Japan"),
    (13, "語学", "ごがく", "language study"),
    (14, "学校学", "がっこうがく", "school study"),
    (15, "𠀀野;𠀀原", "あらの", "field"),
    (16, "はなす", "ハナス", "phonetic spelling"),
    (17, "100%完成", "ひゃくぱーせんとかんせい", "complete"),
    (18, "読_本", "よみほん", "literal underscore"),
    (19, "詠む", "ヨム;よむ", "to recite"),
    (20, "使丁", "してい", "reading-only sentence distractor"),
    (21, "一生懸命", "いっしょうけんめい", "with all one's might"),
    (22, "ラーメン", "らーめん", "ramen"),
    (23, "コーヒー豆", "コーヒーまめ", "coffee beans; the ー is legitimate"),
    (24, "一ヶ月", "いっかげつ", "one month; the 一 is legitimate"),
    (25, "今日は", "こんにちは;こんにちわ", "hello, good day, good afternoon"),
    (26, "やあ", "やあ", "hello, hi"),
    (27, "おはよう", "おはよう", "good morning"),
    (28, "どうも", "どうも", "thank you, thanks | much (thanks), very (sorry), quite (regret) | quite, really, mostly | somehow | in spite of oneself, try as one might, no matter how hard one may try (to, not to) | greetings, hello, goodbye"),
    (29, "火", "ひ", "fire, flame, blaze"),
    (34, "ファイア", "ファイア", "fire"),
    (43, "火事", "かじ", "fire, conflagration"),
    (35, "東京", "とうきょう", ""),
    (36, "", "の", ""),
    (37, "何者", "なにもの", "who, what kind of person"),
    (38, "誰", "だれ", "who"),
    (39, "日", "にち", "Japan"),
    (40, "中", "ちゅう", "China"),
    (41, "中国", "ちゅうごく", "China"),
    (42, "日本", "にほん", "Japan"),
]
KANJI = [
    ("読", "read;reading", "ドク", "よ.む", 14, None, None),
    ("一", "one", "イチ", "ひと", 1, 1, None),
    ("桜", "cherry blossom", "オウ", "さくら", 10, 1, None),
    ("日", "day", "ニチ", "ひ", 4, 1, 42),
    ("本", "book", "ホン", "もと", 5, 1, None),
    ("語", "language", "ゴ", "かた.る", 14, 2, None),
    ("漢", "Chinese", "カン", "", 13, 3, None),
    ("字", "character", "ジ", "あざ", 6, 1, None),
    ("学", "study", "ガク", "まな.ぶ", 8, 1, None),
    ("𠀀", "first CJK extension B", "", "", 1, None, None),
]
TERM_META = [
    ("日本語", "にほんご", "jpdb", "freq", '{"rank": 4705, "display": "4705"}'),
    ("日本語", "にほんご", "bccwj", "freq", '{"rank": 160807, "display": "160807"}'),
    ("日本語", "にほんご", "jlpt", "jlpt", '{"level": 3}'),
    ("日本語", "にほんご", "kanjium", "pitch", '{"position": 0}'),
    ("火", "ひ", "kanjium", "pitch", '{"position": 1}'),
    ("今日は", "こんにちは", "kanjium", "pitch", '{"position": 0}'),
    ("の", "", "jpdb", "freq", '{"rank": 1, "display": "1㋕"}'),
    ("誰", "だれ", "jpdb", "freq", '{"rank": 199, "display": "199"}'),
    ("誰", "だれ", "bccwj", "freq", '{"rank": 161, "display": "161"}'),
    ("誰", "だれ", "jlpt", "jlpt", '{"level": 5}'),
    ("何者", "なにもの", "jpdb", "freq", '{"rank": 1675, "display": "1675"}'),
    ("何者", "なにもの", "bccwj", "freq", '{"rank": 4706, "display": "4706"}'),
    ("日", "にち", "bccwj", "freq", '{"rank": 106, "display": "106"}'),
    ("日", "にち", "jpdb", "freq", '{"rank": 2901, "display": "2901"}'),
    ("日", "にち", "jlpt", "jlpt", '{"level": 3}'),
    ("日本", "にほん", "jpdb", "freq", '{"rank": 803, "display": "803"}'),
    ("日本", "にほん", "jlpt", "jlpt", '{"level": 3}'),
    ("中", "ちゅう", "bccwj", "freq", '{"rank": 208, "display": "208"}'),
    ("中", "ちゅう", "jpdb", "freq", '{"rank": 303, "display": "303"}'),
    ("中", "ちゅう", "jlpt", "jlpt", '{"level": 3}'),
    ("中国", "ちゅうごく", "bccwj", "freq", '{"rank": 390, "display": "390"}'),
    ("中国", "ちゅうごく", "jpdb", "freq", '{"rank": 5427, "display": "5427"}'),
]


class JsonLookupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "jmdict.db"
        con = sqlite3.connect(self.db)
        con.executescript(
            'CREATE TABLE words(id INTEGER PRIMARY KEY, kanji TEXT, reading TEXT, glosses TEXT,'
            " reading_rules TEXT NOT NULL DEFAULT '{}',"
            " source TEXT NOT NULL DEFAULT '', seq INTEGER,"
            " tags TEXT NOT NULL DEFAULT '', extra TEXT NOT NULL DEFAULT '{}');"
            'CREATE TABLE kanji(char TEXT PRIMARY KEY, meanings TEXT, "on" TEXT, kun TEXT,'
            ' strokes INTEGER, grade INTEGER, freq INTEGER);'
            "CREATE TABLE term_meta(term TEXT NOT NULL, reading TEXT NOT NULL DEFAULT '',"
            " source TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL,"
            " PRIMARY KEY(term, reading, source, kind));"
            "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);"
        )
        con.executemany("INSERT INTO words(id, kanji, reading, glosses) VALUES (?,?,?,?)", WORDS)
        con.executemany("INSERT INTO kanji VALUES (?,?,?,?,?,?,?)", KANJI)
        con.executemany("INSERT INTO term_meta VALUES (?,?,?,?,?)", TERM_META)
        con.execute("INSERT INTO meta VALUES ('schema_version', '2')")
        con.execute("UPDATE words SET source='jitendex', tags='n', extra=? WHERE id=5",
                    (json.dumps({"examples": [{"ja": "日本語を勉強する", "en": "to study Japanese"}],
                                "notes": ["formal"]}),))
        con.execute("UPDATE words SET source='jitendex', tags='int uk' WHERE id=25")
        con.execute("UPDATE words SET source='jitendex', tags='n' WHERE id=29")
        con.execute("UPDATE words SET source='jmdict', tags='n' WHERE id=34")
        con.execute("UPDATE words SET source='jitendex', tags='n' WHERE id=43")
        con.execute("UPDATE words SET source='jitendex', tags='n abbr' WHERE id=40")
        con.execute("UPDATE words SET source='jmnedict', tags='place' WHERE id=35")
        con.commit()
        con.close()

    def run_lookup(self, query, *args, db=None, script=SCRIPT):
        env = dict(os.environ, KANJI_LOOKUP_DB=str(db if db is not None else self.db))
        return subprocess.run([sys.executable, str(script), query, *args],
                              env=env, text=True, capture_output=True, timeout=10)

    def result(self, query, *args):
        proc = self.run_lookup(query, *args)
        self.assertEqual((proc.returncode, proc.stderr), (0, ""), proc.stdout)
        return json.loads(proc.stdout)

    def test_exact_multi_kanji_word_keeps_metadata_and_alternatives(self):
        data = self.result("日本語")
        self.assertEqual((data["query"], data["matchKind"]), ("日本語", "exact"))
        self.assertEqual(data["main"]["id"], "5")
        self.assertEqual(data["main"]["term"], "日本語")
        self.assertEqual(data["main"]["reading"], "にほんご")
        self.assertEqual(data["main"]["spellings"], ["日本語"])
        self.assertEqual(data["main"]["readings"], ["にほんご"])
        self.assertEqual([k["char"] for k in data["kanji"]], ["日", "本", "語"])
        self.assertEqual(data["kanji"], data["main"]["kanji"])
        self.assertEqual((data["kanji"][0]["strokes"], data["kanji"][0]["grade"]),
                         (4, 1))
        self.assertIn("jlpt", data["kanji"][0])
        self.assertEqual(data["kanji"][0]["jlpt"], 5)
        # 日 is now a fixture word too: it shares 日 with 日本語, and
        # it has frequency data where 漢語 has none, so it sorts ahead.
        self.assertEqual([w["id"] for w in data["related"][:2]], ["12", "39"])
        self.assertEqual([k["char"] for k in data["related"][0]["kanji"]], ["日", "本"])

    def test_query_dependent_kanji_are_count_limited(self):
        query = "".join(chr(0x4e00 + index) for index in range(100))
        for args in [(), ("--entry-id", "999999")]:
            with self.subTest(args=args):
                data = self.result(query, *args)
                self.assertEqual([entry["char"] for entry in data["kanji"]], list(query[:32]))
        with sqlite3.connect(self.db) as con:
            con.execute("INSERT INTO words(id, kanji, reading, glosses) VALUES (30, ?, 'ながい', 'long entry')", (query,))
        exact = self.result(query)
        self.assertEqual(len(exact["main"]["kanji"]), 32)
        self.assertEqual(exact["kanji"], exact["main"]["kanji"])
        self.assertTrue(all(len(word["kanji"]) <= 32 for word in exact["related"]))

    def test_oversized_query_is_rejected_before_database_access(self):
        accepted = self.result("あ" * 4096)
        self.assertEqual(len(accepted["query"]), 4096)
        rejected = self.run_lookup("あ" * 4097, db=self.db.parent / "missing.db")
        self.assertEqual((rejected.returncode, rejected.stdout), (2, ""))
        self.assertIn("Text is too long", rejected.stderr)
        supplementary = self.result("𠀀" * 4096)
        self.assertEqual(len(supplementary["query"]), 4096)
        rejected = self.run_lookup("𠀀" * 4097)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("Text is too long", rejected.stderr)

    def test_alternate_spelling_and_reading_are_exact(self):
        spelling = self.result("讀む")
        self.assertEqual(spelling["main"]["term"], "讀む")
        self.assertEqual(spelling["main"]["spellings"], ["読む", "讀む"])
        self.assertTrue(spelling["kanji"][0]["unavailable"])
        reading = self.result("ヨム")
        self.assertEqual(reading["matchKind"], "reading")
        self.assertEqual(reading["main"]["term"], "読む")
        self.assertEqual(reading["main"]["reading"], "ヨム")
        self.assertEqual(reading["main"]["readings"], ["よむ", "ヨム"])
        homophones = self.result("よむ")
        self.assertEqual(homophones["matchKind"], "reading")
        self.assertEqual(homophones["related"][0]["id"], "19")
        self.assertEqual(homophones["related"][0]["reading"], "よむ")

    def test_spelling_and_reading_restrictions_apply_in_both_directions(self):
        rows = [
            (30, "河口;川口", "かこう;かわぐち", "river mouth",
             {"かこう": ["河口"], "かわぐち": ["*"]}),
            (31, "閾値;しきい値;いき値", "いきち;しきいち", "threshold",
             {"いきち": ["閾値", "いき値"], "しきいち": ["閾値", "しきい値"]}),
            (32, "付いてる;付いている", "ついてる;ついている;ツイてる", "lucky",
             {"ついてる": ["付いてる"], "ついている": ["付いている"], "ツイてる": []}),
        ]
        with sqlite3.connect(self.db) as con:
            con.executemany("INSERT INTO words(id, kanji, reading, glosses, reading_rules) VALUES (?,?,?,?,?)",
                            [(*row[:4], json.dumps(row[4])) for row in rows])
        for query, term, reading in [
            ("川口", "川口", "かわぐち"),
            ("しきい値", "しきい値", "しきいち"),
            ("付いている", "付いている", "ついている"),
            ("しきいち", "閾値", "しきいち"),
            ("ついている", "付いている", "ついている"),
            ("ツイてる", "ツイてる", "ツイてる"),
        ]:
            with self.subTest(query=query):
                main = self.result(query)["main"]
                self.assertEqual((main["term"], main["reading"]), (term, reading))
        selected = self.result("付いている", "--entry-id", "32")["main"]
        self.assertEqual(selected["reading"], "ついている")
        # Related entries use the same restriction-aware display path.
        related = self.result("川")["related"]
        river = next(word for word in related if word["id"] == "30")
        self.assertEqual((river["term"], river["reading"]), ("河口", "かこう"))

    def test_exact_spelling_precedes_reading_and_homonym_id_is_stable(self):
        spelling = self.result("はなす")
        self.assertEqual(spelling["main"]["id"], "16")
        homonyms = self.result("漢字")
        self.assertEqual(homonyms["main"]["id"], "9")
        self.assertEqual(homonyms["related"][0]["id"], "11")

    def test_selected_entry_id_is_authoritative_and_uses_its_term(self):
        selected = self.result("かんじ", "--entry-id", "11")
        self.assertEqual((selected["matchKind"], selected["main"]["id"]),
                         ("exact", "11"))
        self.assertEqual(selected["main"]["term"], "漢字")
        self.assertEqual(selected["related"][0]["id"], "9")
        selected_alternate = self.result("汉字", "--entry-id", "9")
        self.assertEqual(selected_alternate["main"]["term"], "汉字")
        self.assertEqual([k["char"] for k in selected_alternate["kanji"]], ["汉", "字"])
        invalid = self.result("漢字", "--entry-id", "999999")
        self.assertEqual((invalid["matchKind"], invalid["main"], invalid["related"]),
                         ("none", None, []))

    def test_partial_query_has_no_main_and_word_kanji_is_ready(self):
        data = self.result("桜並")
        self.assertEqual((data["matchKind"], data["main"]), ("partial", None))
        self.assertEqual([k["char"] for k in data["kanji"]], ["桜", "並"])
        self.assertTrue(data["kanji"][1]["unavailable"])
        self.assertEqual(data["related"][0]["term"], "桜並木")
        self.assertEqual([k["char"] for k in data["related"][0]["kanji"]],
                         ["桜", "並", "木"])

    def test_kana_only_and_reading_only_entry(self):
        kana = self.result("なにか")
        self.assertEqual(kana["matchKind"], "reading")
        self.assertEqual(kana["main"]["term"], "なにか")
        self.assertEqual(kana["main"]["reading"], "なにか")
        self.assertEqual(kana["main"]["spellings"], [])
        self.assertEqual(kana["kanji"], [])
        self.assertEqual(self.result("ナニカ")["main"]["term"], "ナニカ")

    def test_distinct_kanji_and_supplementary_plane(self):
        duplicate = self.result("学校学")
        self.assertEqual([k["char"] for k in duplicate["kanji"]], ["学", "校"])
        supplementary = self.result("𠀀原")
        self.assertEqual([k["char"] for k in supplementary["kanji"]], ["𠀀", "原"])
        self.assertEqual(supplementary["kanji"][0]["meanings"],
                         "first CJK extension B")
        self.assertTrue(supplementary["kanji"][1]["unavailable"])

    def test_ocr_swaps_kanji_one_and_prolonged_sound_mark(self):
        kanji_one = self.result("ー生懸命")
        self.assertEqual(kanji_one["query"], "ー生懸命")
        self.assertEqual(kanji_one["matchKind"], "exact")
        self.assertEqual(kanji_one["main"]["term"], "一生懸命")
        self.assertEqual([k["char"] for k in kanji_one["kanji"]],
                         ["一", "生", "懸", "命"])
        self.assertEqual(kanji_one["kanji"][0]["meanings"], "one")
        katakana_mark = self.result("ラ一メン")
        self.assertEqual((katakana_mark["matchKind"], katakana_mark["main"]["term"]),
                         ("exact", "ラーメン"))
        legit_mark = self.result("ラーメン")
        self.assertEqual((legit_mark["matchKind"], legit_mark["main"]["term"]),
                         ("exact", "ラーメン"))
        for query in ("コーヒー豆", "一ヶ月"):
            with self.subTest(query=query):
                data = self.result(query)
                self.assertEqual((data["matchKind"], data["main"]["term"]),
                                 ("exact", query))

    def test_english_gloss_search_returns_japanese_entry(self):
        data = self.result("hello")
        self.assertEqual((data["query"], data["matchKind"]), ("hello", "english"))
        self.assertEqual(data["main"]["id"], "25")
        self.assertEqual(data["main"]["term"], "今日は")
        self.assertEqual(data["main"]["reading"], "こんにちは")
        self.assertEqual([k["char"] for k in data["kanji"]], ["今", "日"])
        self.assertIn("26", [w["id"] for w in data["related"]])

    def test_english_multiword_gloss_and_case(self):
        self.assertEqual(self.result("good afternoon")["main"]["id"], "25")
        self.assertEqual(self.result("HELLO")["main"]["id"], "25")
        self.assertEqual(self.result("good morning")["main"]["id"], "27")

    def test_english_partial_words_do_not_match(self):
        for query in ("hell", "cat"):
            with self.subTest(query=query):
                data = self.result(query)
                self.assertEqual((data["matchKind"], data["main"]), ("none", None))
        # "day" is a whole word inside "good day".
        self.assertEqual(self.result("day")["main"]["id"], "25")

    def test_english_first_sense_beats_later_sense(self):
        # "hello" is 今日は's first gloss but どうも's sixth sense.
        data = self.result("hello")
        self.assertEqual(data["main"]["id"], "25")
        # The other English matches come first in related, before the
        # compounds of the main word — どうも last among them.
        self.assertEqual([w["id"] for w in data["related"][:2]], ["26", "28"])

    def test_english_native_word_beats_loanword(self):
        # 火 "fire, flame, blaze" beats ファイア "fire": same sense, but
        # the fuller sense wins over the one-gloss loanword. It also
        # beats 火事 "fire, conflagration", an equally good match that
        # contains it: 火 is the word for "fire" itself, not an
        # abbreviation of 火事 (its entry carries no "abbr" tag), so
        # the one-character demotion does not apply to it.
        data = self.result("fire")
        self.assertEqual(data["main"]["id"], "29")
        self.assertEqual(data["main"]["term"], "火")
        self.assertEqual([w["id"] for w in data["related"]], ["43", "34"])

    def test_english_common_word_beats_rare_word(self):
        # "who" is an exact first-sense gloss for both, and 何者's sense
        # is fuller ("who, what kind of person") — but 誰 is far more
        # common (JPDB #199 vs #1675) and N5, so frequency breaks the
        # tie before fullness. 何者's lower id must not win: import
        # order is the last resort.
        data = self.result("who")
        self.assertEqual((data["main"]["id"], data["main"]["term"]), ("38", "誰"))
        self.assertEqual(data["main"]["freq"]["jpdb"]["rank"], 199)
        self.assertEqual(data["main"]["jlpt"], 5)
        self.assertIn("37", [w["id"] for w in data["related"]])

    def test_english_japan_prefers_word_over_single_kanji(self):
        # "japan" is an exact first-sense gloss for both 日 (にち) and
        # 日本 — but 日's BCCWJ #106 counts the character everywhere it
        # appears (dates, compounds), while as the standalone word にち
        # it is rare (JPDB #2901) and 日本 is JPDB #803. Frequency must
        # compare within one list, JPDB first, so 日本 wins.
        data = self.result("japan")
        self.assertEqual((data["main"]["id"], data["main"]["term"]), ("12", "日本"))
        self.assertEqual(data["main"]["freq"]["jpdb"]["rank"], 803)
        self.assertIn("39", [w["id"] for w in data["related"]])

    def test_english_china_prefers_full_word_over_abbreviation(self):
        # "china" is an exact first-sense gloss for both 中 (ちゅう) and
        # 中国 — but 中 is the abbreviation (its entry carries the
        # "abbr" tag), and frequency cannot tell them apart (中/ちゅう
        # is JPDB #303 as "middle", not as "China", while 中国 is JPDB
        # #5427). A one-character term inside an equally good match is
        # demoted when the dictionary marks it as an abbreviation, so
        # 中国 wins.
        data = self.result("china")
        self.assertEqual((data["main"]["id"], data["main"]["term"]), ("41", "中国"))
        self.assertIn("40", [w["id"] for w in data["related"]])

    def test_english_duplicate_dictionary_entries_appear_once(self):
        # 日本 is in the fixture twice (ids 12 and 42), as it is in the
        # real database from Jitendex and JMdict: the same entry twice
        # is one result. Different senses or readings of a word are
        # different entries, so the check is on (term, reading,
        # glosses), not on the headword alone.
        data = self.result("japan")
        triples = ([(data["main"]["term"], data["main"]["reading"],
                    data["main"]["glosses"])]
                   + [(w["term"], w["reading"], w["glosses"])
                      for w in data["related"]])
        self.assertEqual(len(triples), len(set(triples)))
        self.assertEqual(sum(1 for t in triples if t[0] == "日本"), 1)

    def test_english_first_sense_from_the_other_direction(self):
        self.assertEqual(self.result("thank you")["main"]["id"], "28")

    def test_japanese_query_still_wins_over_english(self):
        data = self.result("こんにちは")
        self.assertEqual((data["matchKind"], data["main"]["id"]), ("reading", "25"))

    def test_word_meta_pitch_freq_jlpt_examples_notes(self):
        data = self.result("日本語")
        main = data["main"]
        self.assertEqual(main["source"], "jitendex")
        self.assertEqual(main["tags"], "n")
        self.assertEqual(main["examples"],
                         [{"ja": "日本語を勉強する", "en": "to study Japanese"}])
        self.assertEqual(main["notes"], ["formal"])
        self.assertEqual(main["pitch"], 0)
        self.assertEqual(main["freq"], {
            "jpdb": {"rank": 4705, "display": "4705"},
            "bccwj": {"rank": 160807, "display": "160807"},
        })
        self.assertEqual(main["jlpt"], 3)
        self.assertEqual(data["kanji"][0]["freq"], 42)

    def test_pitch_on_main_and_absent_meta_is_empty(self):
        data = self.result("fire")
        self.assertEqual(data["main"]["pitch"], 1)
        self.assertEqual(data["main"]["freq"], {})
        self.assertIsNone(data["main"]["jlpt"])
        loan = next(w for w in data["related"] if w["id"] == "34")
        self.assertEqual(loan["source"], "jmdict")
        self.assertIsNone(loan["pitch"])
        self.assertEqual(loan["freq"], {})

    def test_frequency_row_without_reading_matches_the_word(self):
        data = self.result("の")
        self.assertEqual(data["main"]["term"], "の")
        self.assertEqual(data["main"]["freq"], {"jpdb": {"rank": 1, "display": "1㋕"}})

    def test_jmnedict_name_is_searchable(self):
        data = self.result("東京")
        self.assertEqual((data["matchKind"], data["main"]["id"]), ("exact", "35"))
        self.assertEqual((data["main"]["term"], data["main"]["reading"]),
                         ("東京", "とうきょう"))
        self.assertEqual(data["main"]["glosses"], "")
        self.assertEqual(data["main"]["source"], "jmnedict")
        self.assertEqual(data["main"]["tags"], "place")

    def test_check_db_rejects_v2_schema_without_meta_tables(self):
        no_meta = self.db.parent / "no-meta.db"
        with sqlite3.connect(no_meta) as con:
            con.execute("CREATE TABLE words(id INTEGER PRIMARY KEY, kanji TEXT, reading TEXT, glosses TEXT,"
                        " reading_rules TEXT NOT NULL DEFAULT '{}', source TEXT NOT NULL DEFAULT '',"
                        " seq INTEGER, tags TEXT NOT NULL DEFAULT '', extra TEXT NOT NULL DEFAULT '{}')")
            con.execute('CREATE TABLE kanji(char TEXT PRIMARY KEY, meanings TEXT, "on" TEXT, kun TEXT,'
                        " strokes INTEGER, grade INTEGER, freq INTEGER)")
        proc = self.run_lookup("--check-db", db=no_meta)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                         (2, "", "DB_OUTDATED\n"))
        # A v2 schema with the wrong version is outdated too.
        with sqlite3.connect(no_meta) as con:
            con.execute("CREATE TABLE term_meta(term TEXT, reading TEXT, source TEXT, kind TEXT, value TEXT,"
                        " PRIMARY KEY(term, reading, source, kind))")
            con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            con.execute("INSERT INTO meta VALUES ('schema_version', '1')")
        proc = self.run_lookup("--check-db", db=no_meta)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                         (2, "", "DB_OUTDATED\n"))

    def test_embedded_sentence_fallback_uses_longest_words_first(self):
        data = self.result("日本語を勉強しています")
        self.assertEqual((data["matchKind"], data["main"]), ("embedded", None))
        self.assertEqual([w["id"] for w in data["related"][:2]], ["5", "6"])
        kana_sentence = self.result("きれいにはなす")
        self.assertEqual(kana_sentence["related"][0]["id"], "16")
        self.assertIn("7", [word["id"] for word in kana_sentence["related"]])

    def test_embedded_sentence_includes_kana_only_and_longer_alternatives(self):
        with sqlite3.connect(self.db) as con:
            con.executemany("INSERT INTO words(id, kanji, reading, glosses) VALUES (?,?,?,?)", [
                (30, "", "テレビ", "television"),
                (31, "", "ラジオ", "radio"),
                (32, "字;漢文字", "じ;かんもじ", "characters"),
                (33, "", "を", "one-character particle"),
            ])
        for sentence, wanted in [("テレビをみます", "30"),
                                 ("ここにはラジオがあります", "31"),
                                 ("これは漢文字です", "32")]:
            with self.subTest(sentence=sentence):
                data = self.result(sentence)
                self.assertEqual(data["matchKind"], "embedded")
                ids = [word["id"] for word in data["related"]]
                self.assertIn(wanted, ids)
                self.assertNotIn("33", ids)

    def test_wildcards_and_quotes_are_literal(self):
        for query in ("桜%", "' OR 1=1 --", "\\"):
            with self.subTest(query=query):
                data = self.result(query)
                self.assertEqual((data["matchKind"], data["main"], data["related"]),
                                 ("none", None, []))
        self.assertEqual(self.result("100%")["related"][0]["id"], "17")
        self.assertEqual(self.result("読_")["related"][0]["id"], "18")

    def test_jlpt_resource_is_optional_and_values_are_validated(self):
        sandbox = self.db.parent / "standalone"
        scripts = sandbox / "scripts"
        resources = sandbox / "resources"
        scripts.mkdir(parents=True)
        script = scripts / "lookup-json.py"
        shutil.copy2(SCRIPT, script)

        missing = self.run_lookup("日本語", script=script)
        self.assertEqual(missing.returncode, 0, missing.stderr)
        self.assertIsNone(json.loads(missing.stdout)["kanji"][2]["jlpt"])

        resources.mkdir()
        levels = resources / "jlpt-levels.json"
        levels.write_text('{"語":5,"敬":2,"日":"N5","本":true,"読":6}',
                          encoding="utf-8")
        mapped = self.run_lookup("日本語", script=script)
        self.assertEqual(mapped.returncode, 0, mapped.stderr)
        self.assertEqual([k["jlpt"] for k in json.loads(mapped.stdout)["kanji"]],
                         [None, None, 5])

        levels.write_text("{broken", encoding="utf-8")
        malformed = self.run_lookup("日本語", script=script)
        self.assertEqual(malformed.returncode, 0, malformed.stderr)
        self.assertEqual([k["jlpt"] for k in json.loads(malformed.stdout)["kanji"]],
                         [None, None, None])

    def test_empty_query_has_complete_empty_json(self):
        expected = {
            "query": "", "matchKind": "none", "main": None, "kanji": [], "related": []
        }
        self.assertEqual(self.result(""), expected)
        missing = self.run_lookup("", db=self.db.parent / "missing.db")
        self.assertEqual((missing.returncode, missing.stderr), (0, ""))
        self.assertEqual(json.loads(missing.stdout), expected)

    def test_query_starting_with_dash_works_after_option_separator(self):
        proc = self.run_lookup("--", "-unexpected")
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        self.assertEqual(json.loads(proc.stdout)["query"], "-unexpected")

    def test_old_database_requests_a_rebuild_without_changing_it(self):
        legacy = self.db.parent / "legacy.db"
        with sqlite3.connect(legacy) as con:
            con.execute("CREATE TABLE words(id INTEGER PRIMARY KEY, kanji TEXT, reading TEXT, glosses TEXT)")
            con.execute("INSERT INTO words VALUES (1, '川口', 'かこう;かわぐち', 'river mouth')")
        before = legacy.read_bytes()
        for args in [("川口",), ("--check-db",)]:
            proc = self.run_lookup(*args, db=legacy)
            self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                             (2, "", "DB_OUTDATED\n"))
        self.assertEqual(legacy.read_bytes(), before)

    def test_check_db_is_silent_for_current_schema_and_detects_missing_db(self):
        current = self.run_lookup("--check-db")
        self.assertEqual((current.returncode, current.stdout, current.stderr), (0, "", ""))
        missing = self.run_lookup("--check-db", db=self.db.parent / "missing.db")
        self.assertEqual((missing.returncode, missing.stdout, missing.stderr),
                         (2, "", "DB_MISSING\n"))

    def test_missing_and_invalid_database_are_clean_errors(self):
        missing = self.run_lookup("桜", db=self.db.parent / "missing.db")
        self.assertEqual((missing.returncode, missing.stdout, missing.stderr),
                         (2, "", "DB_MISSING\n"))
        invalid_path = self.db.parent / "invalid.db"
        invalid_path.write_text("not sqlite", encoding="utf-8")
        invalid = self.run_lookup("桜", db=invalid_path)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertEqual(invalid.stdout, "")
        self.assertIn("database error", invalid.stderr)


if __name__ == "__main__":
    unittest.main()
