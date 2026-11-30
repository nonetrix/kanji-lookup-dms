#!/bin/bash
# Kanji Lookup trigger for Dux / DMS.
# Bind this to a key in your compositor (Hyprland / niri / sway, see README):
#   Hyprland:  bind = SUPER SHIFT, J, exec, /path/to/kanji-lookup-dms/scripts/trigger.sh
#   niri:      Mod+Shift+J { spawn "sh" "-c" "/path/to/kanji-lookup-dms/scripts/trigger.sh"; }
#
# What it does, mirroring the Omarchy original's smartTrigger:
#   1. Read the primary selection and the clipboard as text.
#   2. Hand both to the plugin daemon (`dms ipc call kanjiLookup
#      smartTrigger`), which picks the freshest one changed within the
#      last 5 seconds (its wl-paste --watch watchers timestamp changes)
#      and asks the widget to look it up -- or to start an OCR capture
#      when nothing is fresh.
#   3. Open the widget popout with the shell's widget IPC, if it is not
#      already open.
# If the daemon IPC is unavailable (plugin not loaded yet), fall back to
# opening the popout with the primary selection / clipboard text via
# `dms ipc call widget toggleQuery` -- note the shell may not deliver the
# query to a plugin popout, so the panel may open empty; typing still works.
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

open_popout() {
    # Only toggle when the popout is not already open, so a second press
    # does not close it. `widget status` output is shell-version dependent;
    # treat anything mentioning open/true/visible as open, and fall back to
    # toggling when the status call itself fails.
    local status=""
    status="$(dms ipc call widget status "$WIDGET_ID" 2>/dev/null || true)"
    if [[ -z $status ]]; then
        dms ipc call widget toggle "$WIDGET_ID" >/dev/null 2>&1 || true
    elif printf '%s' "$status" | grep -qiE 'open|true|visible'; then
        :
    else
        dms ipc call widget toggle "$WIDGET_ID" >/dev/null 2>&1 || true
    fi
}

if [[ $daemon_ok -eq 1 ]]; then
    open_popout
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
