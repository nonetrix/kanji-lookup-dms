#!/bin/bash
# Open the Kanji Lookup popout showing WORD (Dux / DMS).
# Used by the launcher search provider (KanjiLookupLauncher.qml):
#   dms ipc call kanjiLookup lookup WORD  -> the daemon asks the widget to
#   look WORD up (via the pendingQuery global variable)
#   then the widget popout is opened, if it is not already open.
# With no WORD, just opens the popout (the widget shows the dictionary
# setup prompt when the database is missing).
set -euo pipefail

WIDGET_ID="${KANJI_LOOKUP_WIDGET_ID:-kanjiLookup}"
word="${1:-}"

if [[ -n $word ]] && command -v dms >/dev/null 2>&1; then
    dms ipc call kanjiLookup lookup "$word" >/dev/null 2>&1 || true
fi

# Same open-only-if-closed check as scripts/trigger.sh: `widget status`
# output is shell-version dependent, so treat anything mentioning
# open/true/visible as open, and toggle when the status call fails.
status="$(dms ipc call widget status "$WIDGET_ID" 2>/dev/null || true)"
if [[ -z $status ]]; then
    dms ipc call widget toggle "$WIDGET_ID" >/dev/null 2>&1 || true
elif printf '%s' "$status" | grep -qiE 'open|true|visible'; then
    :
else
    dms ipc call widget toggle "$WIDGET_ID" >/dev/null 2>&1 || true
fi
