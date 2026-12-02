# Kanji Lookup DMS agent guide

This composite DMS plugin requires DMS 2.0 or later. Its id is `kanjiLookup`,
and its widget id is the same. It has three components: a daemon, a bar widget
with a popout, and a launcher search provider. It looks up Japanese words in a
local SQLite DB built from dictionaries in Yomitan format. OCR capture and
pronunciation audio are the only paths that need external tools or network
access.

The plugin ports the Omarchy plugin `io.github.expri-commits.kanji-lookup`. Its
shell integration was written for DMS. Its dictionary scripts were rewritten
from scratch.

`README.md` covers installation and use. This file covers implementation.

## File map

| File | Role |
| --- | --- |
| `plugin.json` | Manifest. Declares the three components, capabilities, dependencies, permissions, and the minimum DMS version. |
| `KanjiLookupDaemon.qml` | IPC target `kanjiLookup`. Runs two `wl-paste --watch` watchers, tracks freshness timestamps, and writes the `pendingQuery` and `captureRequest` plugin globals. It does not open the popout. |
| `KanjiLookupWidget.qml` | Bar pill and lookup controller. Holds the lookup queue, OCR and audio state, the DB probe, and the `popoutContent` Component. It passes itself to the popout as `controller` and receives popout element refs. |
| `KanjiLookupPopout.qml` | Popout UI only. Instantiated by the widget through `popoutContent`; all state, processes and helper functions are reached through the `controller` property. Assigns element refs in `Component.onCompleted`. |
| `KanjiLookupLauncher.qml` | Launcher provider contract: `getItems()`, `executeItem()`, paste and context-menu actions, trigger setting. Results call `pluginService.requestLauncherUpdate()`. |
| `KanjiLookupLookupClient.qml` | Launcher's async lookup backend. Owns the one-at-a-time `Process`, query queue and result state; signals `finished()` when the provider should refresh. |
| `KanjiLookupSettings.qml` | Defines the `trigger` setting and the `shortcutHint` label. The label is display only. |
| `scripts/bounded-run.py` | Wrapper for every helper process the QML launches. It enforces a deadline and an output budget. It kills the process group on timeout, overflow, or cancel. |
| `scripts/build-db.py` | Downloads dictionaries in Yomitan format and writes `jmdict.db` with schema version 2. `SOURCES` defines the dictionary list. The picker reads `--list-sources`. The rebuild writes a temp DB and swaps it in. |
| `scripts/lookup-json.py` | Lookup engine. Handles exact, reading, English, partial, and embedded matches, ranking, dedupe, and metadata. Supports `--check-db` and the `KANJI_LOOKUP_DB` override. |
| `scripts/result-format.js` | Formatter for word metadata, kanji metadata, launcher rows and actions, and the audio URL. It has no I/O and runs under node in tests. |
| `scripts/selection-state.js`, `scripts/selection-watch-event.sh` | Freshness logic for selections. The watcher emits only `data` or `nil` markers. |
| `scripts/word-navigation.js` | Reorders related words by dictionary id so focus changes stay reversible. |
| `scripts/ocr.sh`, `scripts/play-audio.py`, `scripts/play-audio.sh` | Region OCR and audio that tries sources in order and detects the placeholder clip. |
| `scripts/trigger.sh`, `scripts/open-word.sh`, `scripts/open-popout.sh` | Shell IPC glue. These scripts open the popout. The daemon does not. |
| `scripts/pick-dictionaries.sh`, `setup.sh` | Dictionary picker and installer. Both are safe to re-run. Neither edits compositor config or replaces an existing symlink. |
| `resources/jlpt-levels.json`, `resources/README.md` | Kanji JLPT estimates extracted from David Gouveia's kanji-data and attributed to Jonathan Waller's JLPT Resources. The README records the pinned hashes. |
| `tests/*.py` | unittest suite. The JS helpers run under node. Hyphenated Python scripts load by path through `importlib`. |

## Runtime flow

Read this section before changing QML.

### Selection to panel

`trigger.sh` reads the primary selection and the clipboard. It uses
`wl-paste --type text` with a 0.5 second timeout for each read. It calls the
daemon with both values:

`dms ipc call kanjiLookup smartTrigger "$PRIMARY" "$CLIPBOARD"`

It then runs `open-popout.sh`, which checks `widget status` and calls
`widget toggle`. If the daemon is not loaded, `trigger.sh` falls back to
`widget toggleQuery` or
`widget toggle`. `KANJI_LOOKUP_WIDGET_ID` overrides the widget id.

### Freshness

