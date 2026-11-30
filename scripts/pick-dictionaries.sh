#!/bin/bash
# Kanji Lookup dictionary picker.
# Lets you choose which of the Yomitan dictionaries to download and
# build (default: all), remembers the choice in
# ~/.local/share/kanji-lookup/dictionaries.json for rebuilds, and
# rebuilds the database when the choice changed.
#
#   bash pick-dictionaries.sh              pick, then rebuild + reload
#   bash pick-dictionaries.sh --pick-only  pick and save only (setup.sh
#                                          builds afterwards)
#
# The list comes from scripts/build-db.py --list-sources, so there is
# one source of truth for names, descriptions and sizes. The picker
# itself uses whiptail when available, then dialog, then a plain
# numbered prompt — no heavy TUI dependency. Non-interactive runs
# (no tty) keep the saved selection, or all dictionaries when there
# is none yet, and never prompt.
set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
DATA_DIR="$HOME/.local/share/kanji-lookup"
SELECTION_FILE="$DATA_DIR/dictionaries.json"
BUILD_DB="$PLUGIN_DIR/scripts/build-db.py"

PICK_ONLY=0
[[ "${1:-}" == "--pick-only" ]] && PICK_ONLY=1

say() { printf '%s\n' "$*"; }

mapfile -t SOURCE_LINES < <(python3 "$BUILD_DB" --list-sources)
IDS=(); TITLES=(); DESCS=(); SIZES=()
for line in "${SOURCE_LINES[@]}"; do
    IFS='|' read -r id title desc size <<< "$line"
    IDS+=("$id"); TITLES+=("$title"); DESCS+=("$desc"); SIZES+=("$size")
done

current_selection() {
    python3 - "$SELECTION_FILE" "${IDS[*]}" <<'EOF' 2>/dev/null || echo "${IDS[*]}"
import json, sys
path = sys.argv[1]
all_ids = sys.argv[2].split()
try:
    with open(path, encoding="utf-8") as f:
        saved = json.load(f)
    print(" ".join(i for i in all_ids if saved.get(i, True)))
except (OSError, ValueError):
    print(" ".join(all_ids))
EOF
}

save_selection() {
    # $1: space-separated chosen ids (empty = all)
    mkdir -p "$DATA_DIR"
    python3 - "$SELECTION_FILE" "${IDS[*]}" "$1" <<'EOF'
import json, sys
path, all_ids, chosen = sys.argv[1], sys.argv[2].split(), set(sys.argv[3].split())
selection = {i: (i in chosen) for i in all_ids}
tmp = path + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(selection, f, indent=2, sort_keys=True)
    f.write("\n")
import os
os.replace(tmp, path)
EOF
}

CHOSEN="$(current_selection)"
if [[ -t 0 ]]; then
    say "Kanji Lookup dictionaries — pick which ones to install (default: all)."
    say ""
    if command -v whiptail >/dev/null 2>&1 || command -v dialog >/dev/null 2>&1; then
        TOOL="$(command -v whiptail || command -v dialog)"
        ARGS=()
        for i in "${!IDS[@]}"; do
            STATE=OFF
            [[ " $CHOSEN " == *" ${IDS[$i]} "* ]] && STATE=ON
            ARGS+=("${IDS[$i]}" "${TITLES[$i]} — ${DESCS[$i]} (${SIZES[$i]})" "$STATE")
        done
        PICKED="$("$TOOL" --title "Kanji Lookup dictionaries" \
            --checklist "Space toggles, Enter confirms. Unselected dictionaries are not downloaded." \
            22 78 "${#IDS[@]}" "${ARGS[@]}" 3>&1 1>&2 2>&3)" || {
            say "Picker cancelled; keeping: $CHOSEN"
            exit 0
        }
        CHOSEN="$(printf '%s' "$PICKED" | tr -d '"')"
    else
        for i in "${!IDS[@]}"; do
            mark=" "
            [[ " $CHOSEN " == *" ${IDS[$i]} "* ]] && mark="x"
            say "  [$mark] $((i + 1)). ${TITLES[$i]} — ${DESCS[$i]} (${SIZES[$i]})"
        done
        say ""
        read -rp "Enter numbers to install, separated by spaces (empty = all): " reply || true
        if [[ -z "${reply// /}" ]]; then
            CHOSEN="${IDS[*]}"
        else
            CHOSEN=""
            for n in $reply; do
                if [[ "$n" =~ ^[0-9]+$ ]] && (( n >= 1 && n <= ${#IDS[@]} )); then
                    CHOSEN+="${IDS[$((n - 1))]} "
                fi
            done
            CHOSEN="${CHOSEN% }"
        fi
    fi
    if [[ -z "${CHOSEN// /}" ]]; then
        say "Nothing selected; keeping all dictionaries."
        CHOSEN="${IDS[*]}"
    fi
fi

OLD="$(current_selection)"
save_selection "$CHOSEN"
say "Selected: $CHOSEN"

if [[ "$PICK_ONLY" == 1 ]]; then
    exit 0
fi

if [[ "$CHOSEN" == "$OLD" && -f "$DATA_DIR/jmdict.db" ]]; then
    say "Selection unchanged; database is already built."
    exit 0
fi

say ""
say "Building dictionaries (downloads what is missing, then compiles)…"
python3 "$BUILD_DB" || {
    say "Build failed; retry with: python3 $BUILD_DB"
    exit 1
}
if command -v dms >/dev/null 2>&1; then
    dms ipc call plugins reload kanjiLookup >/dev/null 2>&1 \
        && say "Reloaded plugin in the running shell." \
        || say "Could not hot-reload (is DMS running?). Try: dms restart"
fi
if [[ -t 0 ]]; then
    read -rp "Press Enter to close " _ || true
fi
