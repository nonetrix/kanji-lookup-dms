#!/bin/bash
# Kanji Lookup trigger for Dux / DMS — bind to a key in your compositor
# (Hyprland / niri / sway, see README):
#   Hyprland:  bind = SUPER SHIFT, J, exec, /path/to/kanji-lookup-dms/scripts/trigger.sh
#   niri:      Mod+Shift+J { spawn "sh" "-c" "/path/to/kanji-lookup-dms/scripts/trigger.sh"; }
#
# Reads the primary selection and the clipboard, hands both to the
# daemon (`dms ipc call kanjiLookup smartTrigger`), which looks up the
# freshest one changed within the last 5 seconds — or starts an OCR
# capture when nothing is fresh — then opens the popout. If the daemon
# IPC is unavailable (plugin not loaded yet), falls back to opening the
# popout with the selection text via `dms ipc call widget toggleQuery`
# (the shell may not deliver the query to a plugin popout, so the panel
# may open empty; typing still works).
set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
WIDGET_ID="${KANJI_LOOKUP_WIDGET_ID:-kanjiLookup}"

primary="$(timeout 0.5s wl-paste --type text --primary 2>/dev/null || true)"
clipboard="$(timeout 0.5s wl-paste --type text 2>/dev/null || true)"

daemon_ok=0
if command -v dms >/dev/null 2>&1; then
    if dms ipc call kanjiLookup smartTrigger "$primary" "$clipboard" >/dev/null 2>&1; then
        daemon_ok=1
    fi
fi

if [[ $daemon_ok -eq 1 ]]; then
    bash "$PLUGIN_DIR/scripts/open-popout.sh" "$WIDGET_ID"
    exit 0
fi

# Fallback: no daemon. Prefer the primary selection, then the clipboard.
text="${primary:-$clipboard}"
if [[ -n ${text:-} ]]; then
    dms ipc call widget toggleQuery "$WIDGET_ID" "$text" >/dev/null 2>&1 \
        || dms ipc call widget toggle "$WIDGET_ID" >/dev/null 2>&1 || true
else
    dms ipc call widget toggle "$WIDGET_ID" >/dev/null 2>&1 || true
fi
