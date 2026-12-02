import QtQuick
import Quickshell
import Quickshell.Io
import qs.Services
import qs.Modules.Plugins
import "scripts/selection-state.js" as SelectionState

// Kanji Lookup daemon (Dux / DMS composite plugin). The long-lived
// work lives here. The widget is per-bar and its popout is created
// on demand:
//   - the wl-paste --watch selection watchers, which timestamp primary
//     and clipboard changes so smartTrigger() can tell a fresh
//     selection from a stale one (5 second window)
//   - the Quickshell IPC handlers (e.g. `dms ipc call kanjiLookup
//     smartTrigger "$PRIMARY" "$CLIPBOARD"`, see scripts/trigger.sh)
//
// The daemon cannot open the widget popout itself. DMS has no API
// for a plugin to open its own popout, so the IPC functions only set
// shared state (PluginService global variables) and trigger.sh opens
// the popout with `dms ipc call widget toggle kanjiLookup` after
// calling the daemon.
PluginComponent {
    id: root

    // Freshness window, milliseconds.
    readonly property real selectionFreshMs: 5000
    property var watchStates: ({
        primary: { at: 0, valid: false, awaitingBaseline: true },
        clipboard: { at: 0, valid: false, awaitingBaseline: true }
    })
    property int requestSeq: 0

    function scriptPath(name) {
        return String(Qt.resolvedUrl("scripts/" + name)).replace(/^file:\/\//, "")
    }

    function recordSelectionEvent(source, event) {
        root.watchStates[source] = SelectionState.applyWatchEvent(
            root.watchStates[source], event, Date.now())
    }

    function resetWatch(source) {
        root.watchStates[source] = SelectionState.awaitingBaseline(root.watchStates[source])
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
            var primary = root.watchStates.primary
            var clipboard = root.watchStates.clipboard
            var selection = SelectionState.choose(
                primaryQuery, clipboardQuery,
                primary.valid ? primary.at : 0,
                clipboard.valid ? clipboard.at : 0,
                Date.now(), selectionFreshMs)
            if (selection) root.requestLookup(selection.text)
            else root.requestCapture()
        }

        function capture(): void { root.requestCapture() }
    }

    // One watcher per selection source. It emits framed state markers,
    // never raw selection bytes: wl-paste --watch replays the current
    // offer at startup, and the first marker establishes a cold
    // baseline. Later changes refresh only their own source, while
    // clear and nil offers invalidate it. A watcher restarts itself
    // 5s after it exits.
    component SelectionWatch : Process {
        id: watch
        required property string source
        running: true
        command: source === "primary"
            ? ["wl-paste", "--primary", "--watch", "bash", root.scriptPath("selection-watch-event.sh")]
            : ["wl-paste", "--watch", "bash", root.scriptPath("selection-watch-event.sh")]
        stdout: SplitParser { onRead: function(data) { root.recordSelectionEvent(source, data) } }
        onExited: { root.resetWatch(source); retry.start() }
        // Process has no default property for children: declare the retry
        // timer as a named property instead of a bare child object.
        property Timer retry: Timer {
            interval: 5000
            onTriggered: { root.resetWatch(source); watch.running = true }
        }
    }

    SelectionWatch { source: "primary" }
    SelectionWatch { source: "clipboard" }
}
