import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import org.kde.plasma.plasma5support as Support
import org.kde.plasma.plasmoid

PlasmoidItem {
    id: agenda
    property var tasks: []
    property var lessons: []
    property bool loaded: false
    readonly property string query: "taskfern-extended --agenda"

    Plasmoid.icon: "view-calendar-day"
    toolTipMainText: i18n("Taskfern Agenda")

    compactRepresentation: MouseArea {
        implicitWidth: Kirigami.Units.iconSizes.smallMedium
        implicitHeight: implicitWidth
        onClicked: agenda.expanded = !agenda.expanded
        Kirigami.Icon {
            anchors.fill: parent
            anchors.margins: Kirigami.Units.smallSpacing
            source: "view-calendar-day"
        }
    }

    fullRepresentation: Item {
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20
        Layout.preferredHeight: Kirigami.Units.gridUnit * 15
        Rectangle {
            anchors.fill: parent
            radius: Kirigami.Units.largeSpacing * 2
            color: Qt.rgba(Kirigami.Theme.backgroundColor.r, Kirigami.Theme.backgroundColor.g,
                           Kirigami.Theme.backgroundColor.b, 0.32)
            border.color: Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g,
                                 Kirigami.Theme.textColor.b, 0.18)
        }
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Kirigami.Units.largeSpacing
            Kirigami.Heading {
                text: i18n("Taskfern Agenda")
                level: 2
            }
            ListView {
                id: entries
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: agenda.lessons.concat(agenda.tasks)
                delegate: PlasmaComponents.Label {
                    required property var modelData
                    width: ListView.view.width
                    textFormat: Text.PlainText
                    text: [modelData.time || modelData.date, modelData.title, modelData.room]
                        .filter(value => value).join("  ·  ")
                    elide: Text.ElideRight
                }
                PlasmaComponents.Label {
                    visible: entries.count === 0
                    text: agenda.loaded ? i18n("No lessons or due tasks") : i18n("Agenda unavailable")
                }
            }
            PlasmaComponents.Button {
                text: i18n("Open Taskfern")
                onClicked: runner.connectSource("taskfern-extended")
            }
        }
    }

    Support.DataSource {
        id: runner
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source)
            if (source !== agenda.query)
                return
            try {
                const snapshot = JSON.parse(String(data.stdout))
                agenda.tasks = snapshot.tasks
                agenda.lessons = snapshot.lessons
                agenda.loaded = true
            } catch (error) {
                agenda.loaded = false
            }
        }
    }
    Timer {
        interval: 15000
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: runner.connectSource(agenda.query)
    }
}
