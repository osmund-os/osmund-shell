import Quickshell
import QtQuick
import QtQuick.Layouts
ShellRoot { PanelWindow { id: bar; anchors { top: true; left: true; right: true } implicitHeight: 600; color: "#040b1c"
 component B: Rectangle { implicitWidth: 40; implicitHeight: 20; color: "#c8102e" }
 // 1 two fills, unequal prefs, plenty of room / 2 pref over the share / 3 not enough room
 RowLayout { id: r1; width: 300; spacing: 10; B { id: a1; Layout.fillWidth: true } B { id: a2; implicitWidth: 100; Layout.fillWidth: true } }
 RowLayout { id: r2; y: 30; width: 300; spacing: 10; B { id: b1; Layout.fillWidth: true } B { id: b2; implicitWidth: 200; Layout.fillWidth: true } B { id: b3 } }
 RowLayout { id: r3; y: 60; width: 150; spacing: 10; B { id: c1; Layout.fillWidth: true } B { id: c2; implicitWidth: 200; Layout.fillWidth: true } B { id: c3 } }
 RowLayout { id: r4; y: 90; width: 300; height: 40; spacing: 10; B { id: d1 } B { id: d2; Layout.alignment: Qt.AlignRight | Qt.AlignTop } B { id: d3; Layout.fillHeight: true } }
 RowLayout { id: r5; y: 140; width: 60; spacing: 10; B { id: e1 } B { id: e2 } }
 ColumnLayout { id: k1; y: 180; width: 200; height: 120; spacing: 6; B { id: f1 } B { id: f2; Layout.topMargin: 5; Layout.leftMargin: 7 } }
 ColumnLayout { id: k2; x: 210; y: 180; width: 200; height: 160; spacing: 6; RowLayout { id: g1; B { id: g2 } B { id: g3; Layout.fillWidth: true } } B { id: g4; Layout.fillHeight: true; Layout.fillWidth: true } RowLayout { id: g5; B {} } ColumnLayout { id: g6; Layout.fillWidth: true; B { id: g7 } } }
 RowLayout { id: k3; y: 350; width: 300; ColumnLayout { id: h1; B { id: h2 } } B { id: h3; Layout.fillWidth: true } ColumnLayout { id: h4; Layout.fillWidth: true; B { id: h5 } } }
 GridLayout { id: gr; y: 400; width: 300; columns: 2; columnSpacing: 8; rowSpacing: 4; B { id: i1 } B { id: i2; Layout.fillWidth: true } B { id: i3; implicitWidth: 60; implicitHeight: 30 } B { id: i4 } }
 GridLayout { id: gs; y: 470; width: 300; columns: 2; B { id: j1; Layout.fillWidth: true } B { id: j2; Layout.fillWidth: true; implicitWidth: 90 } B { id: j3; Layout.fillWidth: true } }
 Flow { id: fl; y: 530; width: 100; spacing: 5; B { id: l1 } B { id: l2 } B { id: l3 } }
 Row { id: ro; x: 350; y: 10; height: 40; spacing: 4; B { id: m1 } B { id: m2; anchors.verticalCenter: parent.verticalCenter } B { id: m3; width: 11 } }
 Column { id: co; x: 350; y: 60; width: 90; spacing: 4; B { id: n1 } B { id: n2; anchors.right: parent.right } B { id: n3; x: 9 } }
 RowLayout { id: w1; x: 0; y: 560; width: 200; spacing: 8; B { id: o1; Layout.minimumWidth: 30; Layout.fillWidth: true; Layout.maximumWidth: 50 } B { id: o2; Layout.fillWidth: true } B { id: o3; Layout.preferredWidth: 20; Layout.margins: 3 } }
 RowLayout { id: w2; x: 210; y: 560; spacing: 8; B { visible: false } B { id: p1 } Item { id: p2; implicitWidth: 0 } B { id: p3 } }
 Item { id: q0; x: 300; y: 400; width: 100; height: 60; B { id: q1; anchors { fill: parent; margins: 14; topMargin: 0 } } }
 Timer { interval: 700; running: true; onTriggered: {
  const s = (n, o) => console.log("G " + n + " " + [o.x, o.y, o.width, o.height, o.implicitWidth, o.implicitHeight].map(v => Math.round(v)).join(" "));
  s("r1",r1); s("a1",a1); s("a2",a2); s("r2",r2); s("b1",b1); s("b2",b2); s("b3",b3); s("r3",r3); s("c1",c1); s("c2",c2); s("c3",c3); s("r4",r4); s("d1",d1); s("d2",d2); s("d3",d3); s("r5",r5); s("e1",e1); s("e2",e2);
  s("k1",k1); s("f1",f1); s("f2",f2); s("k2",k2); s("g1",g1); s("g2",g2); s("g3",g3); s("g4",g4); s("g5",g5); s("g6",g6); s("g7",g7); s("k3",k3); s("h1",h1); s("h2",h2); s("h3",h3); s("h4",h4); s("h5",h5);
  s("gr",gr); s("i1",i1); s("i2",i2); s("i3",i3); s("i4",i4); s("gs",gs); s("j1",j1); s("j2",j2); s("j3",j3); s("fl",fl); s("l1",l1); s("l2",l2); s("l3",l3); s("ro",ro); s("m1",m1); s("m2",m2); s("m3",m3); s("co",co); s("n1",n1); s("n2",n2); s("n3",n3);
  s("w1",w1); s("o1",o1); s("o2",o2); s("o3",o3); s("w2",w2); s("p1",p1); s("p2",p2); s("p3",p3); s("q1",q1);
 } }
} }
