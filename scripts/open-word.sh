#!/bin/bash
# Open the Kanji Lookup popout showing WORD (Dux / DMS).
# Used by the launcher search provider (KanjiLookupLauncher.qml):
#   dms ipc call kanjiLookup lookup WORD  -> the daemon asks the widget to
#   look WORD up (via the pendingQuery global variable)
#   then the widget popout is opened, if it is not already open.
# With no WORD, just opens the popout (the widget shows the dictionary
# setup prompt when the database is missing).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
WIDGET_ID="${KANJI_LOOKUP_WIDGET_ID:-kanjiLookup}"
word="${1:-}"

if [[ -n $word ]] && command -v dms >/dev/null 2>&1; then
    dms ipc call kanjiLookup lookup "$word" >/dev/null 2>&1 || true
fi

bash "$SCRIPT_DIR/open-popout.sh" "$WIDGET_ID"
