import QtQuick
import qs.Common
import qs.Modules.Plugins
import qs.Widgets

// Kanji Lookup settings for Dux / DMS.
PluginSettings {
    id: root
    pluginId: "kanjiLookup"

    StyledText {
        width: parent.width
        text: "Kanji Lookup"
        font.pixelSize: Theme.fontSizeLarge
        font.weight: Font.Bold
        color: Theme.surfaceText
    }

    StyledText {
        width: parent.width
        text: "Offline Japanese dictionary (Yomitan set: Jitendex, JMdict, JMnedict, KANJIDIC, frequency, JLPT, pitch). Run setup.sh once to download and build the dictionaries, then click the 辞 pill in the bar."
        font.pixelSize: Theme.fontSizeSmall
        color: Theme.surfaceVariantText
        wrapMode: Text.WordWrap
    }

    StringSetting {
        settingKey: "trigger"
        label: "Launcher trigger"
        description: "Type this prefix in the launcher to search the dictionary, e.g. kanji hello."
        placeholder: "kanji"
        defaultValue: "kanji"
    }

    StringSetting {
        settingKey: "shortcutHint"
        label: "Shortcut label"
        description: "Shown in the panel footer, e.g. Super+Shift+J. Display only — set the actual keybind in your compositor config (see README, scripts/trigger.sh)."
        placeholder: "Super+Shift+J"
        defaultValue: ""
    }
}
