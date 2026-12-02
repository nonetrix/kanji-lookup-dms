import QtQuick
import Quickshell
import Quickshell.Io
import qs.Common
import qs.Widgets
import qs.DCommon.Widgets
import qs.Modules.Plugins
import qs.Services
import "scripts/word-navigation.js" as WordNavigation
import "scripts/result-format.js" as ResultFormat

// Kanji Lookup bar widget for Dux / DankMaterialShell (DMS >= 2.0).
//
// Port of the Omarchy plugin io.github.expri-commits.kanji-lookup.
// The dictionary engine is the reworked one: scripts/lookup-json.py
// over the sqlite DB built by scripts/build-db.py, scripts/ocr.sh for
// capture, scripts/bounded-run.py for resource limits. The shell
// integration is DMS-native (PluginComponent / PopoutComponent /
// Theme, DTextField / DFlickable / DButton controls).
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

    // Bar pill: the 辞 glyph, as in the original. One component for
    // both bar orientations.
    pillIcon: "translate"
    pillText: "辞"
    horizontalBarPill: barPill
    verticalBarPill: barPill
    Component {
        id: barPill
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

    // The popout is a separate QML scope, so it cannot reach these ids by
    // name. These hooks are its interface to this component's timer/processes.
    function restartDebounce() { debounce.restart() }
    function runSetup() { setupLauncher.running = true }
    function pickDictionaries() { pickLauncher.running = true }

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
    // hands them over in Component.onCompleted (in KanjiLookupPopout.qml).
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

    // Code-point count, not UTF-16 length: astral characters (emoji)
    // count once, like the 4,096-character limit in lookup-json.py.
    function queryTooLong(query) {
        return [...query].length > root.maxQueryLength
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

    // Put a word in the search field and look it up (entryId "" for a
    // plain query, the entry's id to open that exact entry).
    function focus(term, entryId) {
        if (root.lookupBusy || !term) return
        debounce.stop()
        root.lastQuery = term
        searchFieldRef.text = term
        root.queueLookup(term, entryId, root.mainWord)
    }

    function focusWord(word) {
        if (!word || !word.id) return
        root.focus(String(word.term || "").trim(), String(word.id))
    }

    function focusKanji(character) {
        root.focus(String(character || ""), "")
    }

    function searchFor(q) {
        var query = String(q || "").trim()
        searchFieldRef.text = query
        root.lookup(query)
    }

    function showDictionarySetup(outdated) {
        root.dbMissing = true
        root.statusText = outdated
            ? "Dictionaries need updating. Run setup to rebuild them with correct spelling/reading pairs."
            : "Dictionaries not built yet. Run setup to build them (a few minutes)."
    }

    // A fresh search replaces the panel; navigating to a focused word
    // keeps the previous results underneath it.
    function clearIfFresh(request) {
        if (!request.entryId && !request.previous) root.clearResults()
    }

    function finishLookup(exitCode, request) {
        if (request.seq !== root.lookupSeq || searchFieldRef.text !== request.fieldText) return
        var out = String(outCollector.text || "")
        var err = String(errCollector.text || "").trim()
        var outdated = out.trim() === "DB_OUTDATED" || err.indexOf("DB_OUTDATED") !== -1
        if (outdated || out.trim() === "DB_MISSING" || err.indexOf("DB_MISSING") !== -1) {
            root.clearIfFresh(request)
            root.showDictionarySetup(outdated)
            return
        }
        if (exitCode !== 0) {
            root.clearIfFresh(request)
            root.statusText = err.split("\n")[0].trim() || ("lookup failed (" + exitCode + ")")
            return
        }
        try {
            root.applyResult(JSON.parse(out), request)
        } catch (error) {
            root.clearIfFresh(request)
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
    // downloaded and checked before it plays. JapanesePod101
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

    // Re-probe on open, so a completed setup clears the prompt on the
    // next visit; the speaker buttons only show when a player exists.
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

    // Both run in a terminal: the scripts may live in a read-only
    // checkout with no +x bit (bash, not a direct exec), and the
    // picker needs a tty for its prompts.
    Process {
        id: setupLauncher
        command: ["xdg-terminal-exec", "-e", "bash", root.setupPath()]
    }

    Process {
        id: pickLauncher
        command: ["xdg-terminal-exec", "-e", "bash", root.scriptPath("pick-dictionaries.sh")]
    }

    // ---- popout ----
    // Separate QML scope: see KanjiLookupPopout.qml. The widget is passed in
    // as `controller` so the popout can reach lookup state, helpers and refs.
    popoutContent: Component {
        KanjiLookupPopout { controller: root }
    }
}
