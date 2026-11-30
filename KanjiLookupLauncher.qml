import QtQuick
import Quickshell
import Quickshell.Io
import qs.Services
import "scripts/result-format.js" as ResultFormat

// Kanji Lookup launcher search provider for Dux / DMS.
//
// Type "kanji hello" in the launcher: the trigger ("kanji", changeable in
// settings) strips off, the rest is looked up in the offline dictionary
// via scripts/lookup-json.py, and each match becomes a row in the
// launcher — the term with a small kanji glyph icon, reading + glosses
// as the subtitle. (The manifest used to request tile viewMode, but
// tiles all look alike when words share a first kanji, so list rows
// it is.) Enter opens the panel on the word; the context menu offers
// Copy word / Copy reading / Copy definition; Shift+Enter pastes the
// term (getPasteText / getPasteArgs).
//
// getItems() is synchronous but a dictionary lookup is not, so while a
// lookup runs it returns a "Searching…" row, and when the results land
// it tells the launcher to ask again — via pluginService
// .requestLauncherUpdate(), which is what DLauncherV2 listens to. (The
// old code only emitted the itemsChanged signal, which nothing in
// DLauncherV2 is wired to — that is why results showed up once and then
// never again: a lookup finishing never refreshed the list.) Only one
// lookup runs at a time: a newer query waits for the running one to
// finish, then takes its place. A failed lookup shows a "Lookup failed"
// row instead of silently returning nothing.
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

    function showToast(message) {
        if (typeof ToastService !== "undefined")
            ToastService.showInfo("Kanji Lookup", message)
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
                    root.results = [root.lookupFailedItem("Invalid dictionary response")]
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
                    root.results = [root.lookupFailedItem(err.split("\n")[0] || ("lookup failed (" + exitCode + ")"))]
                }
            }
            // A newer query arrived while this one ran: look that up next
            // instead of showing stale results.
            if (root.currentQuery !== "" && root.currentQuery !== finished) {
                root.startLookup(root.currentQuery)
                return
            }
            root.notifyResultsChanged()
        }
    }

    // Tell the launcher the results changed. DLauncherV2 refreshes on
    // PluginService.requestLauncherUpdate; the itemsChanged signal is
    // kept for the older launcher path.
    // Named notifyResultsChanged, not resultsChanged: QML auto-generates
    // a resultsChanged signal for the `results` property above, and a
    // function with that name is a compile error that disables the
    // whole plugin.
    function notifyResultsChanged() {
        root.itemsChanged()
        if (root.pluginService && typeof root.pluginService.requestLauncherUpdate === "function")
            root.pluginService.requestLauncherUpdate(root.pluginId)
    }

    function startLookup(query) {
        root.runningQuery = query
        lookupProc.command = ["python3", root.scriptPath("bounded-run.py"), "lookup",
            "python3", root.scriptPath("lookup-json.py"), "--", query]
        lookupProc.running = true
    }

    function searchingItem(query) {
        return [{
            name: "Searching…",
            icon: "material:hourglass_empty",
            comment: query,
            action: "none",
            categories: ["Kanji Lookup"]
        }]
    }

    function lookupFailedItem(detail) {
        return {
            name: "Dictionary lookup failed",
            icon: "material:error",
            comment: detail,
            action: "none",
            categories: ["Kanji Lookup"]
        }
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
        return root.searchingItem(q)
    }

    function itemsFromResult(data) {
        var words = []
        if (data.main) words.push(data.main)
        for (var i = 0; i < (data.related || []).length; i++)
            words.push(data.related[i])
        if (words.length === 0) {
            return [{
                name: "No results found",
                icon: "material:search_off",
                comment: "Try a different word",
                action: "none",
                categories: ["Kanji Lookup"]
            }]
        }
        var items = []
        for (var j = 0; j < words.length && items.length < root.maxItems; j++)
            items.push(ResultFormat.launcherItem(words[j]))
        return items
    }

    function executeItem(item) {
        if (!item || !item.action) return
        var action = String(item.action)
        if (action === "none") return
        if (action.indexOf("open:") === 0) {
            Quickshell.execDetached(["bash", root.scriptPath("open-word.sh"), action.slice(5)])
            return
        }
        if (action.indexOf("copy:") === 0) {
            Quickshell.execDetached(["dms", "cl", "copy", action.slice(5)])
            root.showToast("Copied to clipboard")
            return
        }
        var word = ResultFormat.parseLauncherAction(action)
        if (!word || !word.term) {
            console.warn("KanjiLookup launcher: unknown action:", action)
            return
        }
        // Enter on a word row opens the panel on that word (copy lives
        // in the context menu instead).
        Quickshell.execDetached(["bash", root.scriptPath("open-word.sh"), word.term])
    }

    // Shift+Enter pastes the term into the focused window (same shape as
    // DankGifSearch: the launcher runs the returned command, then pastes).
    function getPasteText(item) {
        var word = ResultFormat.parseLauncherAction(item ? item.action : "")
        return word && word.term ? word.term : null
    }

    function getPasteArgs(item) {
        var text = root.getPasteText(item)
        return text ? ["dms", "cl", "copy", text] : null
    }

    // Context menu actions use the DankGifSearch shape: { icon, text,
    // closeLauncher, action: function }. (The old code returned
    // { name, icon, action: "copy:..." }, which DLauncherV2 never
    // calls — its executeAction only understands the built-in action
    // strings, so custom actions must carry their own function.)
    function getContextMenuActions(item) {
        var word = ResultFormat.parseLauncherAction(item ? item.action : "")
        if (!word || !word.term) return []
        var actions = [{
            icon: "open_in_new",
            text: "Open in Kanji Lookup",
            closeLauncher: true,
            action: function () {
                Quickshell.execDetached(["bash", root.scriptPath("open-word.sh"), word.term])
            }
        }, {
            icon: "content_copy",
            text: "Copy word",
            action: function () {
                Quickshell.execDetached(["dms", "cl", "copy", word.term])
                root.showToast("Copied " + word.term)
            }
        }]
        if (word.reading) {
            actions.push({
                icon: "content_copy",
                text: "Copy reading",
                action: function () {
                    Quickshell.execDetached(["dms", "cl", "copy", word.reading])
                    root.showToast("Copied reading")
                }
            })
        }
        if (word.glosses) {
            actions.push({
                icon: "content_copy",
                text: "Copy definition",
                action: function () {
                    Quickshell.execDetached(["dms", "cl", "copy", word.glosses])
                    root.showToast("Copied definition")
                }
            })
        }
        return actions
    }
}
