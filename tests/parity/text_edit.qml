// The same calls on a text field here and in Quickshell. One line for each; test_text.py compares them.
import QtQuick
import Quickshell
ShellRoot { id: root
  property var heard: []
  FloatingWindow { implicitWidth: 400; implicitHeight: 300; visible: true
    TextInput { id: f; width: 300; height: 30; font.pixelSize: 16; text: "José 😀 Smith"; onCursorPositionChanged: root.heard.push("c" + cursorPosition); onSelectedTextChanged: root.heard.push("s" + selectedText) }
    TextEdit { id: e; y: 40; width: 160; font.pixelSize: 16; wrapMode: TextEdit.Wrap; text: "one two three four five six seven eight\nlast" }
    TextInput { id: p; y: 200; width: 100; echoMode: TextInput.Password; text: "sécret" }
    TextInput { id: m; y: 230; width: 100; maximumLength: 5; text: "abc" } }
  function at(t) { return [t.text, t.cursorPosition, t.selectionStart, t.selectionEnd, t.selectedText].join("|") }
  function say(n, v) { console.log("RESULT " + n + " " + v) }
  function near(t, i) { const r = t.positionToRectangle(i); return t.positionAt(r.x + 0.5, r.y + r.height / 2) }
  Timer { interval: 300; running: true; onTriggered: {
    root.say("start", root.at(f)); root.say("page", root.at(e))
    f.cursorPosition = 2; root.say("moved", root.at(f))
    f.insert(2, "xy"); root.say("insert-at-cursor", root.at(f)); f.insert(0, "A"); root.say("insert-before", root.at(f)); f.insert(f.length, "Z"); root.say("insert-after", root.at(f))
    f.remove(0, 1); root.say("remove-before", root.at(f)); f.remove(2, 4); root.say("remove", root.at(f)); root.say("steady", root.heard.join(" "))
    f.select(1, 4); root.say("select", root.at(f)); f.select(4, 1); root.say("select-back", root.at(f)); f.deselect(); root.say("deselect", root.at(f))
    f.selectAll(); root.say("all", root.at(f)); f.cursorPosition = 9; f.selectWord(); root.say("word", root.at(f))
    f.cursorPosition = 1; f.moveCursorSelection(3); root.say("drag", root.at(f)); f.cursorPosition = 9; f.moveCursorSelection(2, TextInput.SelectWords); root.say("drag-words", root.at(f))
    root.say("part", f.getText(0, 4) + "|" + f.getText(5, 7)); root.say("length", f.length + " " + e.length + " " + e.lineCount)
    f.text = "abc"; root.say("given", root.at(f) + "|" + f.canUndo); f.insert(3, "d"); f.undo(); root.say("undone", f.text + f.canRedo); f.redo(); root.say("redone", f.text)
    e.cursorPosition = 5; root.say("page-moved", root.at(e)); e.insert(0, "zero "); root.say("page-insert", root.at(e))
    p.selectAll(); root.say("password", p.selectedText.length + p.displayText.length + " " + (p.selectedText.indexOf("s") < 0))
    m.insert(1, "12345"); root.say("limit", root.at(m))
    let all = true; for (let i = 0; i <= 4; i++) if (root.near(f, i) !== i) all = false; root.say("there-and-back", all)
    const rows = []; for (let i = 0; i < e.length; i += 6) rows.push(root.near(e, i) === i); root.say("on-a-page", rows.join())
    const a = e.positionToRectangle(0), b = e.positionToRectangle(e.length); root.say("lines-down", b.y > a.y && a.height > 10 && a.x === 0)
    f.cursorPosition = 0; root.say("caret", f.cursorRectangle.x + " " + (f.cursorRectangle.height > 10)); f.cursorPosition = 3; root.say("caret-moved", f.cursorRectangle.x > 5)
    root.say("right-to-left", f.isRightToLeft(0, 2)); root.say("beyond", f.positionAt(9999, 5) + " " + f.positionAt(-5, 5)); f.clear(); root.say("cleared", root.at(f));
    Qt.quit() } }
}