The daemon runs `wl-paste --watch bash selection-watch-event.sh` for each
selection source. The watcher consumes the offer and prints one `data` or `nil`
marker. The first callback after startup establishes a baseline. `smartTrigger()`
chooses the most recently changed source when its timestamp is less than 5
seconds old, which is `selectionFreshMs`. It requests OCR when neither source is
fresh. A watcher that exits resets its baseline and restarts after 5 seconds.

### Daemon to widget

IPC handlers only set plugin globals. `pendingQuery` holds `{text, seq}`.
`captureRequest` holds `{seq}`. The widget reads them while its popout is open
or when `onInteractionActiveChanged` fires on open. It clears each value after
use. `lookup WORD`, called by `open-word.sh`, uses the same path.

### Lookup state

The widget debounces edits for 350 ms. It calls `queueLookup`, which stores a
`pendingRequest` and then an `activeRequest`. The helper command is
`bounded-run.py lookup python3 lookup-json.py`. Before applying results, the
widget checks `request.seq` and confirms that the search field text matches the
request. A fresh search clears
the results. Focusing a word keeps the earlier results underneath through
`word-navigation.js`. `lookupBusy` gates focus and navigation handlers.

The launcher runs one lookup at a time. A newer query replaces a stale result.
`maxItems` is 8. A failed lookup returns a "Dictionary lookup failed" row.

## Contracts that must not drift

- `scripts/result-format.js` defines the word metadata line, kanji metadata,
  launcher rows and actions, and the audio URL. One word line is
  `N3 · Pitch 1 · JPDB #2214`. The widget, the launcher, and the tests call it.
  Do not duplicate those formats in QML.
- The DB uses schema version 2 with the tables `words`, `kanji`, `term_meta`,
  and `meta`. There is no migration. `lookup-json.py` reports `DB_OUTDATED` on
  stderr for an old DB and `DB_MISSING` for a missing DB. Both exit 2, and the
  popout shows a Run setup button. `lookup-json.py` opens the DB in read-only
  mode through a URI and checks the schema before reading. `build-db.py` writes
  `jmdict.db.tmp` and calls `os.replace` only after a successful build.
- `lookup-json.py` limits a query to 4096 code points. The widget counts code
  points too. The lookup returns at most 25 related words and 32 kanji. The
  launcher shows at most 8 rows. The constants `RESULT_LIMIT`,
  `CANDIDATE_LIMIT`, `ENGLISH_CANDIDATE_LIMIT`, and `KANJI_LIMIT` live in
  `lookup-json.py`.
- `matchKind` can be `exact`, `reading`, `english`, `partial`, `embedded`, or
  `none`. `lookup-json.py` searches English glosses only when the query has no
  Japanese characters and no Japanese match. Keep that condition so Japanese
  lookups stay the same.
- Dictionary id is the identity for related words, launcher actions, and dedupe
  in `lookup-json.py`. Spellings cannot distinguish homonyms.
- Every helper process runs through `bounded-run.py`. It limits lookup to 10
  seconds and 1 MiB, OCR to 120 seconds and 16 KiB, and probe to 5 seconds and
  1 KiB. Stderr has an 8 KiB budget. Exit 124 means timeout, 125 means output
  overflow, 126 means the helper could not start, and 128 plus a signal number
  means cancellation.
- New importers follow the documented dictionary format. The license files and
  `resources/README.md` list the attributions. Keep them accurate when changing
  data sources. Plugin code is MIT and dictionary data is CC BY-SA 4.0.

## Traps

- DMS stops loading the whole plugin when one QML component fails to compile.
  In a `QtObject`, a bare child `Process {}` is a compile error. Declare it as a
  named property. QML generates a `resultsChanged` signal for `results`, so a
  function with that name also breaks compilation. Declare `Connections` as a
  named property too.
- Tests load `result-format.js` under node, so it must stay plain JavaScript
  without `.pragma library`. Tests strip `.pragma library` from
  `selection-state.js` before loading it.
- Invoke every script through an interpreter. The shell form is `bash foo.sh`.
  The Python form is `python3 foo.py`. This applies to the widget's Run setup
  and Dictionaries buttons and to all keybind snippets. Git stores the scripts
  without the executable bit. A
  Nix store checkout may be read-only. Direct invocation gives `EACCES`. The
  snapshot push does not record file modes.
- The popout has its own component scope and lives in `KanjiLookupPopout.qml`.
  The widget passes itself as `controller`; the popout cannot see widget ids by
  name, so widget-only helpers must be exposed as functions on the widget (see
  `restartDebounce`, `runSetup`, `pickDictionaries`). The popout assigns element
  refs to the controller in `Component.onCompleted`. Add a ref there when new
  code needs a popout element.
