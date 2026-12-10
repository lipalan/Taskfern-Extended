import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as Support
import org.kde.plasma.private.mpris as Mpris
import org.kde.plasma.plasmoid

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
        interval: ["clock", "media"].includes(tile.kind) ? 1000 : ["system", "network"].includes(tile.kind) ? 2500 : 15000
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
    component MediaButton: Kirigami.Icon {
        signal activated()
        Layout.fillWidth: true
        Layout.preferredHeight: 20
        color: tile.accent
        opacity: enabled ? 1 : 0.35
        activeFocusOnTab: enabled
        TapHandler { onTapped: parent.activated() }
        Keys.onSpacePressed: activated()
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
        ColumnLayout {
            Caption {
                text: Qt.formatTime(tile.now, "HH:mm")
                font.pixelSize: Math.min(60, parent.width / 4)
                font.weight: Font.Light
            }
            Caption { text: tile.now.toLocaleDateString(Qt.locale("ru_RU"), "dddd, d MMMM").toUpperCase() }
        }
    }
    Component {
        id: weatherCard
        ColumnLayout {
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
    Component {
        id: systemCard
        ColumnLayout {
            Repeater {
                model: [
                    ["CPU", tile.cpu, "cpu-symbolic"],
                    ["RAM", tile.sample.ram, "memory-symbolic"],
                    ["GPU", tile.gpu, "video-display-symbolic"]
                ]
                RowLayout {
                    required property var modelData
                    Glyph { source: modelData[2] }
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
                        Layout.preferredWidth: 42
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
            Canvas {
                id: chart
                Layout.fillWidth: true
                Layout.fillHeight: true
                Connections { target: tile; function onHistoryChanged() { chart.requestPaint() } }
                onPaint: {
                    const p = getContext("2d"), samples = tile.history
                    p.clearRect(0, 0, width, height)
                    let peak = 16
                    for (const sample of samples)
                        peak = Math.max(peak, sample[0], sample[1])
                    for (let lane = 0; lane < 2; lane++) {
                        p.fillStyle = lane ? "#a899eccc" : "#c5d6efbb"
                        for (let i = 0; i < samples.length; i++) {
                            const x = width * (49 - samples.length + i) / 48
                            const y = height - 4 - samples[i][lane] / peak * (height - 8)
                            for (let dy = 0; dy < 10 && y + dy < height; dy += 3)
                                p.fillRect(x, y + dy, 2, 1)
                        }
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
                Layout.preferredWidth: Math.min(94, parent.width / 3)
                Layout.fillHeight: true
                radius: 9
                color: "#404958"
                Image {
                    anchors.fill: parent
                    source: player?.artUrl || ""
                    fillMode: Image.PreserveAspectCrop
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
                        enabled: !!player?.canControl && player.shuffle !== Mpris.ShuffleStatus.Unknown
                        onActivated: player.shuffle = player.shuffle === Mpris.ShuffleStatus.On ? Mpris.ShuffleStatus.Off : Mpris.ShuffleStatus.On
                    }
                    MediaButton { source: "media-skip-backward"; enabled: !!player?.canGoPrevious; onActivated: player.Previous() }
                    MediaButton {
                        source: playing ? "media-playback-pause" : "media-playback-start"
                        enabled: playing ? !!player?.canPause : !!player?.canPlay
                        onActivated: playing ? player.Pause() : player.Play()
                    }
                    MediaButton { source: "media-skip-forward"; enabled: !!player?.canGoNext; onActivated: player.Next() }
                    MediaButton {
                        source: "media-playlist-repeat"
                        enabled: !!player?.canControl && player.loopStatus !== Mpris.LoopStatus.Unknown
                        onActivated: player.loopStatus = player.loopStatus === Mpris.LoopStatus.None ? Mpris.LoopStatus.Playlist : Mpris.LoopStatus.None
                    }
                }
            }
        }
    }
    Component {
        id: scheduleCard
        ColumnLayout {
            RowLayout {
                Glyph { source: "view-calendar-day-symbolic" }
                Caption { text: "Следующая пара"; font.bold: true }
            }
            Repeater {
                model: tile.sample.upcoming?.length ? tile.sample.upcoming : [{
                    title: "Занятий нет", time: tile.sample.tasksDue ? "Задачи: " + tile.sample.tasksDue : ""
                }]
                Rectangle {
                    required property int index
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: 5
                    color: index === 0 ? "#334051" : "transparent"
                    Rectangle { width: 3; height: parent.height; radius: 2; color: tile.accent; visible: index === 0 }
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 8
                        Caption { text: (index === 0 ? "" : "Далее: ") + modelData.title; Layout.fillWidth: true; color: index === 0 ? tile.ink : tile.muted }
                        Caption { text: modelData.time; font.pixelSize: 13; color: index === 0 ? tile.ink : tile.muted }
                    }
                }
            }
            TapHandler { onTapped: runner.connectSource("taskfern-extended") }
        }
    }
    Component {
        id: terminalCard
        Item {
            Caption {
                text: "> " + (tile.sample.prompt || "~") + "\n▌"
                color: tile.accent
                font.family: "monospace"
                font.pixelSize: 16
            }
            Caption {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: "   .--.\n  |o_o |\n  |:_/ |\n //   \\\\ \n(|     |)\n/'\\_   _/`\\\n\\___)=(___/"
                font.family: "monospace"
                font.pixelSize: 13
            }
            TapHandler { onTapped: runner.connectSource("konsole") }
        }
    }
}
