# Kanji Lookup for DMS

Select Japanese text, copy it, or capture it off the screen with OCR, and the
reading and meaning come up immediately. An offline dictionary for the DMS
bar. It is built from the standard Yomitan dictionary set: Jitendex, JMdict,
JMnedict, KANJIDIC, JPDB and BCCWJ frequency, JLPT word levels, and Kanjium
pitch accent.

It ports version 0.1.3 of the Omarchy plugin
[Expri-commits/kanji-lookup](https://github.com/Expri-commits/kanji-lookup).
The shell integration was rewritten for DMS. The dictionary engine builds from
the Yomitan dictionary set instead of the jmdict-simplified releases. It uses
schema version 2 and adds English gloss search and frequency, JLPT and pitch
metadata.

The goal is a quick answer. Look a word up and get back to what you were
reading.

The panel shows the kanji that make up the word as small cards, the focused
word with its reading and full definition, and related entries underneath.
Every word shows one metadata line. It lists the JLPT level, the
pitch-accent position, and the best frequency rank, for example
N3 · Pitch 1 · JPDB #2214. A speaker button plays its pronunciation.
Clicking a related entry focuses it and puts the previous word first in the
list. Tab moves through cards and entries, Enter or Space opens one, Escape
closes the panel. Kanji cards show meanings, on/kun readings, strokes, grade
and JLPT level. See resources/README.md for the source of the kanji levels.
Word levels come from the JLPT dictionary itself.

> In use on a live DMS install. The widget, launcher and audio run there.
> File an issue or a pull request if something breaks.

![Kanji Lookup panel showing a hello lookup](https://github.com/user-attachments/assets/6efe7b29-4ca1-438b-8a07-58cdcac23dff)

## Install

```sh
git clone https://github.com/nonetrix/kanji-lookup-dms ~/.config/dms/plugins/kanjiLookup
# or clone it anywhere, then run its setup.sh to symlink it in
bash ~/.config/dms/plugins/kanjiLookup/setup.sh
```

Then open DMS Settings. Go to Plugins, then Scan, and enable Kanji Lookup.
Then go to Bar and add the widget.

setup.sh also builds the dictionaries, checks for the OCR tools, and prints
keybind snippets. It never edits your compositor config.

## First run and the dictionaries

The repository does not ship the dictionary data. setup.sh downloads and
builds the dictionaries locally. The build downloads the Yomitan
dictionary set, about 130 MB for the full set. It caches the files in
`~/.local/share/kanji-lookup/src/`. It compiles them into one SQLite
database, about 411 MB, at `~/.local/share/kanji-lookup/jmdict.db`. The
first run takes a few minutes because of the download and build. The build
prints a progress line per file as it compiles, so it does not look frozen
while it works. Running the script again skips the downloads and finishes
in under a second when the database is already up to date. After the build,
lookups work offline. The first lookup after a rebuild can take a few
seconds while the database loads into memory, then they are fast.
Pronunciation audio is the exception. It downloads when you play it.

| Dictionary | What it adds |
| --- | --- |
| Jitendex (39 MB) | Improved JMdict: words, example sentences, notes |
| JMdict, English (15 MB) | JMdict words Jitendex does not have |
| JMnedict (11 MB) | Person, place and organisation names |
| KANJIDIC (0.7 MB) | Kanji readings, meanings, grade, strokes |
| JPDB frequency (6 MB) | Word frequency ranks from the jpdb.io media corpus |
| BCCWJ frequency (19 MB) | Word frequency ranks from the written Japanese corpus |
| JLPT word levels (0.1 MB) | JLPT N5 to N1 levels for words from community lists |
| Kanjium pitch accent (38 MB) | Pitch-accent positions for common words |

setup.sh asks which dictionaries to install. It uses whiptail or dialog
when one is installed, or a numbered prompt. It remembers the choice in
`~/.local/share/kanji-lookup/dictionaries.json`. Open the picker again any
time from the Dictionaries button in the panel footer, or run:

```sh
bash ~/.config/dms/plugins/kanjiLookup/scripts/pick-dictionaries.sh
```

Without `--pick-only` it rebuilds the database from the new selection and
reloads the plugin. With `--pick-only` it only saves the choice for the
next build.

Until the dictionaries are built, the panel opens with a Run setup button.
The button opens setup.sh in a terminal. You can also start it by hand:

```sh
bash ~/.config/dms/plugins/kanjiLookup/setup.sh
```

## Use

Click the 辞 button in the bar. The label is the kanji 辞, read ji, as in
辞書 for dictionary. You can bind a key as well. setup.sh prints the
snippets, because DMS keeps keybinds in your compositor config and no
plugin installs them silently.

```sh
# Hyprland, ~/.config/hypr/hyprland.conf
bind = SUPER SHIFT, J, exec, bash ~/.config/dms/plugins/kanjiLookup/scripts/trigger.sh

# niri, ~/.config/niri/config.kdl
Mod+Shift+J { spawn "sh" "-c" "bash ~/.config/dms/plugins/kanjiLookup/scripts/trigger.sh"; }

# sway, ~/.config/sway/config
bindsym $mod+Shift+j exec bash ~/.config/dms/plugins/kanjiLookup/scripts/trigger.sh
```

All snippets invoke the scripts through bash. The plugin may live in a Nix
store or another read-only checkout where the scripts have no `+x` bit.
Executing them directly would fail with `EACCES`. Run setup.sh the same
way, as `bash setup.sh`. The panel's Run setup button does that too.
setup.sh leaves an existing symlink at `~/.config/dms/plugins/kanjiLookup`
alone. It never replaces a Home Manager-managed link.

Press the key and the panel opens on the selected text. If nothing is
selected, it starts a region capture instead. Apps that never publish a
selection still work after Ctrl+C.

The Capture button, 撮, starts a region capture. Drag a box over Japanese
text and the result goes into the search field. A longer sentence lists the
dictionary words found in it. Recognition is imperfect on stylized
fonts or clipped characters.

English works too. Type an English word and the panel searches the
dictionary's English glosses.

The speaker button on the main word and on related rows plays the word's
pronunciation. It downloads the clip when you play it. The buttons only
appear when mpv or ffplay is installed. If no source has audio, the panel
says so with a toast, "Audio not available", and the button disables
itself.

The plugin is also a launcher search provider. Open the DMS launcher and
type `kanji hello`. The trigger is `kanji`. Change it in the plugin
settings. Each match is a row. It shows the term with a small kanji glyph
icon, and the reading and glosses underneath. Enter opens the panel on the
word. Right-click a row for Open in Kanji Lookup, Copy word, Copy reading
and Copy definition. Shift+Enter pastes the term into the focused window.
New files in an already loaded plugin directory need a shell restart, so
run `dms restart` after updating the plugin.

## Uninstall

Remove the plugin directory and the data directory:

```sh
rm -rf ~/.config/dms/plugins/kanjiLookup ~/.local/share/kanji-lookup
```

If you added the keybind, also remove the trigger.sh line from your
compositor config. If you installed the OCR data and do not need Japanese
elsewhere, remove `tesseract-data-jpn` and `tesseract-data-jpn_vert` on Arch
or the equivalent for your distro.

## Future work

Anki integration is a possible future addition.

## License

Plugin code is MIT. See LICENSE. Dictionary data is CC BY-SA 4.0. JMdict,
JMnedict and KANJIDIC are © EDRDG. See LICENSE-EDRDG and
https://www.edrdg.org/edrdg/licence.html. Jitendex, the JPDB/BCCWJ
frequency lists, the JLPT word lists and Kanjium pitch data are community
data under the same share-alike terms. Check each source's repository for
its exact licence. JLPT kanji level estimates come from Jonathan Waller's
study pages. See resources/README.md.