- Both scroll areas use `DFlickable` from `qs.DCommon.Widgets` with built-in
  scrollbars. Buttons use `DButton`. The field uses `DTextField` from
  `qs.DCommon.Widgets`, with its styling inlined in `KanjiLookupPopout.qml`.
  A plain `TextField` shows a red default cursor here.
- Speaker buttons sit at the card's right edge, outside the text flow. They
  appear only when `mpv` or `ffplay` is installed. `play-audio.py` checks the
  JapanesePod101 placeholder by size and MD5, then tries Wikimedia Commons. It
  exits 4 when no source has audio, so the popout shows a toast.
- `ocr.sh` needs tesseract Japanese data. `jpn` is required and `jpn_vert` only
  warns. The script scores candidates from Tesseract TSV data. It does not
  freeze the screen because a freeze layer under `slurp` broke input routing on
  Hyprland.

## Common edits

| Task | Change here | Verification |
| --- | --- | --- |
| Metadata lines, launcher rows, audio URL | `scripts/result-format.js` and `tests/test_result_format.py` | Run the formatter tests under node. |
| Ranking, dedupe, English search, match kinds | `scripts/lookup-json.py` and `tests/test_lookup_json.py` | Run the lookup tests. |
| Selection freshness and keybind behaviour | `scripts/selection-state.js`, `KanjiLookupDaemon.qml`, `scripts/trigger.sh`, and `tests/test_selection_state.py` | Run the state tests. |
| Focus order | `scripts/word-navigation.js` and `tests/test_word_navigation.py` | Run the navigation tests. |
| Add or change a dictionary | `SOURCES` in `scripts/build-db.py` and `META_KIND` for meta sources. `--list-sources` updates the picker and the README table. | Run `python3 scripts/build-db.py --list-sources` and `tests/test_build_db.py`. |
| Importers and parsers | `scripts/build-db.py` and `tests/test_build_db.py`, which builds small synthetic zips | Run the build tests. |
| OCR pipeline | `scripts/ocr.sh` and `tests/test_ocr.py` | Run the stubbed tool tests. |
| Audio fallback | `scripts/play-audio.py` and `tests/test_play_audio.py` | Run the tests that use no network. |
| Helper limits | `scripts/bounded-run.py` and `tests/test_process_limits.py` | Run the subprocess tests. |
| UI and interaction | `KanjiLookupWidget.qml`, `KanjiLookupPopout.qml` and `KanjiLookupLauncher.qml` | Run `dms restart`. There are no QML unit tests. |
| Installer and keybind text | `setup.sh` and `README.md` | Run `bash setup.sh` again. |

## Commands

```sh
# Run all tests from the repo root.
python3 -m unittest discover -s tests -v

# Dictionary data is not in the repo.
bash setup.sh
python3 scripts/build-db.py --list-sources
python3 scripts/build-db.py
bash scripts/pick-dictionaries.sh
bash scripts/pick-dictionaries.sh --pick-only

# Look up a word and check the DB without the shell.
KANJI_LOOKUP_DB=~/.local/share/kanji-lookup/jmdict.db \
  python3 scripts/lookup-json.py '今日は'
KANJI_LOOKUP_DB=~/.local/share/kanji-lookup/jmdict.db \
  python3 scripts/lookup-json.py --check-db

# Reload after a QML change or a new file in the plugin directory.
dms restart
```

`--check-db` exits 0 when the DB is current. The JS helper tests need `node`.
The OCR stubs need `/bin/bash`. The OCR image fixtures in `tests/fixtures/ocr/`
are binary PNGs and are absent from the GitHub snapshot. Recognition tests skip
when the fixtures are missing. Copy them from the original repo to run those
tests. On a Nix host without `node` or `/bin/bash`, those tests show errors or
failures even though the plugin runs. The plugin calls `bash` from PATH and does
not use the stub shebang.

## Data and install locations

- DMS loads the plugin from `~/.config/dms/plugins/kanjiLookup`. `setup.sh`
  leaves an existing symlink alone, for example one managed by Home Manager.
- The data directory is `~/.local/share/kanji-lookup/`. It holds `jmdict.db`,
  the cached downloads in `src/`, and the selection in `dictionaries.json`.
  `KANJI_LOOKUP_DB` overrides the DB path.
- Uninstall by removing the plugin directory and the data directory. Remove the
  compositor keybind by hand.
