# Kanji Lookup for Dux / DMS

Select Japanese text, copy it, or capture it off the screen with OCR, and the
reading and meaning come up immediately. An offline dictionary for the Dux
(DankMaterialShell) bar, built from the standard Yomitan dictionary set:
Jitendex, JMdict, JMnedict, KANJIDIC, JPDB and BCCWJ frequency, JLPT word
levels, and Kanjium pitch accent (see [First run](#first-run-and-the-dictionaries)).

A port of the Omarchy plugin
[Expri-commits/kanji-lookup](https://github.com/Expri-commits/kanji-lookup)
(v0.1.3) to Dux Modular Shell / DankMaterialShell. The dictionary engine is
unchanged; only the shell integration was rewritten.

The goal is a quick answer: look a word up and get back to what you were
reading. This is not a study tool and will not become one; it does not teach
Japanese, and features like Anki integration are out of scope.

The panel shows the kanji that make up the word as small cards, the focused
word with its reading and full definition, and related entries underneath.
Every word shows one metadata line — JLPT level, pitch-accent position and
best frequency rank, e.g. `N3 · Pitch 1 · JPDB #2214` — and a speaker button
plays its pronunciation (see below). Clicking a related entry focuses it
and puts the previous word first in the list. Tab moves through cards and
entries, Enter or Space opens one, Escape closes the panel. Kanji cards show
meanings, on/kun readings, strokes, grade and JLPT level (kanji levels are
estimated from community study lists, see resources/README.md; word levels
come from the JLPT dictionary itself).

> **Status:** in use on a live DMS install. The widget, launcher and audio
> have all been exercised there; please file issues / PRs with what you find.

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

The dictionaries must be downloaded and built locally through the setup
wizard — the repository does not ship the dictionary data. The build
downloads the Yomitan dictionary set (about 130 MB for the full set),
caches the files in `~/.local/share/kanji-lookup/src/`, and compiles them
into one sqlite database (about 411 MB) at
`~/.local/share/kanji-lookup/jmdict.db`. That download and build is why the
first run takes a few minutes — the build prints a progress line per file
as it compiles, so it no longer looks frozen while it works. Running the
script again skips the downloads and finishes in under a second when the
database is already up to date. After the build, lookups work fully
offline; the first lookup after a rebuild can take a few seconds while the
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
`cat`. A one-character term inside an equally good match is usually that
word's abbreviation (中 of 中国) — when the dictionary marks it as one
(the entry carries the "abbr" tag) — so it inherits the full form's
frequency and never outranks it, while still showing up in the results.
Only exact duplicates collapse: the same term, reading and glosses
imported by two dictionaries is one result — different senses or
readings of a word are different entries and both stay (Yomitan does not
dedupe by default either).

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

Run the tests (image tests skip when Tesseract / ImageMagick are missing):

```sh
python3 -m unittest discover -s tests -v
```

## How it works

A composite plugin (`type: "composite"`, DMS ≥ 2.0) with three surfaces:

- **Daemon** (`KanjiLookupDaemon.qml`): owns the `wl-paste --watch`
  selection watchers and the `IpcHandler` target `kanjiLookup`. The
  daemon cannot open the widget popout itself — DMS has no API for a
  plugin to open its own popout — so its IPC functions only set shared
  state (`PluginService` global variables `pendingQuery`,
  `captureRequest`) and `trigger.sh` / `open-word.sh` open the popout
  with the shell's widget IPC afterwards. The widget id is assumed to
  be the plugin id (`kanjiLookup`).
- **Widget** (`KanjiLookupWidget.qml`): the bar pill and popout panel.
  It reads the daemon's requests, runs lookups through
  `scripts/bounded-run.py`, and renders the results. The search field
  is the vendored `DankSearchField` from hthienloc/dms-plugins (MIT,
  in `shared/`); both scroll areas are `DFlickable` from
  `qs.DCommon.Widgets`; the buttons are `DButton`s.
- **Launcher** (`KanjiLookupLauncher.qml`): the `kanji` search provider.
  `getItems()` is synchronous while a lookup is not, so it returns a
  "Searching…" row while one runs and asks the launcher to refresh via
  `pluginService.requestLauncherUpdate()` when results land.

One shared formatter, `scripts/result-format.js`, is the single source
of truth for how word metadata is shown — JLPT / pitch / frequency meta
lines, kanji meta lines, launcher comments and action payloads, and the
audio URL — used by the widget, the launcher and the tests, so the
surfaces cannot drift apart.

The dictionary is one sqlite database built by `scripts/build-db.py`
from the Yomitan zips (schema version 2: `words`, `kanji`,
`term_meta`, `meta`; see the module docstring for the full schema). The
old jmdict-simplified build is gone; an old database reports
`DB_OUTDATED` and the panel asks for a rebuild. The engine scripts
(`lookup-json.py`, `build-db.py`, `ocr.sh`, `bounded-run.py`,
`selection-state.js`, `word-navigation.js`,
`selection-watch-event.sh`, `resources/jlpt-levels.json`) are carried
over from the original (MIT). The engine tests in `tests/` are carried
over too (the Omarchy-specific `test_setup.py`,
`test_shortcut_hint.py` and `test_panel_ocr.py` were dropped). The OCR
image fixtures (`tests/fixtures/`) are binary PNGs and are not in this
repo's GitHub snapshot — the recognition tests in `test_ocr.py` skip
when they are absent; copy them from the original repo if you want to
run those tests locally.

Every script the shell launches is invoked through an explicit
interpreter (`bash` for `.sh`, `python3` for `.py`), including the
widget's **Run setup** button and all keybind snippets, so the plugin
works from a read-only checkout such as a Nix store where the files are
`-r--r--r--`. Note the git tree itself still lists the scripts as
non-executable (the snapshot push used to publish this repo does not
record file modes); the interpreter-explicit invocations are what make
that irrelevant.

No Yomitan code is used anywhere in this plugin; all code is written
from scratch, dictionary data only.

## License

Plugin code is MIT; see LICENSE. Dictionary data is CC BY-SA 4.0: JMdict,
JMnedict and KANJIDIC are © EDRDG; see LICENSE-EDRDG
(https://www.edrdg.org/edrdg/licence.html). Jitendex, the JPDB/BCCWJ
frequency lists, the JLPT word lists and Kanjium pitch data are community
data under the same share-alike terms — check each source's repository
for its exact licence. JLPT kanji level estimates come from Jonathan
Waller's study pages; see resources/README.md.
