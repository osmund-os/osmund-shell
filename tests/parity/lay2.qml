import Quickshell
import QtQuick
import QtQuick.Layouts
ShellRoot { PanelWindow { id: bar; anchors { top: true; left: true; right: true } implicitHeight: 700; color: "#040b1c"
 component B: Rectangle { implicitWidth: 40; implicitHeight: 20; color: "#c8102e" }
 RowLayout { width: 300; spacing: 0; Item { id: a1; Layout.fillWidth: true } B { id: a2; Layout.fillWidth: true } }
 RowLayout { y: 30; width: 300; spacing: 0; Item { id: b1; Layout.fillWidth: true } Item { id: b2; Layout.fillWidth: true } B {} }
 ColumnLayout { y: 60; width: 50; height: 200; spacing: 0; B { id: c1; implicitHeight: 10 } B { id: c2; implicitHeight: 90 } }
 ColumnLayout { x: 60; y: 60; width: 50; height: 200; spacing: 0; B { id: d1; implicitHeight: 40 } B { id: d2; implicitHeight: 40; Layout.margins: 10 } }
 RowLayout { y: 270; width: 300; B { id: e0 } ColumnLayout { id: e1; Layout.fillWidth: true; B { id: e2 } B { id: e3; Layout.fillWidth: true } } B { id: e4 } }
 RowLayout { y: 330; width: 300; B { id: f0; Layout.fillWidth: true } ColumnLayout { id: f1; B { id: f2 } B { id: f3; Layout.fillWidth: true } } }
 RowLayout { y: 380; width: 300; RowLayout { id: g1; Layout.fillWidth: true; B { id: g2 } B { id: g3; Layout.fillWidth: true; Layout.maximumWidth: 70 } } B { id: g4 } }
 ColumnLayout { y: 410; width: 300; RowLayout { id: h1; Layout.alignment: Qt.AlignHCenter; B { id: h2 } } B { id: h3; Layout.alignment: Qt.AlignRight } B { id: h4; Layout.preferredWidth: 90; Layout.preferredHeight: 8 } B { id: h5; width: 77; height: 9 } Rectangle { id: h6; width: 33; height: 12 } }
 RowLayout { id: i0; y: 540; width: 300; Rectangle { id: i1; width: 25; height: 9 } B { id: i2; Layout.minimumWidth: 60 } B { id: i3; Layout.maximumWidth: 15 } B { id: i4; Layout.fillWidth: true; visible: false } }
 RowLayout { y: 570; width: 100; spacing: 0; B { id: j1; implicitWidth: 80; Layout.fillWidth: true; Layout.minimumWidth: 50 } B { id: j2; implicitWidth: 60; Layout.fillWidth: true } }
 GridLayout { id: k0; y: 600; columns: 3; rowSpacing: 2; columnSpacing: 3; B { id: k1 } B { id: k2; implicitWidth: 10 } B { id: k3 } B { id: k4; implicitWidth: 60; implicitHeight: 5 } B { id: k5 } }
 Item { x: 320; width: 100; height: 100; ColumnLayout { id: l0; anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 } B { id: l1; Layout.fillWidth: true } Flow { id: l2; Layout.fillWidth: true; spacing: 4; B {} B {} B {} } B { id: l3 } } }
 Item { x: 320; y: 200; width: 100; height: 100; ColumnLayout { id: m0; anchors.fill: parent; Flickable { id: m1; Layout.fillWidth: true; Layout.fillHeight: true; contentHeight: m2.implicitHeight; ColumnLayout { id: m2; width: parent.width; B { id: m3; Layout.fillWidth: true } B { id: m4 } } } B { id: m5 } } }
 Item { x: 320; y: 320; width: 100; height: 60; Loader { id: n0; anchors.left: parent.left; anchors.right: parent.right; sourceComponent: Component { B { id: n1; implicitHeight: 33 } } } }
 Item { x: 320; y: 400; width: 100; height: 60; Loader { id: o0; sourceComponent: Component { B {} } } }
 ListView { id: p0; x: 320; y: 480; width: 100; height: 100; spacing: 3; model: 3; delegate: B { required property int index; objectName: "x"; width: ListView.view.width } }
 Timer { interval: 700; running: true; onTriggered: {
  const s = (n, o) => console.log("G " + n + " " + [o.x, o.y, o.width, o.height, o.implicitWidth, o.implicitHeight].map(v => Math.round(v)).join(" "));
  s("a1",a1); s("a2",a2); s("b1",b1); s("b2",b2); s("c1",c1); s("c2",c2); s("d1",d1); s("d2",d2); s("e0",e0); s("e1",e1); s("e2",e2); s("e3",e3); s("e4",e4); s("f0",f0); s("f1",f1); s("f2",f2); s("f3",f3); s("g1",g1); s("g2",g2); s("g3",g3); s("g4",g4);
  s("h1",h1); s("h2",h2); s("h3",h3); s("h4",h4); s("h5",h5); s("h6",h6); s("i0",i0); s("i1",i1); s("i2",i2); s("i3",i3); s("j1",j1); s("j2",j2); s("k0",k0); s("k1",k1); s("k2",k2); s("k3",k3); s("k4",k4); s("k5",k5);
  s("l0",l0); s("l1",l1); s("l2",l2); s("l3",l3); s("m0",m0); s("m1",m1); s("m2",m2); s("m3",m3); s("m4",m4); s("m5",m5); s("n0",n0); s("n1",n0.item); s("o0",o0); console.log("G p0h " + Math.round(p0.contentHeight) + " 0 0 0 0 0");
 } }
} }
