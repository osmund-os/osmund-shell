import Quickshell
import QtQuick
PanelWindow { id: w; anchors { top: true; left: true } implicitWidth: 470; implicitHeight: 900
  property var fams: ["Inter","JetBrains Mono"]
  property var sizes: [9,10,11,12,13,14,16,18,20,24,32]
  property var wts: [400,500,600,700]
  property var strs: ["Privacy & security","\uf489","AV To. Tailscale 100%","Search apps, windows, files, settings…"]
  Item { id: host; visible: true }
  Component { id: c; Text { property string tag } }
  Column { id: col
    Repeater { model: w.fams.length * w.sizes.length * w.wts.length * w.strs.length
      Text { required property int index
        readonly property int f: index % 2
        readonly property int s: Math.floor(index/2) % 11
        readonly property int g: Math.floor(index/22) % 4
        readonly property int t: Math.floor(index/88)
        text: w.strs[t]; font.family: w.fams[f]; font.pixelSize: w.sizes[s]; font.weight: w.wts[g]
        Component.onCompleted: tm.start()
      } } }
  Timer { id: tm; interval: 600; onTriggered: { for (let i = 0; i < col.children.length; i++) { const k = col.children[i]; if (k.text === undefined || k.f === undefined) continue; console.log("G", [w.fams[k.f].slice(0,3), w.sizes[k.s], w.wts[k.g], k.t].join("_"), 0, 0, 0, 0, Math.ceil(k.implicitWidth-0.001), Math.round(k.implicitHeight)); } } }
}
