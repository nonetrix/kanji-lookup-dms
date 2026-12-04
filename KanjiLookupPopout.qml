import QtQuick
import qs.Common
import qs.Widgets
import qs.DCommon.Widgets
import qs.Modules.Plugins
import "scripts/result-format.js" as ResultFormat

// Kanji Lookup popout UI. KanjiLookupWidget.qml instantiates this through its
// popoutContent Component and passes itself as `controller`. A popout is its
// own QML scope, so the widget's ids and properties are not visible here;
// everything the UI needs goes through `controller`.
PopoutComponent {
    id: popoutColumn
    // Set by KanjiLookupWidget.qml when it instantiates this popout.
    property var controller: null

    headerText: "Kanji Lookup"
    detailsText: controller && controller.lookupBusy ? "Searching…" : "Offline dictionary"
    showCloseButton: true

    // Hand the popout's elements to the lookup logic (see the refs
    // declared on the widget/controller). The popout is instantiated
    // when it opens; Component.onCompleted focuses the field then.
    Component.onCompleted: {
        controller.searchFieldRef = searchField
        controller.resultScrollRef = resultScroll
        controller.kanjiStripRef = kanjiStrip
        controller.resultColumnRef = resultColumn
        controller.kanjiRowRef = kanjiRow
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

            // DTextField, not a plain TextField (which draws a red default
            // cursor here). The styling below is from hthienloc/dms-plugins'
            // DankSearchField (MIT, Copyright (c) 2026 Loc Huynh), inlined
            // because the popout is its only user.
            DTextField {
                id: searchField
                cornerRadius: typeof Theme.fullRadius === "function" ? Theme.fullRadius(width, height) : (height / 2)
                normalBorderColor: Theme.outlineVariant ?? Theme.outlineMedium ?? Theme.outline
                focusedBorderColor: (Theme.focusRingWidth ?? 0) > 0 ? (Theme.focusRingColor ?? Theme.primary) : normalBorderColor
                borderWidth: Theme.outlineWidth ?? 1
                focusedBorderWidth: Math.max(borderWidth, Theme.focusRingWidth ?? 2)
                placeholderColor: Theme.surfaceTextSecondary ?? Theme.surfaceVariantText
                leftIconName: "search"
                hidePlaceholderOnFocus: false
                showClearButton: true
                width: parent.width - captureButton.width - parent.spacing
                height: parent.height
                placeholderText: "Search a word or kanji…"
                maximumLength: controller.maxQueryLength * 2
                onTextEdited: {
                    if (text.trim() === "") controller.lookup("")
                    else if (text !== controller.lastQuery) {
                        controller.cancelLookup()
                        controller.statusText = "Searching…"
                        controller.restartDebounce()
                    }
                }
                onAccepted: controller.lookup(text)
                Keys.onPressed: function(event) {
                    if (event.key === Qt.Key_Escape) { controller.closePopout(); event.accepted = true }
                    else if (event.key === Qt.Key_Down && relatedRepeater.count > 0) {
                        var first = relatedRepeater.itemAt(0)
                        if (first) { first.forceActiveFocus(); controller.revealResult(first) }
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
                text: controller.capturing ? "Capturing…" : "Capture 撮"
                backgroundColor: Theme.surfaceContainerHigh
                textColor: Theme.surfaceText
                enabled: !controller.capturing
                onClicked: controller.capture()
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
                    visible: controller.statusText !== ""
                    text: controller.statusText
                    wrapMode: Text.Wrap
                    color: Theme.surfaceVariantText
                    font.pixelSize: Theme.fontSizeSmall
                }

                DButton {
                    visible: controller.dbMissing
                    width: parent.width
                    buttonHeight: 40
                    text: "Run setup"
                    backgroundColor: Theme.primary
                    textColor: Theme.onPrimary
                    onClicked: controller.runSetup()
                }

                Column {
                    visible: searchField.text.trim() === "" && controller.statusText === ""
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
                    visible: controller.kanjiEntries.length > 0
                    spacing: Theme.spacingS
                    opacity: controller.lookupBusy ? 0.58 : 1

                    Text {
                        text: "KANJI" + (controller.kanjiEntries.length > 1 ? "  ·  " + controller.kanjiEntries.length : "")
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
                        // anchored to the card bottom. At 106 the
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
                                model: controller.kanjiEntries
                                delegate: Rectangle {
                                    required property var modelData
                                    required property int index
                                    width: controller.kanjiEntries.length === 1 ? kanjiStrip.width
                                        : controller.kanjiEntries.length === 2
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
                                        controller.revealKanji(this)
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
                                    TapHandler { enabled: !controller.lookupBusy; onTapped: controller.focusKanji(modelData.char) }
                                    Keys.onReturnPressed: controller.focusKanji(modelData.char)
                                    Keys.onEnterPressed: controller.focusKanji(modelData.char)
                                    Keys.onSpacePressed: controller.focusKanji(modelData.char)
                                    Keys.onEscapePressed: controller.closePopout()
                                }
                            }
                        }
                    }
                }

                Rectangle {
                    visible: controller.mainWord !== null
                    width: parent.width
                    height: focusedContent.implicitHeight + 24
                    radius: Theme.cornerRadius
                    color: focusedHover.hovered || activeFocus
                        ? Qt.rgba(Theme.surfaceText.r, Theme.surfaceText.g, Theme.surfaceText.b, 0.11)
                        : Qt.rgba(Theme.surfaceText.r, Theme.surfaceText.g, Theme.surfaceText.b, 0.065)
                    border.width: activeFocus ? 1 : 0
                    border.color: Theme.primary
                    opacity: controller.lookupBusy ? 0.65 : 1
                    activeFocusOnTab: true

                    Column {
                        id: focusedContent
                        // The right margin leaves room for the
                        // speaker button anchored to the card's
                        // right edge, so the text never runs under
                        // it (12 when no player is installed).
                        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 12; topMargin: 12; bottomMargin: 12; rightMargin: controller.audioAvailable ? 64 : 12 }
                        spacing: Theme.spacingS
                        Column {
                            width: parent.width
                            spacing: 1
                            Text {
                                text: controller.mainWord ? controller.mainWord.term : ""
                                width: parent.width
                                wrapMode: Text.Wrap
                                color: Theme.surfaceText
                                font.pixelSize: 30
                                font.bold: true
                            }
                            Text {
                                visible: text !== ""
                                text: controller.mainWord && controller.mainWord.reading !== controller.mainWord.term ? controller.mainWord.reading : ""
                                width: parent.width
                                wrapMode: Text.Wrap
                                color: Theme.surfaceVariantText
                                font.pixelSize: Theme.fontSizeMedium
                            }
                        }
                        Text {
                            text: controller.mainWord ? controller.mainWord.glosses.split(" | ").map(function(sense, index, senses) {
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
                            text: controller.mainWord ? ResultFormat.wordMetaLine(controller.mainWord) : ""
                            width: parent.width
                            elide: Text.ElideRight
                            color: Theme.surfaceVariantText
                            font.pixelSize: Theme.fontSizeSmall
                        }
                    }
                    // The speaker button is anchored to the card's
                    // right edge, vertically centred. It used to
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
                        visible: controller.audioAvailable
                        enabled: controller.mainWord !== null && controller.audioFailedTerm !== controller.mainWord.term
                        backgroundColor: Theme.surfaceContainerHigh
                        textColor: Theme.surfaceText
                        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                        onClicked: controller.playAudio(controller.mainWord)
                    }
                    // The kanji cards and related rows were clickable
                    // (focusKanji / focusWord) but this card had no
                    // handlers at all, so clicking the main word did
                    // nothing. Same behaviour as the related rows:
                    // put the word in the search field and look it
                    // up. Useful after an English search, where the
                    // field still shows the English query.
                    HoverHandler { id: focusedHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { enabled: !controller.lookupBusy; onTapped: controller.focusWord(controller.mainWord) }
                    Keys.onReturnPressed: controller.focusWord(controller.mainWord)
                    Keys.onEnterPressed: controller.focusWord(controller.mainWord)
                    Keys.onSpacePressed: controller.focusWord(controller.mainWord)
                    Keys.onEscapePressed: controller.closePopout()
                }

                Column {
                    visible: controller.relatedWords.length > 0
                    width: parent.width
                    spacing: Theme.spacingS
                    opacity: controller.lookupBusy ? 0.6 : 1
                    Text {
                        text: controller.mainWord ? "RELATED WORDS" : "MATCHING WORDS"
                        color: Theme.surfaceVariantText
                        font.pixelSize: Theme.fontSizeSmall
                        font.bold: true
                    }
                    Column {
                        width: parent.width
                        spacing: 0
                        Repeater {
                            id: relatedRepeater
                            model: controller.relatedWords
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
                                onActiveFocusChanged: if (activeFocus) controller.revealResult(this)

                                Column {
                                    id: relatedContent
                                    // Right margin leaves room for
                                    // the speaker button anchored to
                                    // the row's right edge.
                                    anchors { left: parent.left; right: parent.right; leftMargin: 12; rightMargin: controller.audioAvailable ? 64 : 12; verticalCenter: parent.verticalCenter }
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
                                // centred. Never in the text flow,
                                // so it stays put even when the
                                // meta line is empty.
                                DButton {
                                    id: relatedAudioButton
                                    width: 40
                                    buttonHeight: 28
                                    iconName: "volume_up"
                                    tooltipText: "Play pronunciation"
                                    visible: controller.audioAvailable
                                    enabled: controller.audioFailedTerm !== modelData.term
                                    backgroundColor: Theme.surfaceContainerHigh
                                    textColor: Theme.surfaceText
                                    anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                    onClicked: controller.playAudio(modelData)
                                }
                                HoverHandler { id: relatedHover; cursorShape: Qt.PointingHandCursor }
                                TapHandler { enabled: !controller.lookupBusy; onTapped: controller.focusWord(modelData) }
                                Keys.onReturnPressed: controller.focusWord(modelData)
                                Keys.onEnterPressed: controller.focusWord(modelData)
                                Keys.onSpacePressed: controller.focusWord(modelData)
                                Keys.onEscapePressed: controller.closePopout()
                                Keys.onDownPressed: {
                                    var next = relatedRepeater.itemAt(Math.min(index + 1, relatedRepeater.count - 1))
                                    if (next) { next.forceActiveFocus(); controller.revealResult(next) }
                                }
                                Keys.onUpPressed: {
                                    if (index === 0) searchField.forceActiveFocus()
                                    else {
                                        var previous = relatedRepeater.itemAt(index - 1)
                                        if (previous) { previous.forceActiveFocus(); controller.revealResult(previous) }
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
                text: controller.shortcutLabel !== "" ? "Shortcut  " + controller.shortcutLabel : "No shortcut detected"
                elide: Text.ElideRight
                color: Theme.surfaceVariantText
                font.pixelSize: Theme.fontSizeSmall
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                id: closeHint
                text: "Esc  Close"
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
                onClicked: controller.pickDictionaries()
            }
        }
    }
}
