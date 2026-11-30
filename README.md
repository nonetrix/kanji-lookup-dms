# Kanji Lookup for Dux / DMS

Select Japanese text, copy it, or capture it off the screen with OCR, and the
reading and meaning come up immediately. An offline dictionary for the Dux
(DankMaterialShell) bar, built from the standard Yomitan dictionary set:
Jitendex, JMdict, JMnedict, KANJIDIC, JPDB and BCCWJ frequency, JLPT word
levels, and Kanjium pitch accent (see [First run](#first-run-and-the-dictionaries)).

This is a port of the Omarchy plugin
[Expri-commits/kanji-lookup](https://github.com/Expri-commits/kanji-lookup)
(v0.1.3) to Dux Modular Shell / DankMaterialShell. The dictionary engine is
unchanged; only the shell integration was rewritten (see
[Port notes](#port-notes) below).

The goal is a quick answer: look a word up and get back to what you were
reading. This is not a study tool and will not become one; it does not teach
Japanese, and features like Anki integration are out of scope.

The panel shows the kanji that make up the word as small cards, the focused
word with its reading and full definition, and related entries underneath.
Every word shows one metadata line — JLPT level, pitch-accent position and
best frequency rank, e.g. `N3 · Pitch 1 · JPDB #2214` — and a ▶ button
streams its pronunciation (see below). Clicking a related entry focuses it
and puts the previous word first in the list. Tab moves through cards and
entries, Enter or Space opens one, Escape closes the panel. Kanji cards show
meanings, on/kun readings, strokes, grade and JLPT level (kanji levels are
estimated from community study lists, see resources/README.md; word levels
come from the JLPT dictionary itself).

> **Status: v0.1.0.** The dictionary rebuild and the widget have been
> tested on a live DMS install; the launcher rows and pronunciation audio
> below are new in this version — please file issues / PRs with what you
> find. The known-uncertain spots are listed in [Port notes](#port-notes).

## Install

```sh
git clone https://github.com/nonetrix/kanji-lookup-dms ~/.config/dms/plugins/kanjiLookup
# or: clone it anywhere, then run its setup.sh — it symlinks it in for you
bash ~/.config/dms/plugins/kanjiLookup/setup.sh
```

Then in DMS: Settings → Plugins → Scan → enable **Kanji Lookup**, and add
the widget to your bar (Settings → Bar → Add widget).

`setup.sh` also builds the dictionaries (see below), checks for the OCR
tools, and prints keybind snippets. It never edits your compositor config.

## First run and the dictionaries

Manual setup is required after installation: the dictionaries must be
downloaded and built locally through the setup wizard. The repository does
not ship the dictionary data. The build script downloads the Yomitan
dictionary set (about 130 MB for the full set), caches the files in
`~/.local/share/kanji-lookup/src/`, and compiles them into one sqlite
database (about 411 MB) at `~/.local/share/kanji-lookup/jmdict.db`. That
download and build is why the first run takes a few minutes — the build
prints a progress line per file as it compiles, so it no longer looks
frozen while it works. Running the script again skips the downloads and
finishes in under a second. After the build, lookups work fully offline;
the first lookup after a rebuild can take a few seconds while the
database loads into memory, then they are fast.

| Dictionary | What it adds |
| --- | --- |
| Jitendex (39 MB) | Improved JMdict: words, example sentences, notes |
| JMdict, English (15 MB) | JMdict words Jitendex does not have |
| JMnedict (11 MB) | Person, place and organisation names |
| KANJIDIC (0.7 MB) | Kanji readings, meanings, grade, strokes |
| JPDB frequency (6 MB) | Word frequency ranks (jpdb.io media corpus) |
| BCCWJ frequency (19 MB) | Word frequency ranks (written Japanese corpus) |
| JLPT word levels (0.1 MB) | JLPT N5–N1 levels for words (community lists) |
| Kanjium pitch accent (38 MB) | Pitch-accent positions for common words |

`setup.sh` asks which dictionaries to install (whiptail/dialog, or a
numbered prompt) and remembers the choice in
`~/.local/share/kanji-lookup/dictionaries.json`. Re-open the picker any
time from the panel's **Dictionaries** button in the footer, or by hand:

```sh
bash ~/.config/dms/plugins/kanjiLookup/scripts/pick-dictionaries.sh
```

Without `--pick-only` it rebuilds the database from the new selection and
reloads the plugin; with it, it only saves the choice for the next build.

Until the dictionaries are built, the panel opens with a **Run setup**
button; it opens the wizard in a terminal. You can also start it by hand:

```sh
bash ~/.config/dms/plugins/kanjiLookup/setup.sh
```

## Use

Click the 辞 button in the bar. The label is the kanji 辞, read ji, as in
辞書 (dictionary). You can bind a key as well; `setup.sh` prints the
snippets, because DMS keeps keybinds in your compositor config and no
plugin installs them silently.

```sh
# Hyprland (~/.config/hypr/hyprland.conf)
bind = SUPER SHIFT, J, exec, bash ~/.config/dms/plugins/kanjiLookup/scripts/trigger.sh

# niri (~/.config/niri/config.kdl)
Mod+Shift+J { spawn "sh" "-c" "bash ~/.config/dms/plugins/kanjiLookup/scripts/trigger.sh"; }

# sway (~/.config/sway/config)
bindsym $mod+Shift+j exec bash ~/.config/dms/plugins/kanjiLookup/scripts/trigger.sh
```

All snippets invoke the scripts through `bash` on purpose: the plugin
may live in a Nix store or another read-only checkout where the scripts
have no `+x` bit, and executing them directly would fail with `EACCES`.
The same applies to `setup.sh` — always run it as `bash setup.sh`, and
the widget's **Run setup** button does that too. `setup.sh` also leaves
an existing symlink at `~/.config/dms/plugins/kanjiLookup` alone, so it
never clobbers a Home Manager-managed link.

`scripts/trigger.sh` is the keybind entry point. It reads the primary
selection and clipboard, hands both to the plugin daemon
(`dms ipc call kanjiLookup smartTrigger`), which looks up the freshest
selection changed within the last 5 seconds and otherwise starts a region
capture, then opens the widget popout
(`dms ipc call widget toggle kanjiLookup`). Apps that never publish a
selection still work after Ctrl+C.

The Capture button (撮) starts a region capture: drag a box over Japanese
text and the result lands in the search field; a longer sentence lists the
dictionary words found in it. Uncertain readings are retried on a cleaned-up,
enlarged copy of the selection, which fixes outlined text on bright
backgrounds. Recognition is still imperfect on stylized fonts or clipped
characters.

English works too: type an English word and it searches the dictionary's
English glosses — `hello` finds 今日は (こんにちは), `good morning` finds
おはよう, `fire` finds 火. Matches are whole glosses (or whole words
inside one), so `hell` won't match `hello`. Ranking is by how central the
match is to the entry: a first-sense match beats a sixth-sense one
(`hello` is 今日は's first gloss but どうも's sixth), then a more common
word beats a rarer one with an equally good match (`who` is 誰, JPDB
#199, not 何者, JPDB #1675), and a fuller matching sense beats a
one-gloss loanword (火 "fire, flame, blaze" beats ファイア "fire"). The other English matches list first in related words,
before the compounds of the main word. Japanese matches always rank
first; English is only searched when the query has no Japanese characters
and nothing Japanese matched. No stemming yet, so `cats` won't find
`cat`.

Pronunciation audio is downloaded, then played: the speaker button on
the main word (and on related rows) plays the word from JapanesePod101 —
Yomitan's default audio source, the same endpoint Jisho.org uses — via
`scripts/play-audio.sh`, which tries `mpv` and then `ffplay`. The clip
is checked before it plays: JapanesePod101 serves a fixed "not
available" recording for words with no audio, which is skipped in
favour of a Wikimedia Commons recording (Wiktionary's pronunciation
audio) when one exists. The buttons only appear when one of those
players is installed; if no source has audio, the panel says so with a
toast ("Audio not available") and the button disables itself. No offline
audio is bundled (the Yomitan dictionary format has no audio field).

It is also a launcher search provider: open the DMS launcher and type
`kanji hello` (the trigger is `kanji`, changeable in the plugin settings).
Each match is a row — the term with a small kanji glyph icon, reading and
glosses underneath. Enter opens the panel on the word; right-click a row for
**Open in Kanji Lookup**, **Copy word**, **Copy reading** and **Copy definition**;
Shift+Enter pastes the term into the focused window. The launcher runs the
same `lookup-json.py` in the background (one lookup at a time, newer queries
replace older ones), so results appear a beat after typing; while it works
you see a "Searching…" row, and a failed lookup shows a "Dictionary lookup
failed" row instead of an empty list. If the dictionary is not built yet,
the launcher shows a single item that opens the panel, where the **Run
setup** button builds it. New files in an already-loaded plugin directory
need a shell restart to be picked up: after updating the plugin, run
`dms restart`.

The CLI uses the same lookup as the panel:

```sh
python3 scripts/lookup-json.py 敬語
```

You can also drive the plugin over IPC directly (daemon must be loaded):

```sh
dms ipc call kanjiLookup lookup 敬語        # open the panel on a word
dms ipc call kanjiLookup capture           # open the panel and start a capture
dms ipc call widget toggle kanjiLookup     # just open / close the panel
```

## Uninstall

Remove the plugin directory and the data directory:

```sh
rm -rf ~/.config/dms/plugins/kanjiLookup ~/.local/share/kanji-lookup
```

If you added the keybind, also remove the `trigger.sh` line from your
compositor config. If you installed the OCR data and don't need Japanese
elsewhere, remove `tesseract-data-jpn` / `tesseract-data-jpn_vert` (Arch)
or the equivalent for your distro.

## Resource limits

Finite background helpers run through `scripts/bounded-run.py`, which
enforces these deadlines and output budgets **before** data reaches the
shell:

| Helper | Deadline | Maximum stdout |
| --- | --- | --- |
| Dictionary lookup | 10 seconds | 1 MiB |
| OCR, including region selection | 120 seconds | 16 KiB |
| Dictionary schema check | 5 seconds | 1 KiB |

Each helper also has an 8 KiB stderr budget, including guard diagnostics.
Timeout, output overflow, or cancellation kills the helper's private
process group and its descendants. Oversized responses fail rather than
returning truncated JSON. Searches accept at most 4,096 characters.
Dictionary results and the panel both cap kanji cards at 32; related words
remain capped at 25.

The interactive setup wizard runs separately in a terminal, without these
background-helper deadlines. Selection watchers are intentionally
long-lived; they emit fixed state markers rather than selected text.

## Development

```sh
# live development: symlink your checkout in and reload without restarting
ln -sf ~/path/to/kanji-lookup-dms ~/.config/dms/plugins/kanjiLookup
dms ipc call plugins reload kanjiLookup
dms ipc call plugins list
```

Run the tests (same suite as the original; image tests skip when
Tesseract / ImageMagick are missing):

```sh
python3 -m unittest discover -s tests -v
```

## Port notes

What changed vs the Omarchy original, and what is still uncertain:

- **Shell API:** `manifest.json` + `BarWidget.qml` / `Panel.qml` using
  `qs.Commons` / `qs.Ui` (`BarWidget`, `Panel`, `KeyboardPanel`,
  `WidgetButton`, `Style`, `Color`) became `plugin.json` +
  `KanjiLookupWidget.qml` using `qs.Common` / `qs.Widgets`
  (`PluginComponent`, `PopoutComponent`, `Theme`). The panel UI is plain
  QtQuick / QtQuick.Controls inside the popout instead of the Omarchy
  `Button` / `PanelToolTip` components, so tooltips on kanji/related
  entries were dropped in this version.
- **Target shell:** Dux Modular Shell (the DMS rename), plugin docs v2.2,
  `requires_dms >= 2.0.0`. Plugins live in `~/.config/dms/plugins/`,
  not `~/.config/DankMaterialShell/plugins/`.
- **Composite plugin:** the port is `type: "composite"` with a `daemon`
  and a `widget` surface. The daemon (`KanjiLookupDaemon.qml`) owns the
  `wl-paste --watch` selection watchers and the `IpcHandler` target
  `kanjiLookup`; the widget reads the daemon's requests through
  `PluginService` global variables (`pendingQuery`, `captureRequest`).
  **Uncertain:** whether DMS routes `dms ipc call kanjiLookup …` to a
  daemon `IpcHandler` with that target, and whether a daemon
  `PluginComponent` root is accepted. If the daemon IPC does not work,
  `scripts/trigger.sh` falls back to the shell's widget IPC.
- **Opening the popout:** DMS has no documented API for a plugin to open
  its own popout, so `trigger.sh` opens it with
  `dms ipc call widget toggle kanjiLookup` after calling the daemon. The
  widget id is assumed to be the plugin id (`kanjiLookup`) — check with
  `dms ipc call widget list` if the toggle does nothing.
- **Query delivery:** `dms ipc call widget toggleQuery <id> "<text>"`
  is documented for the launcher, not for plugins; the port does not rely
  on it delivering the query to the popout (it is only a fallback in
  `trigger.sh`). The daemon global-var path is the intended delivery.
- **Shell-native UI:** the search field is the shared `DankSearchField`
  from hthienloc/dms-plugins (MIT, vendored in `shared/`), i.e. a
  `DTextField` with the shell's pill shape, search icon, clear button
  and themed cursor — a plain QtQuick.Controls `TextField` draws a red
  default cursor. Both scroll areas are `DFlickable` from
  `qs.DCommon.Widgets`, which embeds the shell's thin auto-hiding
  `DScrollbar`. The Capture and Run setup buttons are `DButton`s.
- **Shortcut footer:** the original detected your Hyprland keybind from
  `hyprctl -j binds`. This port drops that detection (keybinds now live
  in any compositor, and the detector was Hyprland-specific); the footer
  shows the `shortcutHint` string from plugin Settings instead, which
  you type in yourself.
- **Setup:** `setup.sh` no longer touches `~/.config/hypr/bindings.lua`
  or `omarchy pkg` / `omarchy plugin`. It prints install commands for
  Arch / Debian / Fedora / NixOS and keybind snippets for Hyprland /
  niri / sway, and symlinks the plugin into `~/.config/dms/plugins/`.
  It leaves an existing symlink there alone (e.g. one Home Manager
  manages) instead of replacing it with a direct link.
- **Launcher search provider:** the plugin also registers a `launcher`
  surface (`KanjiLookupLauncher.qml`, trigger `kanji`, following the
  bundled LauncherExample and DankGifSearch in dux-plugins). The shell can
  load a `launcher` component from a composite plugin's `components` map,
  so no separate plugin is needed. Results are list rows (the default
  viewMode — the manifest used to request `"viewMode": "tile"`, enforced,
  but tiles all look alike when words share a first kanji): each word is
  a row with a small kanji glyph icon and reading and glosses underneath,
  built by the shared `scripts/result-format.js` formatter. `getItems()`
  is synchronous while the lookup is not, so while a lookup runs it
  returns a "Searching…" row, and when results land it calls
  `pluginService.requestLauncherUpdate()` — that is what DLauncherV2
  listens to (the old code only emitted the `itemsChanged` signal, which
  nothing in DLauncherV2 is wired to, so results appeared once and then
  never again). Enter opens the panel on the word; the context menu (same shape as
  DankGifSearch: `{ icon, text, closeLauncher, action: function }`)
  offers Open in Kanji Lookup / Copy word / Copy reading / Copy definition;
  Shift+Enter pastes via `getPasteText` / `getPasteArgs`. A failed lookup
  shows a "Dictionary lookup failed" row instead of an empty list.
- **English search:** `lookup-json.py` also searches the English glosses
  (`find_english`, match kind `"english"`): whole-gloss matches first,
  then whole-word matches, case-insensitive, capped like every other
  search. Ranking is by how central the match is: earlier sense first,
  then frequency — JPDB rank first, then BCCWJ (ranks from different
  lists are not comparable: 日 is BCCWJ #106 because dates and
  compounds contain it, but as the word にち it is JPDB #2901, so 日本
  JPDB #803 wins for "japan") — then JLPT level. A one-character term
  inside an equally good match is usually that word's abbreviation
  (中 of 中国), so it inherits the full form's frequency and never
  outranks it, while still showing up in the results. A common word
  beats a rare one with an equally good match (`who` is 誰, JPDB #199,
  not 何者, JPDB #1675) — then a fuller matching sense (火 "fire,
  flame, blaze" over ファイア "fire"), then shorter gloss, then entry
  id. Only exact duplicates collapse: the same term, reading and
  glosses imported by two dictionaries is one result — different
  senses or readings of a word are different entries and both stay
  (Yomitan does not dedupe by default either). The candidate limit is
  5000, not 500 — a common English word matches hundreds of glosses
  ("fire" matches 816), and cutting the scan at 500 could drop the best
  entry before it is ranked. When the main hit came from English, the
  other English matches list first in related words, before the
  compounds of the main word. It only runs for queries with no Japanese
  characters and no Japanese match, so Japanese behaviour is unchanged,
  and it needs no dictionary rebuild — the glosses were already in the
  DB.
- **Yomitan dictionary set:** the dictionaries are now the standard
  Yomitan set (Jitendex, JMdict, JMnedict, KANJIDIC, JPDB/BCCWJ
  frequency, JLPT word levels, Kanjium pitch), downloaded as Yomitan
  zips and compiled by `scripts/build-db.py` into one sqlite DB — the
  old jmdict-simplified build is gone. `scripts/pick-dictionaries.sh`
  offers the picker (whiptail/dialog/numbered prompt, default all) and
  remembers the choice in `~/.local/share/kanji-lookup/dictionaries.json`;
  the panel's **Dictionaries** button re-opens it. The build prints a
  progress line per file, so the minutes-long compile no longer looks
  frozen. The schema version changed, so an old DB reports DB_OUTDATED
  and the panel asks for a rebuild.
- **Shared formatting:** `scripts/result-format.js` is the one source of
  truth for how word metadata is shown — JLPT / pitch / frequency meta
  lines, kanji meta lines, launcher comments and action payloads,
  and the audio URL — used by the widget, the launcher and the tests
  (`tests/test_result_format.py`), so the three surfaces cannot drift
  apart. The main word card and related rows render the same meta line
  as each other; the kanji strip renders its own through the same module.
- **Pronunciation audio:** the speaker buttons (a `volume_up` icon,
  anchored to the right edge of the main card and every related row)
  play audio downloaded first and checked before it plays:
  JapanesePod101 (Yomitan's default audio source, the same endpoint
  Jisho.org uses) through `scripts/play-audio.py` (`mpv`, else
  `ffplay`); its fixed "not available" placeholder clip (52,288 bytes,
  md5 `7e2c2f954ef6051373ba916f000168dc`) is detected by hash and never
  played, and a Wikimedia Commons recording is tried instead. When no
  source has audio the script exits 4 and the widget shows an "Audio
  not available" toast. No offline audio is bundled — the Yomitan
  format has no audio field. No Yomitan code is used anywhere in this
  plugin; all code is written from scratch, dictionary data only.
- **No exec bit required:** every script the shell launches is invoked
  through an explicit interpreter (`bash` for `.sh`, `python3` for
  `.py`), including the widget's **Run setup** button and all keybind
  snippets, so the plugin works from a read-only checkout such as a Nix
  store where the files are `-r--r--r--`. Note the git tree itself still
  lists the scripts as non-executable (the snapshot push used to publish
  this repo does not record file modes); the interpreter-explicit
  invocations are what make that irrelevant.
- **Unchanged engine:** `scripts/lookup-json.py`, `scripts/build-db.py`,
  `scripts/ocr.sh`, `scripts/bounded-run.py`,
  `scripts/selection-state.js`, `scripts/word-navigation.js`,
  `scripts/selection-watch-event.sh`, `resources/jlpt-levels.json` are
  carried over from the original (MIT). The engine tests in `tests/`
  are carried over too (the Omarchy-specific `test_setup.py`,
  `test_shortcut_hint.py` and `test_panel_ocr.py` were dropped). The OCR
  image fixtures (`tests/fixtures/`) are binary PNGs and are not in this
  repo's GitHub snapshot — the recognition tests in `test_ocr.py` skip
  when they are absent; copy them from the original repo if you want to
  run those tests locally.

## License

Plugin code is MIT; see LICENSE. Dictionary data is CC BY-SA 4.0: JMdict,
JMnedict and KANJIDIC are © EDRDG; see LICENSE-EDRDG
(https://www.edrdg.org/edrdg/licence.html). Jitendex, the JPDB/BCCWJ
frequency lists, the JLPT word lists and Kanjium pitch data are community
data under the same share-alike terms — check each source's repository
for its exact licence. JLPT kanji level estimates come from Jonathan
Waller's study pages; see resources/README.md.
