import QtQuick
import Quickshell
import Quickshell.Io
import qs.Services
import qs.Modules.Plugins
import "scripts/selection-state.js" as SelectionState

// Kanji Lookup daemon (Dux / DMS composite plugin).
//
// The bar widget is instantiated per bar, per screen, and its popout is
// created on demand, so the long-lived work lives here instead:
//   - the wl-paste --watch selection watchers, which timestamp primary and
//     clipboard changes so smartTrigger() can tell a fresh selection from
//     a stale one (same 5 second window as the Omarchy original)
//   - the Quickshell IPC handlers, reachable as e.g.
//       dms ipc call kanjiLookup smartTrigger "$PRIMARY" "$CLIPBOARD"
//     (see scripts/trigger.sh, which is what a compositor keybind runs)
//
// The daemon cannot open the widget popout itself -- DMS has no API for a
// plugin to open its own popout -- so the IPC functions only set shared
// state (PluginService global variables). The widget reads that state and
// acts on it when its popout is open, and scripts/trigger.sh toggles the
// popout with `dms ipc call widget toggle kanjiLookup` after calling the
// daemon. If that split ever stops working, the widget IPC alone
// (`dms ipc call widget toggle kanjiLookup`) still opens the panel, and
// the Capture button inside it still works.
PluginComponent {
    id: root

    // Freshness window, milliseconds. Mirrors Panel.qml in the original.
    readonly property real selectionFreshMs: 5000
    property var primarySelectionState: ({ at: 0, valid: false, awaitingBaseline: true })
    property var clipboardSelectionState: ({ at: 0, valid: false, awaitingBaseline: true })
    property int requestSeq: 0

    function scriptPath(name) {
        return String(Qt.resolvedUrl("scripts/" + name)).replace(/^file:\/\//, "")
    }

    function recordSelectionEvent(source, event) {
        if (source === "primary") {
            primarySelectionState = SelectionState.applyWatchEvent(
                primarySelectionState, event, Date.now())
        } else {
            clipboardSelectionState = SelectionState.applyWatchEvent(
                clipboardSelectionState, event, Date.now())
        }
    }

    // Ask the widget to look up `query` (sets a global var the widget
    // watches; the widget searches when its popout opens / is open).
    function requestLookup(query) {
        root.requestSeq++
        if (pluginService)
            pluginService.setGlobalVar(pluginId, "pendingQuery",
                { text: String(query || ""), seq: root.requestSeq })
    }

    function requestCapture() {
        root.requestSeq++
        if (pluginService)
            pluginService.setGlobalVar(pluginId, "captureRequest",
                { seq: root.requestSeq })
    }

    IpcHandler {
        target: "kanjiLookup"

        function open(): void { root.requestLookup("") }
        function close(): void { root.requestLookup("") }
        function show(): void { root.requestLookup("") }
        function hide(): void { root.requestLookup("") }
        function toggle(): void { root.requestLookup("") }

        // Open the panel pre-filled and looking up `query` right away.
        function lookup(query: string): void { root.requestLookup(query) }

        // Keybind entry: look up the freshest recently changed text source;
        // otherwise ask the widget to start a screen-OCR capture.
        function smartTrigger(primaryQuery: string, clipboardQuery: string): void {
            var selection = SelectionState.choose(
                primaryQuery, clipboardQuery,
                primarySelectionState.valid ? primarySelectionState.at : 0,
                clipboardSelectionState.valid ? clipboardSelectionState.at : 0,
                Date.now(), selectionFreshMs)
            if (selection) root.requestLookup(selection.text)
            else root.requestCapture()
        }

        function capture(): void { root.requestCapture() }
    }

    // Emit framed state markers rather than raw selection bytes. wl-paste
    // --watch replays the current offer at startup; the first marker
    // establishes a cold baseline. Later changes refresh only their own
    // source, while clear and nil offers invalidate it.
    Process {
        id: primaryWatch
        running: true
        command: ["wl-paste", "--primary", "--watch", "bash", root.scriptPath("selection-watch-event.sh")]
        stdout: SplitParser { onRead: function(data) { root.recordSelectionEvent("primary", data) } }
        onExited: {
            root.primarySelectionState = SelectionState.awaitingBaseline(root.primarySelectionState)
            primaryWatchRetry.start()
        }
    }

    Process {
        id: clipboardWatch
        running: true
        command: ["wl-paste", "--watch", "bash", root.scriptPath("selection-watch-event.sh")]
        stdout: SplitParser { onRead: function(data) { root.recordSelectionEvent("clipboard", data) } }
        onExited: {
            root.clipboardSelectionState = SelectionState.awaitingBaseline(root.clipboardSelectionState)
            clipboardWatchRetry.start()
        }
    }

    Timer {
        id: primaryWatchRetry
        interval: 5000
        onTriggered: {
            root.primarySelectionState = SelectionState.awaitingBaseline(root.primarySelectionState)
            primaryWatch.running = true
        }
    }
    Timer {
        id: clipboardWatchRetry
        interval: 5000
        onTriggered: {
            root.clipboardSelectionState = SelectionState.awaitingBaseline(root.clipboardSelectionState)
            clipboardWatch.running = true
        }
    }
}
