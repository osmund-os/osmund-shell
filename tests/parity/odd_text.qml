import QtQuick
import Quickshell
ShellRoot { id: root
  property var odd: ["é", "né😀", "😀", "__GLOBAL__Math", "__GLOBAL__é", "__GROUP__999999 font", "__GROUP__x", "__GROUP__0 é", "__NS__é", "__NS__", "__x", "\u0301", "\ud83d", "a\u0000é", "‮עברית", "ﷺ", "👨‍👩‍👧‍👦", "%E9", "&#xe9;", "<b>é", "{é", "[1,é", "\"\\ué\"", "#é", "1é", "2026-é", "é".repeat(5000), "", "\n", "é\né"]
  PanelWindow { implicitWidth: 300; implicitHeight: 200
    Text { id: t; width: 40; elide: Text.ElideRight; font.pixelSize: 14 }
    Text { id: u; width: 40; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideMiddle; textFormat: Text.StyledText }
    TextInput { id: f; width: 40 } }
  function all(s) { let n = 0; const go = (w, g) => { try { g(); n++ } catch (e) { } };
    t.text = s; u.text = s; f.text = s;
    go("m", () => s.charAt(1) + s.charCodeAt(1) + s.codePointAt(1) + s.slice(1, 2) + s.substring(1) + s.substr(-1) + s.at(-1) + s[1]);
    go("i", () => s.indexOf("é", 1) + s.lastIndexOf("é", 1) + s.includes("é") + s.startsWith("é", 1) + s.endsWith("é", 1));
    go("p", () => s.padStart(9, "é") + s.padEnd(9, "é😀") + s.repeat(2).length + s.trim() + s.toUpperCase() + s.toLowerCase() + s.localeCompare("é"));
    go("r", () => s.replace("é", "$&") + s.replaceAll("é", "e") + s.split("") + s.split("é") + s.concat("é") + [...s]);
    go("x", () => s.replace(/[^a-z]/gi, "_") + s.match(/./g) + s.split(/\W/) + s.search(/\s/)); go("X", () => new RegExp(s, "gi").test(s));
    go("j", () => JSON.parse(s)); go("J", () => JSON.parse(JSON.stringify(s))); go("J", () => JSON.parse('"\\u12' + s + '"')); go("n", () => Number(s) + parseInt(s) + parseFloat(s)); go("d", () => new Date(s).getTime() + Date.parse(s));
    go("e", () => encodeURIComponent(s) + encodeURI(s)); go("D", () => decodeURIComponent(s)); go("E", () => escape(s) + unescape(s)); go("q", () => Qt.md5(s) + Qt.btoa(s)); go("a", () => Qt.atob(s)); go("c", () => Qt.color(s)); go("P", () => s.foo + s.length + s.x); go("K", () => { const o = {}; o[s] = s; return Object.keys(o) + o[s] }); go("F", () => s()); go("T", () => typeof s + (s == "é") + (s < "é") + (+s)); return n }
  Component.onCompleted: { const out = []; for (const s of odd) out.push(all(s)); console.log("odd text done", out.join(" ")) } }
