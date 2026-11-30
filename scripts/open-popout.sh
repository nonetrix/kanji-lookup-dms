#!/bin/bash
# Open the Kanji Lookup popout, only if it is not already open.
# `widget status` output is shell-version dependent, so treat anything
# mentioning open/true/visible as open, and toggle when the status
# call itself fails. Used by scripts/trigger.sh and scripts/open-word.sh.
set -euo pipefail

WIDGET_ID="${1:-${KANJI_LOOKUP_WIDGET_ID:-kanjiLookup}}"

status="$(dms ipc call widget status "$WIDGET_ID" 2>/dev/null || true)"
if [[ -z $status ]]; then
    dms ipc call widget toggle "$WIDGET_ID" >/dev/null 2>&1 || true
elif printf '%s' "$status" | grep -qiE 'open|true|visible'; then
    :
else
    dms ipc call widget toggle "$WIDGET_ID" >/dev/null 2>&1 || true
fi
