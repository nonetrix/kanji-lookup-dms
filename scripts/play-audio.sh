#!/bin/bash
# Play one pronunciation audio URL (streamed, nothing is downloaded).
# Used by KanjiLookupWidget.qml's speaker buttons; the URL comes from
# scripts/result-format.js (JapanesePod101, Yomitan's default audio
# source). Tries mpv, then ffplay. Exits non-zero when no player is
# installed or the stream cannot be played, so the widget can say so
# quietly instead of popping an error.
set -uo pipefail

url="${1:-}"
if [[ -z $url ]]; then
    echo "play-audio: no URL given" >&2
    exit 2
fi

if command -v mpv >/dev/null 2>&1; then
    exec mpv --no-video --really-quiet "$url"
elif command -v ffplay >/dev/null 2>&1; then
    exec ffplay -nodisp -autoexit -loglevel error "$url"
else
    echo "play-audio: need mpv or ffplay to play pronunciation audio" >&2
    exit 3
fi
