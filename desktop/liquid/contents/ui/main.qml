import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as Support
import org.kde.plasma.private.mpris as Mpris
import org.kde.plasma.plasmoid
import "Ascii.js" as Ascii

PlasmoidItem {
    id: tile
    preferredRepresentation: fullRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    readonly property string kind: Plasmoid.configuration.kind
    readonly property color ink: "#f4f6ff"
    readonly property color muted: "#a7adbd"
    readonly property color accent: "#bbb0fc"
    property date now: new Date()
    property var sample: ({})
    property var history: []
    property var rates: [0, 0]
    property var cpu: null
    property var gpu: null
    property int frame: 0
    readonly property string query: "taskfern-extended --liquid"

    Loader {
        active: tile.kind === "media"
        id: media
        sourceComponent: Component { Mpris.Mpris2Model {} }
    }

    Support.DataSource {
        id: runner
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source)
            if (source !== tile.query)
                return
            try {
                const next = JSON.parse(String(data.stdout))
                if (tile.sample.stamp) {
                    const elapsed = Math.max(0.1, next.stamp - tile.sample.stamp)
                    tile.rates = [Math.max(0, next.tx - tile.sample.tx) / elapsed,
                                  Math.max(0, next.rx - tile.sample.rx) / elapsed]
                    const ticks = next.cpuTotal - tile.sample.cpuTotal
                    if (ticks > 0)
                        tile.cpu = 100 * (1 - (next.cpuIdle - tile.sample.cpuIdle) / ticks)
                    if (next.gpu !== null) {
                        tile.gpu = next.gpu
                    } else if (next.gpuIdleMs !== null && tile.sample.gpuIdleMs !== null
                               && next.gpuIdleMs >= tile.sample.gpuIdleMs) {
                        tile.gpu = Math.max(0, Math.min(100,
                            100 * (1 - (next.gpuIdleMs - tile.sample.gpuIdleMs) / (elapsed * 1000))))
                    } else {
                        tile.gpu = null
                    }
                    tile.history = tile.history.slice(-48).concat([tile.rates])
                }
                tile.sample = next
            } catch (error) {
                // Keep the last successful sample through brief command failures.
            }
        }
    }
    Timer {
        interval: ["clock", "media"].includes(tile.kind) ? 1000
                  : ["system", "network"].includes(tile.kind) ? 2500 : tile.kind === "schedule" ? 5000 : 15000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: {
            tile.now = new Date()
            if (tile.kind === "media")
                media.item?.currentPlayer?.updatePosition()
            if (["weather", "system", "network", "schedule", "terminal"].includes(tile.kind))
                runner.connectSource(tile.query)
        }
    }
    Timer {
        interval: tile.kind === "weather" ? 600 : 250
        repeat: true
        running: tile.visible && ["weather", "terminal", "network"].includes(tile.kind)
        onTriggered: tile.frame = (tile.frame + 1) % 120
    }
    Timer {
        interval: 1000
        repeat: true
        running: tile.visible && tile.kind === "schedule"
        onTriggered: tile.now = new Date()
    }

    component Caption: Text {
        color: tile.ink
        font.family: "Inter"
        font.pixelSize: 15
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }
    component Glyph: Kirigami.Icon {
        Layout.preferredWidth: 22
        Layout.preferredHeight: 22
        color: tile.ink
    }
    component MediaButton: Controls.ToolButton {
        property string source
        property string label
        Layout.fillWidth: true
        Layout.preferredHeight: 32
        padding: 5
        icon.name: source
        icon.color: tile.accent
        display: Controls.AbstractButton.IconOnly
        Accessible.name: label
        Controls.ToolTip.visible: hovered
        Controls.ToolTip.text: label
    }

    fullRepresentation: Item {
        implicitWidth: 350
        implicitHeight: 145
        Rectangle {
            anchors.fill: parent
            radius: Math.min(28, height / 4)
            color: "#e01b2331"
            border.color: "#32dce6fa"
        }
        Loader {
            anchors.fill: parent
            anchors.margins: Math.min(23, parent.width * 0.065)
            sourceComponent: ({
                clock: clockCard, weather: weatherCard, system: systemCard, network: networkCard,
                media: mediaCard, schedule: scheduleCard, terminal: terminalCard
            })[tile.kind] || scheduleCard
        }
    }

    Component {
        id: clockCard
        Item {
            Repeater {
                model: [" .:·\n :\n ·", "·:.\n  :\n  ·", " ·\n :\n `:·", "  ·\n  :\n·:'"]
                Caption {
                    required property int index
                    required property string modelData
                    x: index % 2 ? parent.width - width + 8 : -8
                    y: index > 1 ? parent.height - height + 8 : -8
                    text: modelData
                    font.family: "monospace"
                    font.pixelSize: 11
                    color: "#8995a8"
                }
            }
            ColumnLayout {
                anchors.fill: parent
                Caption {
                    text: Qt.formatTime(tile.now, "HH:mm")
                    font.pixelSize: Math.min(60, parent.width / 4)
                    font.weight: Font.Light
                }
                Caption { text: tile.now.toLocaleDateString(Qt.locale("ru_RU"), "dddd, d MMMM").toUpperCase() }
            }
        }
    }
    Component {
        id: weatherCard
        Item {
            Caption {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: Ascii.weather(tile.sample.weatherIcon || "", tile.frame).join("\n")
                font.family: "monospace"
                font.pixelSize: Math.min(13, parent.width / 29)
                color: "#a7bfd9ef"
            }
            ColumnLayout {
                anchors.fill: parent
                RowLayout {
                    Caption {
                        text: tile.sample.temperature || "—"
                        font.pixelSize: 45
                        font.weight: Font.Light
                    }
                    Glyph { source: tile.sample.weatherIcon || "weather-few-clouds-symbolic" }
                }
                Caption { text: (tile.sample.place || "Погода").toUpperCase() }
                Caption { text: tile.sample.condition || "Нет данных" }
            }
        }
    }
    Component {
        id: systemCard
        ColumnLayout {
            Repeater {
                model: [
                    ["CPU", tile.cpu],
                    ["RAM", tile.sample.ram],
                    ["GPU", tile.gpu]
                ]
                RowLayout {
                    required property var modelData
                    Canvas {
                        Layout.preferredWidth: 22
                        Layout.preferredHeight: 22
                        onPaint: {
                            const p = getContext("2d")
                            p.clearRect(0, 0, width, height)
                            p.strokeStyle = tile.ink
                            p.lineWidth = 1.25
                            if (modelData[0] === "RAM") {
                                p.strokeRect(2.5, 6.5, 17, 8)
                                for (let x = 5; x <= 16; x += 4) {
                                    p.strokeRect(x, 9, 2, 2)
                                    p.strokeRect(x, 14.5, 1, 2)
                                }
                            } else if (modelData[0] === "GPU") {
                                p.strokeRect(2.5, 5.5, 17, 11)
                                p.beginPath()
                                p.arc(11, 11, 3.5, 0, 2 * Math.PI)
                                p.moveTo(2.5, 9)
                                p.lineTo(0.5, 9)
                                p.stroke()
                            } else {
                                p.strokeRect(5, 5, 12, 12)
                                p.strokeRect(8, 8, 6, 6)
                                for (let x = 7; x <= 15; x += 4) {
                                    p.fillStyle = tile.ink
                                    p.fillRect(x, 2, 1, 3)
                                    p.fillRect(x, 17, 1, 3)
                                    p.fillRect(2, x, 3, 1)
                                    p.fillRect(17, x, 3, 1)
                                }
                            }
                        }
                    }
                    Caption { text: modelData[0]; Layout.preferredWidth: 44 }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 8
                        radius: 4
                        color: "#414958"
                        Rectangle {
                            height: parent.height
                            width: parent.width * Math.min(100, Math.max(0, modelData[1] || 0)) / 100
                            radius: 4
                            color: tile.accent
                        }
                    }
                    Caption {
                        text: Number.isFinite(modelData[1])
                              ? (modelData[0] === "GPU" && tile.sample.gpu === null ? "≈" : "")
                                + Math.round(modelData[1]) + "%" : "—"
                        Layout.minimumWidth: Math.max(50, implicitWidth + 3)
                        elide: Text.ElideNone
                        horizontalAlignment: Text.AlignRight
                    }
                }
            }
        }
    }
    Component {
        id: networkCard
        ColumnLayout {
            function speed(value) {
                return value >= 1e6 ? (value / 1e6).toFixed(1) + " МБ/с" : (value / 1e3).toFixed(1) + " КБ/с"
            }
            RowLayout {
                Caption { text: "↑  " + speed(tile.rates[0]); Layout.fillWidth: true }
                Caption { text: "↓  " + speed(tile.rates[1]) }
            }
            Column {
                id: trafficChart
                Layout.fillWidth: true
                Layout.fillHeight: true
                readonly property int columns: Math.max(12, Math.min(49, Math.floor(width / 6)))
                Repeater {
                    model: Ascii.traffic(tile.history, trafficChart.columns, 9, tile.frame)
                    Caption {
                        required property string modelData
                        required property int index
                        width: parent.width
                        height: Math.max(5, parent.height / 9)
                        text: modelData
                        font.family: "monospace"
                        font.pixelSize: Math.min(10, height)
                        verticalAlignment: Text.AlignVCenter
                        horizontalAlignment: Text.AlignRight
                        color: index < 4 ? "#d4e4ff" : index > 4 ? tile.accent : "#657a8f"
                    }
                }
            }
        }
    }
    Component {
        id: mediaCard
        RowLayout {
            readonly property var player: media.item?.currentPlayer
            readonly property bool playing: player?.playbackStatus === Mpris.PlaybackStatus.Playing
            spacing: 15
            Rectangle {
                readonly property real edge: Math.min(112, parent.width * 0.32, parent.height)
                Layout.preferredWidth: edge
                Layout.preferredHeight: edge
                Layout.alignment: Qt.AlignVCenter
                radius: 9
                color: "#404958"
                Image {
                    anchors.fill: parent
                    source: player?.artUrl || ""
                    fillMode: Image.PreserveAspectFit
                    clip: true
                }
                Kirigami.Icon {
                    anchors.centerIn: parent
                    width: 34; height: 34
                    visible: !player?.artUrl
                    source: "audio-x-generic-symbolic"
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Caption { text: player?.track || "Нет воспроизведения"; font.bold: true; Layout.fillWidth: true }
                Caption { text: player?.artist || ""; color: tile.muted; Layout.fillWidth: true }
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 3
                    color: "#4b5364"
                    Rectangle {
                        height: parent.height
                        width: parent.width * Math.max(0, Math.min(1, (player?.position || 0) / (player?.length || 1)))
                        color: tile.accent
                    }
                }
                RowLayout {
                    MediaButton {
                        source: "media-playlist-shuffle"
                        label: "Перемешать"
                        enabled: !!player?.canControl && player.shuffle !== Mpris.ShuffleStatus.Unknown
                        onClicked: player.shuffle = player.shuffle === Mpris.ShuffleStatus.On ? Mpris.ShuffleStatus.Off : Mpris.ShuffleStatus.On
                    }
                    MediaButton { source: "media-skip-backward"; label: "Предыдущий трек"; enabled: !!player?.canGoPrevious; onClicked: player.Previous() }
                    MediaButton {
                        source: playing ? "media-playback-pause" : "media-playback-start"
                        label: playing ? "Пауза" : "Воспроизвести"
                        enabled: playing ? !!player?.canPause : !!player?.canPlay
                        onClicked: playing ? player.Pause() : player.Play()
                    }
                    MediaButton { source: "media-skip-forward"; label: "Следующий трек"; enabled: !!player?.canGoNext; onClicked: player.Next() }
                    MediaButton {
                        source: "media-playlist-repeat"
                        label: "Повтор"
                        enabled: !!player?.canControl && player.loopStatus !== Mpris.LoopStatus.Unknown
                        onClicked: player.loopStatus = player.loopStatus === Mpris.LoopStatus.None ? Mpris.LoopStatus.Playlist : Mpris.LoopStatus.None
                    }
                }
            }
        }
    }
    Component {
        id: scheduleCard
        ColumnLayout {
            id: schedule
            readonly property double timestamp: tile.now.getTime()
            readonly property var periods: tile.sample.upcoming || []
            readonly property var active: periods.find(row => row.starts <= timestamp && timestamp < row.ends)
            readonly property var shown: (active ? [active] : [])
                .concat(periods.filter(row => row.starts > timestamp)).slice(0, 2)
            RowLayout {
                Glyph { source: "view-calendar-day-symbolic" }
                Caption { text: schedule.active ? "Сейчас идёт пара" : "Следующая пара"; font.bold: true }
            }
            Repeater {
                model: schedule.shown.length ? schedule.shown : [{
                    title: "Занятий нет", time: tile.sample.tasksDue ? "Задачи: " + tile.sample.tasksDue : ""
                }]
                Rectangle {
                    required property int index
                    required property var modelData
                    readonly property bool inProgress: modelData.starts <= schedule.timestamp
                                                       && schedule.timestamp < modelData.ends
                    readonly property int remaining: inProgress ? Math.ceil((modelData.ends - schedule.timestamp) / 60000) : 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: 5
                    color: index === 0 ? "#334051" : "transparent"
                    Rectangle { width: 3; height: parent.height; radius: 2; color: tile.accent; visible: index === 0 }
                    ColumnLayout {
                        anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 8
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            Caption { text: (index === 0 ? "" : "Далее: ") + modelData.title; Layout.fillWidth: true; color: index === 0 ? tile.ink : tile.muted }
                            Caption { text: inProgress ? "Осталось " + remaining + " мин" : modelData.time; font.pixelSize: 13; color: index === 0 ? tile.ink : tile.muted }
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 3
                            visible: inProgress
                            radius: 2
                            color: "#475569"
                            Rectangle {
                                height: parent.height
                                width: inProgress ? parent.width * (schedule.timestamp - modelData.starts)
                                                    / (modelData.ends - modelData.starts) : 0
                                radius: 2
                                color: tile.accent
                            }
                        }
                    }
                }
            }
            TapHandler { onTapped: runner.connectSource("taskfern-extended") }
        }
    }
    Component {
        id: terminalCard
        Item {
            id: terminal
            activeFocusOnTab: true
            function openTerminal() { runner.connectSource("konsole --separate") }
            Accessible.role: Accessible.Button
            Accessible.name: "Открыть Konsole"
            Accessible.onPressAction: openTerminal()
            Keys.onReturnPressed: openTerminal()
            Keys.onSpacePressed: openTerminal()
            Caption {
                width: parent.width * 0.53
                text: "> " + (tile.sample.prompt || "~") + "\n" + (tile.frame % 4 < 2 ? "▌" : "\u00a0")
                color: tile.accent
                font.family: "monospace"
                font.pixelSize: 16
            }
            Caption {
                anchors.bottom: parent.bottom
                text: "Открыть Konsole ↵"
                color: terminal.activeFocus ? tile.accent : tile.muted
                font.pixelSize: 12
            }
            Caption {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: Ascii.penguin(tile.frame)
                font.family: "monospace"
                font.pixelSize: Math.min(12, parent.width / 53, parent.height / 17)
                color: "#c5d6ef"
            }
            TapHandler { onTapped: terminal.openTerminal() }
        }
    }
}
