#!/usr/bin/env python3
"""Play one word's pronunciation audio, trying sources in order.

JapanesePod101 (Yomitan's default audio source, the same endpoint
Jisho.org uses) serves a fixed "the audio for this is currently not
available" recording for words it has no audio for — the same file
every time (52,288 bytes, md5 7e2c2f954ef6051373ba916f000168dc),
HTTP 200, so a player streaming the URL cannot tell it from a real
clip. The clip is therefore downloaded first and checked: a
placeholder is skipped, never played. If JapanesePod101 has no real
clip, Wikimedia Commons is tried — Wiktionary's pronunciation
recordings (`Ja-<romaji>(<term>).ogg` for kanji words,
`Ja-<term>.ogg` for kana words), found through its search API. Only
when every source fails does this exit 4, so the widget can say
"audio not available" instead of playing the placeholder.

Usage: play-audio.py <japanesepod101-url> <term>
Plays with mpv, else ffplay (exec, so the exit code is the player's).
Exit 0 when something played, 2 usage error, 3 no player installed,
4 no audio from any source.
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

# The JapanesePod101 "not available" placeholder, verified 2026-11-29:
# byte-identical for ロスレス and for a nonsense word.
PLACEHOLDER_SIZE = 52288
PLACEHOLDER_MD5 = "7e2c2f954ef6051373ba916f000168dc"

USER_AGENT = "kanji-lookup-dms/1.0 (contact: nonetrix@protonmail.com)"
DOWNLOAD_TIMEOUT = 10
API_TIMEOUT = 8

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
COMMONS_AUDIO_EXTS = (".ogg", ".oga", ".mp3", ".wav")


def is_placeholder(data):
    """True when data is the JapanesePod101 placeholder clip."""
    return len(data) == PLACEHOLDER_SIZE and \
        hashlib.md5(data).hexdigest() == PLACEHOLDER_MD5


def download(url, timeout=DOWNLOAD_TIMEOUT):
    """Fetch url, or None on any failure (network, HTTP error, timeout)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except (urllib.error.URLError, OSError, ValueError):
        return None


def download_json(url, timeout=API_TIMEOUT):
    data = download(url, timeout=timeout)
    if data is None:
        return None
    try:
        return json.loads(data)
    except ValueError:
        return None


def commons_title_matches(title, term):
    """True when a Commons file title is a Wiktionary pronunciation
    recording of term: `Ja-<romaji>(<term>).ogg` for kanji words,
    `Ja-<term>.ogg` for kana words. Anything else (podcasts, images,
    recordings of other words) is not it."""
    if not title.startswith("File:Ja-"):
        return False
    name = title[len("File:Ja-"):]
    if not name.lower().endswith(COMMONS_AUDIO_EXTS):
        return False
    stem = name.rsplit(".", 1)[0]
    if "(" in stem and stem.endswith(")"):
        return stem.rsplit("(", 1)[1][:-1] == term
    return stem == term


def commons_audio_url(term):
    """Direct download URL for a Commons pronunciation recording of
    term, or None when there is none."""
    search = urllib.parse.urlencode({
        "action": "query", "format": "json", "list": "search",
        "srsearch": "filetype:audio " + term, "srnamespace": "6",
        "srlimit": "10",
    })
    found = download_json(COMMONS_API + "?" + search)
    if not found:
        return None
    titles = [hit["title"]
              for hit in found.get("query", {}).get("search", [])
              if "title" in hit]
    pick = next((t for t in titles if commons_title_matches(t, term)), None)
    if pick is None:
        return None
    info = urllib.parse.urlencode({
        "action": "query", "format": "json", "prop": "imageinfo",
        "iiprop": "url", "titles": pick,
    })
    found = download_json(COMMONS_API + "?" + info)
    if not found:
        return None
    for page in found.get("query", {}).get("pages", {}).values():
        for item in page.get("imageinfo") or []:
            if item.get("url"):
                return item["url"]
    return None


def save_clip(data, suffix):
    """One fixed temp path per suffix, overwritten on every play so
    nothing accumulates; returns the path."""
    path = os.path.join(tempfile.gettempdir(), "kanji-lookup-audio" + suffix)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def play(path):
    """Exec the player on a downloaded clip. Never returns on success;
    returns 3 when no player is installed."""
    if shutil.which("mpv"):
        os.execvp("mpv", ["mpv", "--no-video", "--really-quiet", path])
    if shutil.which("ffplay"):
        os.execvp("ffplay", ["ffplay", "-nodisp", "-autoexit",
                             "-loglevel", "error", path])
    print("play-audio: need mpv or ffplay to play pronunciation audio",
          file=sys.stderr)
    return 3


def main(argv):
    if len(argv) != 3:
        print("usage: play-audio.py <japanesepod101-url> <term>",
              file=sys.stderr)
        return 2
    url, term = argv[1], argv[2]

    data = download(url)
    if data and not is_placeholder(data):
        return play(save_clip(data, ".mp3"))

    commons = commons_audio_url(term)
    if commons:
        data = download(commons)
        if data:
            suffix = os.path.splitext(urllib.parse.urlparse(commons).path)[1] or ".ogg"
            return play(save_clip(data, suffix))

    print("audio not available for “" + term + "”", file=sys.stderr)
    return 4


if __name__ == "__main__":
    sys.exit(main(sys.argv))
