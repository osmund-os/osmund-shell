import Quickshell
import QtQuick
import QtQuick.Layouts
PanelWindow { id: w; anchors { top: true; left: true } implicitWidth: 470; implicitHeight: 500; color: "#112"
  ColumnLayout { id: col; anchors.fill: parent; spacing: 0
    RowLayout { id: top; Layout.fillWidth: true; Layout.fillHeight: false; Layout.preferredHeight: 60; Rectangle { id: t1; implicitWidth: 20; implicitHeight: 20 } }
    Item { id: mid; Layout.fillWidth: true; Layout.fillHeight: true }
    Rectangle { id: line; Layout.fillWidth: true; implicitHeight: 1; color: "red" }
    RowLayout { id: foot
      Layout.fillWidth: true; Layout.fillHeight: false; Layout.preferredHeight: 34; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 16
      Repeater { id: rep; model: [["a","move"],["Menu","options"]]
        delegate: Row { required property var modelData; spacing: 5
          Rectangle { width: Math.max(18, k.implicitWidth + 8); height: 18; Text { id: k; anchors.centerIn: parent; text: modelData[0]; font.family: "Inter"; font.pixelSize: 11 } }
          Text { text: modelData[1]; font.family: "Inter"; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter } } }
      Item { id: fill; Layout.fillWidth: true } } }
  function g(n, i) { console.log("G", n, Math.round(i.x), Math.round(i.y), Math.round(i.width), Math.round(i.height), Math.ceil(i.implicitWidth-0.01), Math.ceil(i.implicitHeight-0.01)) }
  Timer { interval: 700; running: true; onTriggered: { g("top", top); g("t1", t1); g("mid", mid); g("line", line); g("foot", foot); g("r0", rep.itemAt(0)); g("r1", rep.itemAt(1)); g("r0a", rep.itemAt(0).children[0]); g("r0b", rep.itemAt(0).children[1]); g("fill", fill) } }
}
