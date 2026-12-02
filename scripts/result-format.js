// Shared result formatting for the Kanji Lookup widget and launcher:
// one source of truth for how a word's metadata is shown, so the kanji
// cards, the main word card, the related rows and the launcher rows all
// render the same labels. Pure functions, no I/O — unit-tested in
// tests/test_result_format.py (run under node). Keep it plain JS (no
// .pragma library, which node cannot parse) and never duplicate these
// formats inline.

// Pronunciation audio: Yomitan's Japanese audio defaults are
// JapanesePod101 + Jisho.org, and both resolve to the JapanesePod101
// audio endpoint (it 301-redirects to a real mp3). The clip is
// downloaded and checked before it plays (see play-audio.py).
var AUDIO_BASE = "https://assets.languagepod101.com/dictionary/japanese/audiomp3.php";

function jlptLabel(level) {
    if (typeof level !== "number" || level < 1 || level > 5) return "";
    return "N" + level;
}

function pitchLabel(position) {
    if (typeof position !== "number") return "";
    return "Pitch " + position;
}

function freqLabel(freq) {
    // freq: { source: { rank, display } } — show the best (lowest) rank.
    var best = null;
    for (var source in freq) {
        if (!Object.prototype.hasOwnProperty.call(freq, source)) continue;
        var entry = freq[source];
        if (!entry || typeof entry.rank !== "number") continue;
        if (best === null || entry.rank < best.rank)
            best = { rank: entry.rank, source: source };
    }
    if (best === null) return "";
    return best.source.toUpperCase() + " #" + best.rank;
}

// One meta line for a word: "N3  ·  Pitch 1  ·  JPDB #2214", with only
// the parts that exist. Used by the main word card and the related rows.
function wordMetaLine(word) {
    if (!word) return "";
    return [jlptLabel(word.jlpt), pitchLabel(word.pitch), freqLabel(word.freq || {})]
        .filter(function (part) { return part !== ""; }).join("  ·  ");
}

// The kanji strip's bottom line: "4 strokes  ·  Grade 2  ·  N5".
function kanjiMetaLine(entry) {
    if (!entry) return "";
    return [entry.strokes != null ? entry.strokes + " strokes" : "",
            entry.grade != null ? "Grade " + entry.grade : "",
            jlptLabel(entry.jlpt)].filter(Boolean).join("  ·  ");
}

// Launcher row subtitle: "reading — glosses".
function launcherComment(word) {
    if (!word) return "";
    var reading = word.reading || "";
    var glosses = word.glosses || "";
    return reading ? reading + " — " + glosses : glosses;
}

function firstChar(term) {
    var text = String(term || "");
    return text.length > 0 ? text.charAt(0) : "";
}

// The action string carries the word payload as JSON, so the launcher
// can read the term, reading and glosses without a second lookup.
function launcherAction(word) {
    return "kanji:" + JSON.stringify({
        term: word.term || "",
        reading: word.reading || "",
        glosses: word.glosses || ""
    });
}

// The launcher action string, or null when it is not one of ours.
function parseLauncherAction(action) {
    if (typeof action !== "string" || action.indexOf("kanji:{") !== 0) return null;
    try {
        var data = JSON.parse(action.slice("kanji:".length));
        return { term: data.term || "", reading: data.reading || "", glosses: data.glosses || "" };
    } catch (e) {
        return null;
    }
}

// A full launcher item for one word, shown as a list row: the term
// with a small kanji glyph icon (unicode: icon), reading + glosses
// as the subtitle.
function launcherItem(word) {
    return {
        name: word.term || "",
        icon: "unicode:" + firstChar(word.term),
        comment: launcherComment(word),
        action: launcherAction(word),
        categories: ["Kanji Lookup"],
        keywords: [word.term || "", word.reading || ""]
    };
}

function audioUrl(term, reading) {
    var kanji = encodeURIComponent(term || "");
    var kana = encodeURIComponent(reading || term || "");
    return AUDIO_BASE + "?kanji=" + kanji + "&kana=" + kana;
}

// Non-word launcher rows. The launcher returns these while a lookup runs or
// when it cannot produce results, so their shape lives here with the other
// launcher rows instead of being duplicated in QML.
function searchingItem(query) {
    return [{
        name: "Searching…",
        icon: "material:hourglass_empty",
        comment: query,
        action: "none",
        categories: ["Kanji Lookup"]
    }];
}

function lookupFailedItem(detail) {
    return {
        name: "Dictionary lookup failed",
        icon: "material:error",
        comment: detail,
        action: "none",
        categories: ["Kanji Lookup"]
    };
}

function noResultsItem() {
    return {
        name: "No results found",
        icon: "material:search_off",
        comment: "Try a different word",
        action: "none",
        categories: ["Kanji Lookup"]
    };
}

// One row that opens the widget, which shows the Run setup button. Used for
// both DB_MISSING and DB_OUTDATED.
function dictionarySetupItem() {
    return {
        name: "Dictionary not built yet",
        icon: "material:download",
        comment: "Open Kanji Lookup to build the dictionary",
        action: "open:",
        categories: ["Kanji Lookup"]
    };
}

// Cap a lookup response at maxItems rows, main word first.
function launcherItems(data, maxItems) {
    var words = (data.main ? [data.main] : []).concat(data.related || []);
    if (words.length === 0) return [noResultsItem()];
    var items = [];
    for (var j = 0; j < words.length && items.length < maxItems; j++)
        items.push(launcherItem(words[j]));
    return items;
}
