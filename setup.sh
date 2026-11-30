#!/bin/bash
# Kanji Lookup setup for Dux / DMS.
# Run once after installing the plugin:
#   ~/.config/dms/plugins/kanjiLookup/setup.sh
# Safe to re-run: every step detects what is already done.
#
# What it does:
#   - offers the dictionary picker (scripts/pick-dictionaries.sh) and
#     builds the chosen Yomitan dictionaries (Jitendex, JMdict,
#     JMnedict, KANJIDIC, JPDB/BCCWJ frequency, JLPT levels, Kanjium
#     pitch) into ~/.local/share/kanji-lookup/jmdict.db via
#     scripts/build-db.py
#   - checks for the OCR / capture tools (tesseract jpn, slurp, grim,
#     wl-paste, wl-copy) and prints install commands when they are missing
#   - installs / links this plugin into ~/.config/dms/plugins/kanjiLookup
#     and reloads it in the running shell
#   - prints compositor keybind snippets for scripts/trigger.sh
# It never edits your compositor config for you.
set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
DATA_DIR="$HOME/.local/share/kanji-lookup"
DMS_PLUGINS_DIR="$HOME/.config/dms/plugins"
TARGET_DIR="$DMS_PLUGINS_DIR/kanjiLookup"
DEFAULT_KEY="SUPER+SHIFT+J"

say() { printf '%s\n' "$*"; }
die() { say "kanji-lookup setup: $*" >&2; exit 1; }

say "Kanji Lookup setup (Dux / DMS)"
say "==============================="

# --- dictionaries ---------------------------------------------------------
# The picker lists every dictionary (name, what it adds, size) and
# remembers the choice in ~/.local/share/kanji-lookup/dictionaries.json
# for rebuilds; re-open it any time from the panel's Dictionaries button
# or with: bash scripts/pick-dictionaries.sh
if [[ -f $DATA_DIR/jmdict.db ]]; then
    if KANJI_LOOKUP_DB="$DATA_DIR/jmdict.db" python3 "$PLUGIN_DIR/scripts/lookup-json.py" --check-db 2>/dev/null; then
        say "Dictionaries: already built ($DATA_DIR/jmdict.db)"
    else
        say "Dictionaries: need updating to the Yomitan dictionary set."
        read -rp "Rebuild from the latest dictionary releases? [Y/n] " reply || true
        case "${reply:-Y}" in
            [Yy]*|"")
                read -rp "Change which dictionaries are installed? [y/N] " pick || true
                case "${pick:-N}" in
                    [Yy]*) bash "$PLUGIN_DIR/scripts/pick-dictionaries.sh" --pick-only ;;
                esac
                say "Compiling the dictionaries takes a couple of minutes; progress lines follow below."
                python3 "$PLUGIN_DIR/scripts/build-db.py" \
                    || say "Rebuild failed; retry with: python3 $PLUGIN_DIR/scripts/build-db.py" ;;
            *) say "Update later with: python3 $PLUGIN_DIR/scripts/build-db.py" ;;
        esac
    fi
else
    say "Dictionaries are not built yet (about 130 MB to download for the full set)."
    bash "$PLUGIN_DIR/scripts/pick-dictionaries.sh" --pick-only
    read -rp "Download and build the chosen dictionaries now? (a few minutes) [Y/n] " reply || true
    case "${reply:-Y}" in
        [Yy]*|"")
            command -v python3 >/dev/null || die "python3 is required by scripts/build-db.py"
            say "Compiling the dictionaries takes a couple of minutes; progress lines follow below."
            python3 "$PLUGIN_DIR/scripts/build-db.py" \
                || die "dictionary build failed; retry with: python3 $PLUGIN_DIR/scripts/build-db.py"
            say "Dictionaries: built $DATA_DIR/jmdict.db" ;;
        *) say "Skipped. Until then the panel only shows a build hint. Later: python3 $PLUGIN_DIR/scripts/build-db.py" ;;
    esac
fi

# --- tools ----------------------------------------------------------------
missing=()
for tool in tesseract slurp grim wl-paste wl-copy; do
    command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
if ! tesseract --list-langs 2>/dev/null | grep -qx jpn; then
    missing+=("tesseract-data-jpn")
fi
if ((${#missing[@]})); then
    say ""
    say "Missing tools for OCR capture: ${missing[*]}"
    say "Install them with your package manager, for example:"
    say "  Arch:    sudo pacman -S tesseract-data-jpn tesseract-data-jpn_vert slurp grim wl-clipboard"
    say "  Debian:  sudo apt install tesseract-ocr-jpn tesseract-ocr-jpn-vert slurp grim wl-clipboard"
    say "  Fedora:  sudo dnf install tesseract-langpack-jpn slurp grim wl-clipboard"
    say "  NixOS:   add tesseract (with jpn data), slurp, grim and wl-clipboard to your"
    say "           systemPackages / home.packages, e.g. tesseract5 with jpn traineddata."
    say "Lookup (typing) works without these; only the Capture button needs them."
else
    say "OCR tools: all present (tesseract jpn, slurp, grim, wl-paste, wl-copy)"
fi

# --- install into DMS -----------------------------------------------------
say ""
if [[ "$PLUGIN_DIR" != "$TARGET_DIR" ]]; then
    mkdir -p "$DMS_PLUGINS_DIR"
    if [[ -L $TARGET_DIR ]]; then
        # e.g. Home Manager manages this link: never replace it with a
        # direct link to the resolved store path (readlink -f above), or
        # the next nixos-rebuild would just put its own link back anyway.
        say "Plugin already linked at $TARGET_DIR -> $(readlink "$TARGET_DIR"); leaving it alone."
    elif [[ -d $TARGET_DIR ]]; then
        say "Plugin already installed at $TARGET_DIR (a real directory, not a link)."
        say "Update it by copying this checkout over it, or remove it to link instead."
    else
        ln -sfn "$PLUGIN_DIR" "$TARGET_DIR"
        say "Linked: $TARGET_DIR -> $PLUGIN_DIR"
    fi
else
    say "Plugin is already at $TARGET_DIR"
fi

if command -v dms >/dev/null 2>&1; then
    dms ipc call plugins reload kanjiLookup >/dev/null 2>&1 \
        && say "Reloaded plugin in the running shell." \
        || say "Could not hot-reload (is DMS running?). Try: dms restart"
    say "Then enable it in Settings -> Plugins, and add the Kanji Lookup widget to your bar."
else
    say "dms not found on PATH; start DMS, then enable the plugin in Settings -> Plugins"
    say "and add the Kanji Lookup widget to your bar."
fi

# --- keybind --------------------------------------------------------------
say ""
say "Shortcut: bind scripts/trigger.sh in your compositor (default $DEFAULT_KEY)."
say "It looks up the freshest selection, or starts an OCR capture."
say ""
say "Hyprland (~/.config/hypr/hyprland.conf):"
say "  bind = $DEFAULT_KEY, exec, bash $PLUGIN_DIR/scripts/trigger.sh"
say ""
say "niri (~/.config/niri/config.kdl):"
say "  Mod+Shift+J { spawn \"sh\" \"-c\" \"bash $PLUGIN_DIR/scripts/trigger.sh\"; }"
say ""
say "sway (~/.config/sway/config):"
say "  bindsym \$mod+Shift+j exec bash $PLUGIN_DIR/scripts/trigger.sh"
say ""
say "Done. Click the 辞 widget in the bar, or press the shortcut."
[[ -f $DATA_DIR/jmdict.db ]] || say "Dictionaries still missing: python3 $PLUGIN_DIR/scripts/build-db.py"
