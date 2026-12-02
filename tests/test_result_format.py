"""Shared result formatting: one source of truth for word metadata.

Covers jlpt/pitch/frequency labels, the word and kanji meta lines, the
launcher tile comment/action round-trip and the streaming audio URL.
Runs the JS under node, same pattern as test_word_navigation.py.
"""

import json
from pathlib import Path
import subprocess
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "result-format.js"


def call(expression):
    script = SOURCE.read_text() + "\nconsole.log(JSON.stringify(" + expression + "));"
    result = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


HELLO = {
    "term": "今日は", "reading": "こんにちは",
    "glosses": "hello, good day, good afternoon",
    "jlpt": 3, "pitch": None,
    "freq": {"bccwj": {"rank": 4103, "display": "4103"},
             "jpdb": {"rank": 2214, "display": "2214㋕"}},
}


class JlptPitchFreqTests(unittest.TestCase):
    def test_jlpt_label(self):
        self.assertEqual(call("jlptLabel(3)"), "N3")
        self.assertEqual(call("jlptLabel(5)"), "N5")
        self.assertEqual(call("jlptLabel(1)"), "N1")
        self.assertEqual(call("jlptLabel(null)"), "")
        self.assertEqual(call("jlptLabel(0)"), "")
        self.assertEqual(call("jlptLabel(6)"), "")

    def test_pitch_label(self):
        self.assertEqual(call("pitchLabel(0)"), "Pitch 0")
        self.assertEqual(call("pitchLabel(1)"), "Pitch 1")
        self.assertEqual(call("pitchLabel(null)"), "")
        self.assertEqual(call("pitchLabel(undefined)"), "")

    def test_freq_label_picks_best_rank(self):
        self.assertEqual(call(f"freqLabel({json.dumps(HELLO['freq'])})"), "JPDB #2214")
        self.assertEqual(call("freqLabel({})"), "")
        self.assertEqual(call("freqLabel({bccwj: {rank: 4103}})"), "BCCWJ #4103")
        self.assertEqual(call("freqLabel({jpdb: {rank: 'high'}})"), "")

    def test_word_meta_line_joins_only_present_parts(self):
        self.assertEqual(
            call(f"wordMetaLine({json.dumps(HELLO)})"), "N3  ·  JPDB #2214")
        pitched = dict(HELLO, pitch=1)
        self.assertEqual(
            call(f"wordMetaLine({json.dumps(pitched)})"), "N3  ·  Pitch 1  ·  JPDB #2214")
        self.assertEqual(
            call("wordMetaLine({term: 'x', jlpt: null, pitch: null, freq: {}})"), "")
        self.assertEqual(call("wordMetaLine(null)"), "")

    def test_kanji_meta_line(self):
        self.assertEqual(
            call("kanjiMetaLine({strokes: 4, grade: 2, jlpt: 5})"),
            "4 strokes  ·  Grade 2  ·  N5")
        self.assertEqual(
            call("kanjiMetaLine({strokes: null, grade: null, jlpt: null})"), "")
        self.assertEqual(call("kanjiMetaLine(null)"), "")


class LauncherFormatTests(unittest.TestCase):
    def test_launcher_comment(self):
        self.assertEqual(
            call(f"launcherComment({json.dumps(HELLO)})"),
            "こんにちは — hello, good day, good afternoon")
        self.assertEqual(call("launcherComment({term: '火', glosses: 'fire'})"), "fire")

    def test_launcher_action_round_trip(self):
        action = call(f"launcherAction({json.dumps(HELLO)})")
        self.assertTrue(action.startswith("kanji:{"))
        self.assertEqual(call(f"parseLauncherAction({json.dumps(action)})"), {
            "term": "今日は", "reading": "こんにちは",
            "glosses": "hello, good day, good afternoon",
        })

    def test_parse_launcher_action_rejects_non_json_forms(self):
        self.assertIsNone(call("parseLauncherAction('kanji:火')"))
        self.assertIsNone(call("parseLauncherAction('open:火')"))
        self.assertIsNone(call("parseLauncherAction('kanji:{bad json')"))
        self.assertIsNone(call("parseLauncherAction(null)"))

    def test_launcher_item(self):
        item = call(f"launcherItem({json.dumps(HELLO)})")
        self.assertEqual(item["name"], "今日は")
        self.assertEqual(item["icon"], "unicode:今")
        self.assertEqual(item["comment"], "こんにちは — hello, good day, good afternoon")
        self.assertTrue(item["action"].startswith("kanji:{"))
        self.assertEqual(item["categories"], ["Kanji Lookup"])
        self.assertIn("こんにちは", item["keywords"])


class LauncherRowTests(unittest.TestCase):
    def test_searching_item_is_a_single_row(self):
        self.assertEqual(call("searchingItem('hello')"), [{
            "name": "Searching…",
            "icon": "material:hourglass_empty",
            "comment": "hello",
            "action": "none",
            "categories": ["Kanji Lookup"],
        }])

    def test_status_rows(self):
        self.assertEqual(call("lookupFailedItem('lookup failed (1)')"), {
            "name": "Dictionary lookup failed",
            "icon": "material:error",
            "comment": "lookup failed (1)",
            "action": "none",
            "categories": ["Kanji Lookup"],
        })
        self.assertEqual(call("noResultsItem()")["name"], "No results found")
        self.assertEqual(call("dictionarySetupItem()")["action"], "open:")

    def test_launcher_items_puts_main_first_and_caps_rows(self):
        data = {"main": HELLO, "related": [
            dict(HELLO, term="今日"), dict(HELLO, term="今日は"),
            dict(HELLO, term="こんにちは"), dict(HELLO, term="火"),
        ]}
        items = call(f"launcherItems({json.dumps(data)}, 3)")
        self.assertEqual([item["name"] for item in items], ["今日は", "今日", "今日は"])
        self.assertEqual(call("launcherItems({related: []}, 8)"), [call("noResultsItem()")])


class AudioUrlTests(unittest.TestCase):
    def test_audio_url_encodes_term_and_reading(self):
        self.assertEqual(
            call("audioUrl('今日は', 'こんにちは')"),
            "https://assets.languagepod101.com/dictionary/japanese/audiomp3.php"
            "?kanji=%E4%BB%8A%E6%97%A5%E3%81%AF&kana=%E3%81%93%E3%82%93%E3%81%AB%E3%81%A1%E3%81%AF")
        self.assertEqual(
            call("audioUrl('火', '')"),
            "https://assets.languagepod101.com/dictionary/japanese/audiomp3.php"
            "?kanji=%E7%81%AB&kana=%E7%81%AB")


if __name__ == "__main__":
    unittest.main()
