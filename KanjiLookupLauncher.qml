import QtQuick
import Quickshell
import qs.Services
import "scripts/result-format.js" as ResultFormat

// Kanji Lookup launcher search provider for Dux / DMS.
//
// Type "kanji hello": the trigger ("kanji", changeable in settings)
// strips off and the rest is looked up in the offline dictionary via
// scripts/lookup-json.py; each match becomes a list row (term, reading
// + glosses as the subtitle). Enter opens the panel on the word, the
// context menu offers Copy word / Copy reading / Copy definition,
// Shift+Enter pastes the term.
//
// getItems() is synchronous but a lookup is not, so while one runs it
// returns a "Searching…" row, and when results land it asks the
// launcher to refresh via pluginService.requestLauncherUpdate().
// That is what DLauncherV2 listens to. The lookup process and its
// single-flight queue live in KanjiLookupLookupClient.qml; row shapes
// live in scripts/result-format.js. One lookup runs at a time; a newer
// query waits, then takes its place. A failed lookup shows a
// "Lookup failed" row instead of silently returning nothing.
QtObject {
    id: root

    property var pluginService: null
    property string trigger: "kanji"

    signal itemsChanged()

    readonly property string pluginId: "kanjiLookup"

    // QtObject has no default property: declare the backend as a named
    // property, not a bare child. It signals when new results are ready.
    property var lookup: KanjiLookupLookupClient {
        onFinished: root.notifyResultsChanged()
    }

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

    // DLauncherV2 refreshes on PluginService.requestLauncherUpdate; the
    // itemsChanged signal is kept for the older launcher path. Named
    // notifyResultsChanged, not resultsChanged: QML auto-generates a
    // resultsChanged signal for the `results` property, and a function
    // with that name is a compile error that disables the whole plugin.
    function notifyResultsChanged() {
        root.itemsChanged()
        if (root.pluginService && typeof root.pluginService.requestLauncherUpdate === "function")
            root.pluginService.requestLauncherUpdate(root.pluginId)
    }

    function getItems(query) {
        var q = String(query || "").trim()
        if (q === root.lookup.currentQuery)
            return root.lookup.results
        root.lookup.request(q)
        if (q === "") return []
        return ResultFormat.searchingItem(q)
    }

    function executeItem(item) {
        if (!item || !item.action) return
        var action = String(item.action)
        if (action === "none") return
        if (action.indexOf("open:") === 0) {
            Quickshell.execDetached(["bash", root.scriptPath("open-word.sh"), action.slice(5)])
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
    // closeLauncher, action: function }. The launcher only runs the
    // built-in action strings itself, so custom actions carry a function.
    function copyAction(text, value, toast) {
        return {
            icon: "content_copy",
            text: text,
            action: function () {
                Quickshell.execDetached(["dms", "cl", "copy", value])
                root.showToast(toast)
            }
        }
    }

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
        }, root.copyAction("Copy word", word.term, "Copied " + word.term)]
        if (word.reading)
            actions.push(root.copyAction("Copy reading", word.reading, "Copied reading"))
        if (word.glosses)
            actions.push(root.copyAction("Copy definition", word.glosses, "Copied definition"))
        return actions
    }
}
