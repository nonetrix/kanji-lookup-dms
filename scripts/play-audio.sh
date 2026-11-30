#!/bin/bash
# Play one word's pronunciation audio (see scripts/play-audio.py):
# JapanesePod101 first, a Wikimedia Commons recording second, never
# the JapanesePod101 "not available" placeholder; exits 4 when no
# source has audio, so the widget can say so with a toast.
# Usage: play-audio.sh <japanesepod101-url> <term>
set -uo pipefail
exec python3 "$(dirname -- "$0")/play-audio.py" "$@"
