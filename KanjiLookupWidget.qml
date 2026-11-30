import QtQuick
import Quickshell
import Quickshell.Io
import qs.Common
import qs.Widgets
import qs.DCommon.Widgets
import qs.Modules.Plugins
import qs.Services
import "./shared"
import "scripts/word-navigation.js" as WordNavigation
import "scripts/result-format.js" as ResultFormat

// Kanji Lookup bar widget for Dux / DankMaterialShell (DMS >= 2.0).
//
// Port of the Omarchy plugin io.github.expri-commits.kanji-lookup
// (BarWidget.qml + Panel.qml). The Omarchy shell pieces are gone:
//   - qs.Commons / qs.Ui (BarWidget, Panel, KeyboardPanel, WidgetButton,
//     Style, Color) -> qs.Common / qs.Widgets (PluginComponent,
//     PopoutComponent, Theme) plus qs.DCommon.Widgets for the shared
//     controls (DTextField via shared/DankSearchField, DFlickable,
//     DButton), so the popout matches the other DMS plugins instead of
//     using plain QtQuick.Controls pieces.
//   - omarchy-shell IPC -> a composite-plugin daemon
//     (KanjiLookupDaemon.qml, IpcHandler target "kanjiLookup") plus the
//     shell's own widget IPC (`dms ipc call widget toggle kanjiLookup`)
//   - Hyprland-only keybind in setup.sh -> scripts/trigger.sh, which works
//     from any compositor keybind
//
// The dictionary engine is unchanged: scripts/lookup-json.py over the
// sqlite DB built by scripts/build-db.py, scripts/ocr.sh for capture,
// scripts/bounded-run.py for resource limits.
PluginComponent {
    id: root
    property var popoutService: null
    layerNamespacePlugin: "kanji-lookup"

    // Shared state written by the daemon (see KanjiLookupDaemon.qml).
    // pendingQuery: { text, seq } -- search for this when the popout opens.
    // captureRequest: { seq } -- start an OCR capture when the popout opens.
    PluginGlobalVar {
        id: pendingQueryVar
        varName: "pendingQuery"
        defaultValue: null
        onValueChanged: root.consumePendingQuery()
    }
    PluginGlobalVar {
        id: captureRequestVar
        varName: "captureRequest"
        defaultValue: null
        onValueChanged: root.consumeCaptureRequest()
    }

    function consumePendingQuery() {
        var pending = pendingQueryVar.value
        if (!pending || !pending.text) return
        if (root.interactionActive) {
            root.searchFor(String(pending.text))
            pendingQueryVar.set(null)
        }
        // If the popout is not open yet, leave the value in place;
        // onInteractionActiveChanged below consumes it on open.
    }

    function consumeCaptureRequest() {
        var req = captureRequestVar.value
        if (!req) return
        if (root.interactionActive) {
            root.capture()
            captureRequestVar.set(null)
        }
    }

    onInteractionActiveChanged: {
        if (root.interactionActive) {
            root.consumePendingQuery()
            root.consumeCaptureRequest()
            dbProbe.running = true
            audioProbe.running = true
        }
    }

    // Bar pill: the 辞 glyph, as in the original.
    pillIcon: "translate"
    pillText: "辞"
    horizontalBarPill: Component {
        Text {
            text: "辞"
            color: Theme.surfaceText
            font.pixelSize: root.textSize + 4
            anchors.centerIn: parent
        }
    }
    verticalBarPill: Component {
        Text {
            text: "辞"
            color: Theme.surfaceText
            font.pixelSize: root.textSize + 4
            anchors.centerIn: parent
        }
    }

    popoutWidth: 580
    popoutHeight: 640

    // ---- lookup state (mirrors Panel.qml) ----
    function scriptPath(name) {
        return String(Qt.resolvedUrl("scripts/" + name)).replace(/^file:\/\//, "")
    }
    function setupPath() {
        return String(Qt.resolvedUrl("setup.sh")).replace(/^file:\/\//, "")
    }

    property int lookupSeq: 0
    property string lastQuery: ""
    property string statusText: ""
    property bool dbMissing: false
    property string resultQuery: ""
    property string matchKind: "none"
    property var mainWord: null
    property var relatedWords: []
    property var kanjiEntries: []
    readonly property int maxKanjiEntries: 32
    readonly property int maxQueryLength: 4096
    property var pendingRequest: null
    property var activeRequest: null
    property bool capturing: false
    property bool audioAvailable: false
    property string audioPlayingTerm: ""
    property string audioFailedTerm: ""
    property int audioSeq: 0
    readonly property bool lookupBusy: debounce.running || lookupProc.running || pendingRequest !== null
    readonly property string shortcutLabel: String(pluginData.shortcutHint || "")

    // Popout elements live inside popoutContent (their own component scope),
    // so the lookup logic above cannot see their ids directly. The popout
    // hands them over in Component.onCompleted (see below).
    property var searchFieldRef: null
    property var resultScrollRef: null
    property var kanjiStripRef: null
    property var resultColumnRef: null
    property var kanjiRowRef: null

    Timer {
        id: debounce
        interval: 350
        onTriggered: root.lookup(searchFieldRef.text)
    }

    function clearResults() {
        root.mainWord = null
        root.relatedWords = []
        root.kanjiEntries = []
        root.matchKind = "none"
        root.resultQuery = ""
    }

    function cancelLookup() {
        root.lookupSeq++
        root.pendingRequest = null
        if (lookupProc.running) {
            lookupProc.cancelled = true
            lookupProc.running = false
        }
    }

    function startPendingRequest() {
        if (lookupProc.cancelled || lookupProc.running || !root.pendingRequest) return
        var request = root.pendingRequest
        root.pendingRequest = null
        root.activeRequest = request
        lookupProc.command = ["python3", root.scriptPath("bounded-run.py"), "lookup",
            "python3", root.scriptPath("lookup-json.py")]
            .concat(request.entryId !== "" ? ["--entry-id", request.entryId] : [])
            .concat(["--", request.query])
        lookupProc.running = true
    }

    function queueLookup(query, entryId, previous) {
        root.lookupSeq++
        root.pendingRequest = {
            seq: root.lookupSeq,
            query: query,
            entryId: entryId || "",
            previous: previous || null,
            fieldText: searchFieldRef.text
        }
        root.statusText = "Looking up " + query + "…"
        if (lookupProc.running) {
            lookupProc.cancelled = true
            lookupProc.running = false
        } else root.startPendingRequest()
    }

    function queryTooLong(query) {
        var count = 0
        for (var character of query) {
            if (++count > root.maxQueryLength) return true
        }
        return false
    }

    function lookup(rawQuery) {
        var query = String(rawQuery || "").trim()
        debounce.stop()
        if (root.queryTooLong(query)) {
            root.cancelLookup()
            root.clearResults()
            root.statusText = "Text is too long. Select up to " + root.maxQueryLength + " characters."
            return
        }
        root.lastQuery = query
        if (query === "") {
            root.cancelLookup()
            root.clearResults()
            root.statusText = ""
            return
        }
        root.queueLookup(query, "", null)
    }

    function focusWord(word) {
        if (root.lookupBusy || !word || !word.id) return
        debounce.stop()
        var term = String(word.term || "").trim()
        root.lastQuery = term
        searchFieldRef.text = term
        root.queueLookup(term, String(word.id), root.mainWord)
    }

    function focusKanji(character) {
        if (root.lookupBusy || !character) return
        debounce.stop()
        var query = String(character)
        root.lastQuery = query
        searchFieldRef.text = query
        root.queueLookup(query, "", root.mainWord)
    }

    function searchFor(q) {
        var query = String(q || "").trim()
        if (root.queryTooLong(query)) { root.lookup(query); return }
        root.lastQuery = query
        searchFieldRef.text = query
        root.lookup(query)
    }

    function showDictionarySetup(outdated) {
        root.dbMissing = true
        root.statusText = outdated
            ? "Dictionaries need updating. Run setup to rebuild them with correct spelling/reading pairs."
            : "Dictionaries not built yet. Run setup to build them (a few minutes)."
    }

    function finishLookup(exitCode, request) {
        if (request.seq !== root.lookupSeq || searchFieldRef.text !== request.fieldText) return
        var out = String(outCollector.text || "")
        var err = String(errCollector.text || "").trim()
        var outdated = out.trim() === "DB_OUTDATED" || err.indexOf("DB_OUTDATED") !== -1
        if (outdated || out.trim() === "DB_MISSING" || err.indexOf("DB_MISSING") !== -1) {
            if (!request.entryId && !request.previous) root.clearResults()
            root.showDictionarySetup(outdated)
            return
        }
        if (exitCode !== 0) {
            if (!request.entryId && !request.previous) root.clearResults()
            root.statusText = err.split("\n")[0].trim() || ("lookup failed (" + exitCode + ")")
            return
        }
        try {
            root.applyResult(JSON.parse(out), request)
        } catch (error) {
            if (!request.entryId && !request.previous) root.clearResults()
            root.statusText = "Invalid dictionary response"
        }
    }

    function applyResult(data, request) {
        if (!data || !Array.isArray(data.related) || !Array.isArray(data.kanji))
            throw new Error("Malformed lookup")
        root.dbMissing = false
        root.resultQuery = String(data.query || request.query)
        root.matchKind = String(data.matchKind || "none")
        root.mainWord = data.main || null
        root.audioFailedTerm = ""
        root.kanjiEntries = data.kanji.slice(0, root.maxKanjiEntries)
        root.relatedWords = WordNavigation.relatedAfterFocus(request.previous, root.mainWord, data.related, 25)
        resultScrollRef.contentY = 0
        kanjiStripRef.contentX = 0
        if (request.entryId || request.previous) searchFieldRef ? searchFieldRef.forceActiveFocus() : undefined
        if (root.mainWord) root.statusText = ""
        else if (root.relatedWords.length > 0)
            root.statusText = root.matchKind === "embedded"
                ? "Words found in the captured text"
                : "No exact entry for “" + root.resultQuery + "”. Related words:"
        else if (root.kanjiEntries.length > 0) root.statusText = "Kanji found in “" + root.resultQuery + "”"
        else root.statusText = "No matches. Try a shorter word or another reading."
    }

    function capture() {
        if (root.capturing || ocrProc.running) return
        root.capturing = true
        root.statusText = "Capturing screen…"
        ocrProc.command = ["python3", root.scriptPath("bounded-run.py"), "ocr",
            "bash", root.scriptPath("ocr.sh")]
        ocrProc.running = true
    }

    // Pronunciation audio via scripts/play-audio.sh: the clip is
    // downloaded and checked before it plays — JapanesePod101
    // (Yomitan's default audio source) serves a fixed "not
    // available" recording for words with no audio, which is skipped
    // in favour of a Wikimedia Commons recording when one exists.
    // When no source has audio (exit 4) the panel says so with a
    // toast and disables that word's button; other failures stay a
    // quiet status line.
    function playAudio(word) {
        if (!word || !root.audioAvailable) return
        var term = String(word.term || "").trim()
        if (term === "" || root.audioFailedTerm === term) return
        root.audioPlayingTerm = term
        root.audioSeq++
        var seq = root.audioSeq
        audioProc.running = false
        Qt.callLater(function () {
            if (seq !== root.audioSeq) return
            audioProc.command = ["bash", root.scriptPath("play-audio.sh"),
                ResultFormat.audioUrl(term, word.reading || ""), term]
            audioProc.running = true
        })
    }

    function revealResult(item) {
        if (!item) return
        var y = item.mapToItem(resultColumnRef, 0, 0).y
        if (y < resultScrollRef.contentY) resultScrollRef.contentY = y
        else if (y + item.height > resultScrollRef.contentY + resultScrollRef.height)
            resultScrollRef.contentY = Math.min(resultScrollRef.contentHeight - resultScrollRef.height,
                y + item.height - resultScrollRef.height)
    }

    function revealKanji(item) {
        if (!item) return
        var x = item.mapToItem(kanjiRowRef, 0, 0).x
        if (x < kanjiStripRef.contentX) kanjiStripRef.contentX = x
        else if (x + item.width > kanjiStripRef.contentX + kanjiStripRef.width)
            kanjiStripRef.contentX = Math.min(kanjiStripRef.contentWidth - kanjiStripRef.width,
                x + item.width - kanjiStripRef.width)
    }

    Process {
        id: lookupProc
        property bool cancelled: false
        stdout: StdioCollector { id: outCollector; waitForEnd: true }
        stderr: StdioCollector { id: errCollector; waitForEnd: true }
        onExited: function(exitCode) {
            var request = root.activeRequest
            root.activeRequest = null
            if (cancelled) {
                cancelled = false
                Qt.callLater(root.startPendingRequest)
                return
            }
            if (request) root.finishLookup(exitCode, request)
            Qt.callLater(root.startPendingRequest)
        }
    }

    Process {
        id: ocrProc
        stdout: StdioCollector { id: ocrOut; waitForEnd: true }
        stderr: StdioCollector { id: ocrErr; waitForEnd: true }
        onExited: function(exitCode) {
            root.capturing = false
            if (exitCode !== 0) {
                root.statusText = String(ocrErr.text || "").split("\n")[0].trim()
                    || ("capture failed (" + exitCode + ")")
                return
            }
            var text = String(ocrOut.text || "").replace(/\r?\n/g, " ").trim()
            if (text === "") { root.statusText = ""; return }
            root.searchFor(text)
        }
    }

    // Re-probe the dictionary whenever the popout opens, so a completed
    // setup clears the prompt on the next visit (see onInteractionActiveChanged).
    // The audio probe runs at the same time: the speaker buttons only
    // show when a player (mpv, else ffplay) is installed.
    Component.onCompleted: { dbProbe.running = true; audioProbe.running = true }

    Process {
        id: audioProc
        stdout: StdioCollector { id: audioOut; waitForEnd: true }
        stderr: StdioCollector { id: audioErr; waitForEnd: true }
        onExited: function (exitCode) {
            var term = root.audioPlayingTerm
            root.audioPlayingTerm = ""
            // ffplay exits 0 even when it cannot open its input, so a
            // non-empty stderr is also a failure signal (both players
            // are silent on success: mpv --really-quiet, ffplay
            // -loglevel error).
            var err = String(audioErr.text || "").trim()
            if (term !== "" && (exitCode !== 0 || err !== "")) {
                root.audioFailedTerm = term
                root.statusText = "No audio for “" + term + "”"
                // Exit 4 means every source came up empty (the
                // placeholder is never played): say so out loud.
                if (exitCode === 4 && typeof ToastService !== "undefined")
                    ToastService.showInfo("Kanji Lookup", "Audio not available for “" + term + "”")
            }
        }
    }

    Process {
        id: audioProbe
        command: ["bash", "-c", "command -v mpv >/dev/null || command -v ffplay >/dev/null"]
        onExited: function (exitCode) {
            root.audioAvailable = exitCode === 0
        }
    }

    Process {
        id: dbProbe
        command: ["python3", root.scriptPath("bounded-run.py"), "probe",
            "python3", root.scriptPath("lookup-json.py"), "--check-db"]
        stderr: StdioCollector { id: dbProbeError; waitForEnd: true }
        onExited: function(exitCode) {
            if (exitCode === 0) {
                if (root.dbMissing && !root.mainWord) {
                    root.dbMissing = false
                    root.statusText = ""
                }
                return
            }
            var err = String(dbProbeError.text || "").trim()
            if (err.indexOf("DB_MISSING") !== -1 || err.indexOf("DB_OUTDATED") !== -1)
                root.showDictionarySetup(err.indexOf("DB_OUTDATED") !== -1)
            else root.statusText = err.split("\n")[0] || "Dictionary check failed"
        }
    }

    Process {
        id: setupLauncher
        // Invoke bash explicitly: the script may live in a Nix store or
        // other read-only checkout where it has no +x bit, and a direct
        // execve would fail with EACCES there.
        command: ["xdg-terminal-exec", "-e", "bash", root.setupPath()]
    }

    Process {
        id: pickLauncher
        // Same terminal launch as setup: the picker needs a tty for its
        // whiptail/dialog/numbered prompt. Without --pick-only it rebuilds
        // the database from the new selection and reloads the plugin.
        command: ["xdg-terminal-exec", "-e", "bash", root.scriptPath("pick-dictionaries.sh")]
    }

    // ---- popout ----
    popoutContent: Component {
        PopoutComponent {
            id: popoutColumn
            headerText: "Kanji Lookup"
            detailsText: root.lookupBusy ? "Searching…" : "Offline dictionary"
            showCloseButton: true

            // Hand the popout's elements to the root lookup logic (see the
            // refs declared on root). The popout is instantiated when it
            // opens; Component.onCompleted focuses the field then.
            Component.onCompleted: {
                root.searchFieldRef = searchField
                root.resultScrollRef = resultScroll
                root.kanjiStripRef = kanjiStrip
                root.resultColumnRef = resultColumn
                root.kanjiRowRef = kanjiRow
                searchField.forceActiveFocus()
            }

            Column {
                width: parent.width
                spacing: Theme.spacingM

                Row {
                    id: searchRow
                    width: parent.width
                    spacing: Theme.spacingS
                    // The field drives the row height (DTextField's
                    // fieldHeight); the Capture button matches it.
                    height: searchField.implicitHeight

                    // The shared DankSearchField from dms-plugins: a DTextField
                    // with the shell's pill shape, search icon, clear button
                    // and themed cursor — a plain QtQuick.Controls TextField
                    // draws a red default cursor and looks out of place.
                    DankSearchField {
                        id: searchField
                        width: parent.width - captureButton.width - parent.spacing
                        height: parent.height
                        placeholderText: "Search a word or kanji…"
                        maximumLength: root.maxQueryLength * 2
                        onTextEdited: {
                            if (text.trim() === "") root.lookup("")
                            else if (text !== root.lastQuery) {
                                root.cancelLookup()
                                root.statusText = "Searching…"
                                debounce.restart()
                            }
                        }
                        onAccepted: root.lookup(text)
                        Keys.onPressed: function(event) {
                            if (event.key === Qt.Key_Escape) { root.closePopout(); event.accepted = true }
                            else if (event.key === Qt.Key_Down && relatedRepeater.count > 0) {
                                var first = relatedRepeater.itemAt(0)
                                if (first) { first.forceActiveFocus(); root.revealResult(first) }
                                event.accepted = true
                            } else if (event.key === Qt.Key_PageDown || event.key === Qt.Key_PageUp) {
                                resultScroll.contentY = Math.max(0, Math.min(
                                    resultScroll.contentHeight - resultScroll.height,
                                    resultScroll.contentY + (event.key === Qt.Key_PageDown ? 1 : -1) * resultScroll.height))
                                event.accepted = true
                            }
                        }
                    }

                    DButton {
                        id: captureButton
                        width: 96
                        height: parent.height
                        text: root.capturing ? "Capturing…" : "Capture 撮"
                        backgroundColor: Theme.surfaceContainerHigh
                        textColor: Theme.surfaceText
                        enabled: !root.capturing
                        onClicked: root.capture()
                    }
                }

                // DFlickable (qs.DCommon.Widgets) instead of a plain
                // Flickable + Qt ScrollBar: it embeds the shell's thin
                // auto-hiding DScrollbar, wheel momentum and edge fades.
                DFlickable {
                    id: resultScroll
                    width: parent.width
                    height: 420
                    clip: true
                    contentWidth: width
                    contentHeight: resultColumn.implicitHeight

                    Column {
                        id: resultColumn
                        width: resultScroll.width
                        spacing: Theme.spacingM

                        Text {
                            width: parent.width
                            visible: root.statusText !== ""
                            text: root.statusText
                            wrapMode: Text.Wrap
                            color: Theme.surfaceVariantText
                            font.pixelSize: Theme.fontSizeSmall
                        }

                        DButton {
                            visible: root.dbMissing
                            width: parent.width
                            buttonHeight: 40
                            text: "Run setup"
                            backgroundColor: Theme.primary
                            textColor: Theme.onPrimary
                            onClicked: setupLauncher.running = true
                        }

                        Column {
                            visible: searchField.text.trim() === "" && root.statusText === ""
                            width: parent.width
                            spacing: Theme.spacingXS
                            Text {
                                text: "Japanese words & kanji"
                                color: Theme.surfaceText
                                font.pixelSize: Theme.fontSizeMedium
                                font.bold: true
                            }
                            Text {
                                width: parent.width
                                text: "Type a word or capture text from your screen."
                                wrapMode: Text.Wrap
                                color: Theme.surfaceVariantText
                                font.pixelSize: Theme.fontSizeSmall
                            }
                        }

                        Column {
                            width: parent.width
                            visible: root.kanjiEntries.length > 0
                            spacing: Theme.spacingS
                            opacity: root.lookupBusy ? 0.58 : 1

                            Text {
                                text: "KANJI" + (root.kanjiEntries.length > 1 ? "  ·  " + root.kanjiEntries.length : "")
                                color: Theme.surfaceVariantText
                                font.pixelSize: Theme.fontSizeSmall
                                font.bold: true
                            }
                            DFlickable {
                                id: kanjiStrip
                                horizontal: true
                                width: parent.width
                                // 120, not 106: the text column can hold a
                                // two-line meaning plus ON and KUN (~88px
                                // below the card top), and the meta line is
                                // anchored to the card bottom — at 106 the
                                // KUN line and the meta line printed on top
                                // of each other whenever the meanings wrapped.
                                height: 120
                                clip: true
                                contentWidth: kanjiRow.implicitWidth
                                contentHeight: height
                                Row {
                                    id: kanjiRow
                                    spacing: Theme.spacingS
                                    Repeater {
                                        id: kanjiRepeater
                                        model: root.kanjiEntries
                                        delegate: Rectangle {
                                            required property var modelData
                                            required property int index
                                            width: root.kanjiEntries.length === 1 ? kanjiStrip.width
                                                : root.kanjiEntries.length === 2
                                                    ? (index === 0 ? Math.floor((kanjiStrip.width - kanjiRow.spacing) / 2)
                                                        : kanjiStrip.width - kanjiRow.spacing - Math.floor((kanjiStrip.width - kanjiRow.spacing) / 2))
                                                    : 246
                                            // Same 120 as the strip: see the
                                            // note on kanjiStrip's height.
                                            height: 120
                                            radius: Theme.cornerRadius
                                            color: kanjiHover.hovered || activeFocus
                                                ? Qt.rgba(Theme.surfaceText.r, Theme.surfaceText.g, Theme.surfaceText.b, 0.10)
                                                : Qt.rgba(Theme.surfaceText.r, Theme.surfaceText.g, Theme.surfaceText.b, 0.055)
                                            border.width: activeFocus ? 1 : 0
                                            border.color: Theme.primary
                                            activeFocusOnTab: true
                                            onActiveFocusChanged: if (activeFocus) {
                                                root.revealKanji(this)
                                            }

                                            Text {
                                                anchors { left: parent.left; top: parent.top; leftMargin: 12; topMargin: 10 }
                                                text: modelData.char || ""
                                                color: Theme.surfaceText
                                                font.pixelSize: 34
                                            }
                                            Column {
                                                anchors { left: parent.left; leftMargin: 58; right: parent.right; rightMargin: 12; top: parent.top; topMargin: 12 }
                                                spacing: 2
                                                Text {
                                                    width: parent.width
                                                    text: modelData.unavailable ? "Details unavailable" :
                                                        String(modelData.meanings || "").replace(/;/g, ", ")
                                                    wrapMode: Text.Wrap
                                                    maximumLineCount: 2
                                                    elide: Text.ElideRight
                                                    color: Theme.surfaceText
                                                    font.pixelSize: Theme.fontSizeSmall
                                                    font.bold: true
                                                }
                                                Text {
                                                    width: parent.width
                                                    visible: text !== ""
                                                    text: modelData.on ? "ON " + String(modelData.on).replace(/;/g, "、") : ""
                                                    elide: Text.ElideRight
                                                    color: Theme.surfaceVariantText
                                                    font.pixelSize: Theme.fontSizeSmall
                                                }
                                                Text {
                                                    width: parent.width
                                                    visible: text !== ""
                                                    text: modelData.kun ? "KUN " + String(modelData.kun).replace(/;/g, "、") : ""
                                                    elide: Text.ElideRight
                                                    color: Theme.surfaceVariantText
                                                    font.pixelSize: Theme.fontSizeSmall
                                                }
                                            }
                                            Text {
                                                anchors { left: parent.left; leftMargin: 12; right: parent.right; rightMargin: 12; bottom: parent.bottom; bottomMargin: 12 }
                                                text: ResultFormat.kanjiMetaLine(modelData)
                                                elide: Text.ElideRight
                                                color: Theme.surfaceVariantText
                                                font.pixelSize: Theme.fontSizeSmall
                                            }
                                            HoverHandler { id: kanjiHover; cursorShape: Qt.PointingHandCursor }
                                            TapHandler { enabled: !root.lookupBusy; onTapped: root.focusKanji(modelData.char) }
                                            Keys.onReturnPressed: root.focusKanji(modelData.char)
                                            Keys.onEnterPressed: root.focusKanji(modelData.char)
                                            Keys.onSpacePressed: root.focusKanji(modelData.char)
                                            Keys.onEscapePressed: root.closePopout()
                                        }
                                    }
                                }
                            }
                        }

                        Rectangle {
                            visible: root.mainWord !== null
                            width: parent.width
                            height: focusedContent.implicitHeight + 24
                            radius: Theme.cornerRadius
                            color: focusedHover.hovered || activeFocus
                                ? Qt.rgba(Theme.surfaceText.r, Theme.surfaceText.g, Theme.surfaceText.b, 0.11)
                                : Qt.rgba(Theme.surfaceText.r, Theme.surfaceText.g, Theme.surfaceText.b, 0.065)
                            border.width: activeFocus ? 1 : 0
                            border.color: Theme.primary
                            opacity: root.lookupBusy ? 0.65 : 1
                            activeFocusOnTab: true

                            Column {
                                id: focusedContent
                                // The right margin leaves room for the
                                // speaker button anchored to the card's
                                // right edge, so the text never runs under
                                // it (12 when no player is installed).
                                anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 12; topMargin: 12; bottomMargin: 12; rightMargin: root.audioAvailable ? 64 : 12 }
                                spacing: Theme.spacingS
                                Column {
                                    width: parent.width
                                    spacing: 1
                                    Text {
                                        text: root.mainWord ? root.mainWord.term : ""
                                        width: parent.width
                                        wrapMode: Text.Wrap
                                        color: Theme.surfaceText
                                        font.pixelSize: 30
                                        font.bold: true
                                    }
                                    Text {
                                        visible: text !== ""
                                        text: root.mainWord && root.mainWord.reading !== root.mainWord.term ? root.mainWord.reading : ""
                                        width: parent.width
                                        wrapMode: Text.Wrap
                                        color: Theme.surfaceVariantText
                                        font.pixelSize: Theme.fontSizeMedium
                                    }
                                }
                                Text {
                                    text: root.mainWord ? root.mainWord.glosses.split(" | ").map(function(sense, index, senses) {
                                        return senses.length > 1 ? (index + 1) + ". " + sense : sense
                                    }).join("\n") : ""
                                    width: parent.width
                                    wrapMode: Text.Wrap
                                    color: Theme.surfaceText
                                    font.pixelSize: Theme.fontSizeMedium
                                    lineHeight: 1.15
                                }
                                // Word metadata (JLPT level, pitch accent,
                                // frequency) on one line, from the same
                                // shared formatter as the related rows and
                                // the launcher.
                                Text {
                                    visible: text !== ""
                                    text: root.mainWord ? ResultFormat.wordMetaLine(root.mainWord) : ""
                                    width: parent.width
                                    elide: Text.ElideRight
                                    color: Theme.surfaceVariantText
                                    font.pixelSize: Theme.fontSizeSmall
                                }
                            }
                            // The speaker button is anchored to the card's
                            // right edge, vertically centred — it used to
                            // sit in the meta row, in the text flow, so it
                            // drifted left whenever the meta line was
                            // empty. Icon-only: a volume_up glyph, not
                            // the ▶ text glyph.
                            DButton {
                                id: mainAudioButton
                                width: 40
                                buttonHeight: 30
                                iconName: "volume_up"
                                tooltipText: "Play pronunciation"
                                visible: root.audioAvailable
                                enabled: root.mainWord !== null && root.audioFailedTerm !== root.mainWord.term
                                backgroundColor: Theme.surfaceContainerHigh
                                textColor: Theme.surfaceText
                                anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                onClicked: root.playAudio(root.mainWord)
                            }
                            // The kanji cards and related rows were clickable
                            // (focusKanji / focusWord) but this card had no
                            // handlers at all, so clicking the main word did
                            // nothing. Same behaviour as the related rows:
                            // put the word in the search field and look it
                            // up — useful after an English search, where the
                            // field still shows the English query.
                            HoverHandler { id: focusedHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { enabled: !root.lookupBusy; onTapped: root.focusWord(root.mainWord) }
                            Keys.onReturnPressed: root.focusWord(root.mainWord)
                            Keys.onEnterPressed: root.focusWord(root.mainWord)
                            Keys.onSpacePressed: root.focusWord(root.mainWord)
                            Keys.onEscapePressed: root.closePopout()
                        }

                        Column {
                            visible: root.relatedWords.length > 0
                            width: parent.width
                            spacing: Theme.spacingS
                            opacity: root.lookupBusy ? 0.6 : 1
                            Text {
                                text: root.mainWord ? "RELATED WORDS" : "MATCHING WORDS"
                                color: Theme.surfaceVariantText
                                font.pixelSize: Theme.fontSizeSmall
                                font.bold: true
                            }
                            Column {
                                width: parent.width
                                spacing: 0
                                Repeater {
                                    id: relatedRepeater
                                    model: root.relatedWords
                                    delegate: Rectangle {
                                        required property var modelData
                                        required property int index
                                        width: parent.width
                                        height: Math.max(52, relatedContent.implicitHeight + 16)
                                        radius: Theme.cornerRadius
                                        color: relatedHover.hovered || activeFocus
                                            ? Qt.rgba(Theme.surfaceText.r, Theme.surfaceText.g, Theme.surfaceText.b, 0.085) : "transparent"
                                        border.width: activeFocus ? 1 : 0
                                        border.color: Theme.primary
                                        activeFocusOnTab: true
                                        onActiveFocusChanged: if (activeFocus) root.revealResult(this)

                                        Column {
                                            id: relatedContent
                                            // Right margin leaves room for
                                            // the speaker button anchored to
                                            // the row's right edge.
                                            anchors { left: parent.left; right: parent.right; leftMargin: 12; rightMargin: root.audioAvailable ? 64 : 12; verticalCenter: parent.verticalCenter }
                                            spacing: 3
                                            Row {
                                                width: parent.width
                                                spacing: Theme.spacingS
                                                Text {
                                                    id: relatedTerm
                                                    width: Math.min(implicitWidth, parent.width * 0.58)
                                                    text: modelData.term || ""
                                                    elide: Text.ElideRight
                                                    color: Theme.surfaceText
                                                    font.pixelSize: Theme.fontSizeSmall + 1
                                                    font.bold: true
                                                }
                                                Text {
                                                    anchors.baseline: relatedTerm.baseline
                                                    width: Math.max(0, parent.width - relatedTerm.width - parent.spacing)
                                                    text: modelData.reading === modelData.term ? "" : (modelData.reading || "")
                                                    elide: Text.ElideRight
                                                    color: Theme.surfaceVariantText
                                                    font.pixelSize: Theme.fontSizeSmall
                                                }
                                            }
                                            Text {
                                                width: parent.width
                                                text: modelData.glosses || ""
                                                elide: Text.ElideRight
                                                color: Theme.surfaceVariantText
                                                font.pixelSize: Theme.fontSizeSmall
                                            }
                                            Text {
                                                visible: text !== ""
                                                text: ResultFormat.wordMetaLine(modelData)
                                                width: parent.width
                                                elide: Text.ElideRight
                                                color: Theme.surfaceVariantText
                                                font.pixelSize: Theme.fontSizeSmall
                                            }
                                        }
                                        // Speaker button, anchored to the
                                        // row's right edge and vertically
                                        // centred — never in the text flow,
                                        // so it stays put even when the
                                        // meta line is empty.
                                        DButton {
                                            id: relatedAudioButton
                                            width: 40
                                            buttonHeight: 28
                                            iconName: "volume_up"
                                            tooltipText: "Play pronunciation"
                                            visible: root.audioAvailable
                                            enabled: root.audioFailedTerm !== modelData.term
                                            backgroundColor: Theme.surfaceContainerHigh
                                            textColor: Theme.surfaceText
                                            anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                            onClicked: root.playAudio(modelData)
                                        }
                                        HoverHandler { id: relatedHover; cursorShape: Qt.PointingHandCursor }
                                        TapHandler { enabled: !root.lookupBusy; onTapped: root.focusWord(modelData) }
                                        Keys.onReturnPressed: root.focusWord(modelData)
                                        Keys.onEnterPressed: root.focusWord(modelData)
                                        Keys.onSpacePressed: root.focusWord(modelData)
                                        Keys.onEscapePressed: root.closePopout()
                                        Keys.onDownPressed: {
                                            var next = relatedRepeater.itemAt(Math.min(index + 1, relatedRepeater.count - 1))
                                            if (next) { next.forceActiveFocus(); root.revealResult(next) }
                                        }
                                        Keys.onUpPressed: {
                                            if (index === 0) searchField.forceActiveFocus()
                                            else {
                                                var previous = relatedRepeater.itemAt(index - 1)
                                                if (previous) { previous.forceActiveFocus(); root.revealResult(previous) }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                Row {
                    width: parent.width
                    spacing: Theme.spacingS
                    Text {
                        width: Math.max(0, parent.width - dictionariesButton.width - closeHint.width - parent.spacing * 2)
                        text: root.shortcutLabel !== "" ? "Shortcut  " + root.shortcutLabel : "No shortcut detected"
                        elide: Text.ElideRight
                        color: Theme.surfaceVariantText
                        font.pixelSize: Theme.fontSizeSmall
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    DButton {
                        id: dictionariesButton
                        width: 110
                        buttonHeight: 28
                        text: "Dictionaries"
                        backgroundColor: Theme.surfaceContainerHigh
                        textColor: Theme.surfaceText
                        onClicked: pickLauncher.running = true
                    }
                    Text {
                        id: closeHint
                        text: "Esc  Close"
                        color: Theme.surfaceVariantText
                        font.pixelSize: Theme.fontSizeSmall
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }
}
