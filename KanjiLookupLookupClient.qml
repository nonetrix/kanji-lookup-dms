import QtQuick
import Quickshell.Io
import "scripts/result-format.js" as ResultFormat

// Async lookup backend for the Kanji Lookup launcher. The provider
// (KanjiLookupLauncher.qml) owns the launcher contract and actions; this
// component owns the one-at-a-time lookup process and its query queue.
// A newer query replaces a stale result when the running process exits.
QtObject {
    id: root

    readonly property int maxItems: 8
    property var results: []
    property string currentQuery: ""
    property string runningQuery: ""

    signal finished()

    function scriptPath(name) {
        return String(Qt.resolvedUrl("scripts/" + name)).replace(/^file:\/\//, "")
    }

    // NOTE: QtObject has no default property, so a bare child Process {}
    // is a compile error. Declare it as a named property. DMS aborts
    // loading the whole plugin if any surface fails to compile.
    property Process lookupProc: Process {
        id: lookupProc
        stdout: StdioCollector { id: lookupOut; waitForEnd: true }
        stderr: StdioCollector { id: lookupErr; waitForEnd: true }
        onExited: function(exitCode) {
            var finishedQuery = root.runningQuery
            root.runningQuery = ""
            if (exitCode === 0) {
                try {
                    root.results = ResultFormat.launcherItems(
                        JSON.parse(String(lookupOut.text || "{}")), root.maxItems)
                } catch (e) {
                    console.warn("KanjiLookup launcher: bad lookup output:", e)
                    root.results = [ResultFormat.lookupFailedItem("Invalid dictionary response")]
                }
            } else {
                var err = String(lookupErr.text || "").trim()
                if (err.indexOf("DB_MISSING") !== -1 || err.indexOf("DB_OUTDATED") !== -1) {
                    // No dictionary yet: one item that opens the widget,
                    // which shows the Run setup button.
                    root.results = [ResultFormat.dictionarySetupItem()]
                } else {
                    console.warn("KanjiLookup launcher: lookup failed:", err.split("\n")[0])
                    root.results = [ResultFormat.lookupFailedItem(
                        err.split("\n")[0] || ("lookup failed (" + exitCode + ")"))]
                }
            }
            // A newer query arrived while this one ran: look that up next
            // instead of showing stale results.
            if (root.currentQuery !== "" && root.currentQuery !== finishedQuery) {
                root.startLookup(root.currentQuery)
                return
            }
            root.finished()
        }
    }

    function startLookup(query) {
        root.runningQuery = query
        lookupProc.command = ["python3", root.scriptPath("bounded-run.py"), "lookup",
            "python3", root.scriptPath("lookup-json.py"), "--", query]
        lookupProc.running = true
    }

    // Set the active query and kick off a lookup only when none is running.
    // An empty query just clears the previous results (no process started).
    function request(query) {
        root.currentQuery = String(query || "").trim()
        root.results = []
        if (root.currentQuery !== "" && !lookupProc.running)
            root.startLookup(root.currentQuery)
    }
}
