"""Pronunciation audio fallback: the JapanesePod101 placeholder check
and the Wikimedia Commons title filter. No network here: the
download/play path is exercised by hand against the live endpoints."""

import hashlib
import importlib.util
import unittest
from pathlib import Path
import sys

# play-audio.py has a hyphen, so it is loaded by path, not imported.
_SPEC = importlib.util.spec_from_file_location(
    "play_audio",
    Path(__file__).resolve().parents[1] / "scripts" / "play-audio.py")
play_audio = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(play_audio)


class PlaceholderTests(unittest.TestCase):
    def test_known_placeholder_hash_is_recognised(self):
        # The check is the file's md5, not its bytes: point the
        # constant at a throwaway blob's hash and confirm detection.
        blob = b"not the real placeholder, just bytes for the hash"
        old_md5, old_size = play_audio.PLACEHOLDER_MD5, play_audio.PLACEHOLDER_SIZE
        try:
            play_audio.PLACEHOLDER_MD5 = hashlib.md5(blob).hexdigest()
            play_audio.PLACEHOLDER_SIZE = len(blob)
            self.assertTrue(play_audio.is_placeholder(blob))
        finally:
            play_audio.PLACEHOLDER_MD5, play_audio.PLACEHOLDER_SIZE = old_md5, old_size

    def test_other_audio_is_not_a_placeholder(self):
        self.assertFalse(play_audio.is_placeholder(b"some other mp3 bytes"))


class CommonsTitleTests(unittest.TestCase):
    def test_kanji_word_with_romaji_prefix(self):
        self.assertTrue(play_audio.commons_title_matches("File:Ja-nihon(日本).ogg", "日本"))
        self.assertTrue(play_audio.commons_title_matches("File:Ja-nippon(日本).ogg", "日本"))

    def test_kana_word_without_parentheses(self):
        self.assertTrue(play_audio.commons_title_matches("File:Ja-ありがとう.ogg", "ありがとう"))

    def test_other_files_rejected(self):
        self.assertFalse(play_audio.commons_title_matches(
            "File:Episode 31-Japan in the New Pacific--maritime history podcast series "
            "Revolution at Sea (2021) by John Curtis Perry.wav", "日本"))
        self.assertFalse(play_audio.commons_title_matches("File:Ja-nihon(日本).ogg", "日本語"))
        self.assertFalse(play_audio.commons_title_matches("File:Ja-nihon(日本).png", "日本"))


if __name__ == "__main__":
    unittest.main()
