import QtQuick
import Quickshell
import Quickshell.Io
import qs.Services

// Kanji Lookup launcher search provider for Dux / DMS.
//
// Type "kanji hello" in the launcher: the trigger ("kanji", changeable in
// settings) strips off, the rest is looked up in the offline dictionary
// via scripts/lookup-json.py, and each match becomes a launcher item.
// Picking one hands the word to the plugin daemon (dms ipc call
// kanjiLookup lookup) and opens the bar widget popout on it
// (scripts/open-word.sh).
//
// Follows the bundled LauncherExample / LauncherImageExample plugins and
// the kaomojiPicker launcher in hthienloc/dms-plugins: a plain QtObject
// with pluginService, trigger, itemsChanged, getItems and executeItem.
// getItems() is synchronous but a dictionary lookup is not, so it returns
// the last completed results immediately and runs the lookup in the
// background; itemsChanged() tells the launcher to ask again when the new
// results land. Only one lookup runs at a time: a newer query waits for
// the running one to finish, then takes its place.
QtObject {
    id: root

    property var pluginService: null
    property string trigger: "kanji"

    signal itemsChanged()

    readonly property string pluginId: "kanjiLookup"
    readonly property int maxItems: 8

    property var results: []
    property string currentQuery: ""
    property string runningQuery: ""

    function scriptPath(name) {
        return String(Qt.resolvedUrl("scripts/" + name)).replace(/^file:\/\//, "")
    }

    Component.onCompleted: {
        if (pluginService)
            trigger = pluginService.loadPluginData(pluginId, "trigger", "kanji")
    }

    property Connections pluginServiceConnections: Connections {
        target: pluginService
        function onPluginDataChanged(id) {
            if (id === root.pluginId)
                root.trigger = pluginService.loadPluginData(root.pluginId, "trigger", "kanji")
        }
    }

    // NOTE: QtObject has no default property, so a bare child Process {}
    // is a compile error ("Cannot assign to non-existent default
    // property") — and DMS aborts loading the whole plugin when any
    // surface fails to compile. The Process must be a named property.
    property Process lookupProc: Process {
        id: lookupProc
        stdout: StdioCollector { id: lookupOut; waitForEnd: true }
        stderr: StdioCollector { id: lookupErr; waitForEnd: true }
        onExited: function(exitCode) {
            var finished = root.runningQuery
            root.runningQuery = ""
            if (exitCode === 0) {
                try {
                    root.results = root.itemsFromResult(JSON.parse(String(lookupOut.text || "{}")))
                } catch (e) {
                    console.warn("KanjiLookup launcher: bad lookup output:", e)
                    root.results = []
                }
            } else {
                var err = String(lookupErr.text || "").trim()
                if (err.indexOf("DB_MISSING") !== -1 || err.indexOf("DB_OUTDATED") !== -1) {
                    // No dictionary yet: one item that opens the widget,
                    // which shows the Run setup button.
                    root.results = [{
                        name: "Dictionary not built yet",
                        icon: "material:download",
                        comment: "Open Kanji Lookup to build the dictionary",
                        action: "open:",
                        categories: ["Kanji Lookup"]
                    }]
                } else {
                    console.warn("KanjiLookup launcher: lookup failed:", err.split("\n")[0])
                    root.results = []
                }
            }
            // A newer query arrived while this one ran: look that up next
            // instead of showing stale results.
            if (root.currentQuery !== "" && root.currentQuery !== finished) {
                root.startLookup(root.currentQuery)
                return
            }
            root.itemsChanged()
        }
    }

    function startLookup(query) {
        root.runningQuery = query
        lookupProc.command = ["python3", root.scriptPath("bounded-run.py"), "lookup",
            "python3", root.scriptPath("lookup-json.py"), "--", query]
        lookupProc.running = true
    }

    function getItems(query) {
        var q = String(query || "").trim()
        if (q === "") {
            root.currentQuery = ""
            return []
        }
        if (q === root.currentQuery)
            return root.results
        root.currentQuery = q
        root.results = []
        if (!lookupProc.running)
            root.startLookup(q)
        return root.results
    }

    function itemsFromResult(data) {
        var words = []
        if (data.main) words.push(data.main)
        for (var i = 0; i < (data.related || []).length; i++)
            words.push(data.related[i])
        var items = []
        for (var j = 0; j < words.length && items.length < root.maxItems; j++) {
            var word = words[j]
            var reading = word.reading || ""
            var comment = reading ? reading + " — " + (word.glosses || "") : (word.glosses || "")
            items.push({
                name: word.term,
                icon: "material:translate",
                comment: comment,
                action: "kanji:" + word.term,
                categories: ["Kanji Lookup"]
            })
        }
        return items
    }

    function executeItem(item) {
        if (!item || !item.action) return
        var parts = String(item.action).split(":")
        var type = parts[0]
        var data = parts.slice(1).join(":")
        if (type === "kanji" || type === "open") {
            Quickshell.execDetached(["bash", root.scriptPath("open-word.sh"), data])
        } else if (type === "copy") {
            Quickshell.execDetached(["dms", "cl", "copy", data])
            if (typeof ToastService !== "undefined")
                ToastService.showInfo("Kanji Lookup", "Copied to clipboard")
        } else {
            console.warn("KanjiLookup launcher: unknown action type:", type)
        }
    }

    function getContextMenuActions(item) {
        if (!item || !item.name) return []
        return [{ name: "Copy", icon: "material:content_copy", action: "copy:" + item.name }]
    }
}
