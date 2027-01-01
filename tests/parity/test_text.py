#!/usr/bin/env python3
"""Text fields: the cursor, selection and undo.

  test_text.py [SHELL]     the answers Quickshell gave to text_edit.qml, then real keys and a real mouse
  test_text.py --answers   write text_answers.txt again, with Quickshell

The keys need osmund-wm, wtype and wlrctl; that part is skipped without them, unless OSMUND_REQUIRE_INPUT=1.
"""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANSWERS = HERE / "text_answers.txt"
SCRIPT = HERE / "text_edit.qml"
# Qt gives a script the real letters of a password. Here it gets what is shown.
OURS = {"password": "12 true"}

FIELD = """import QtQuick
import Quickshell
import Quickshell.Wayland
ShellRoot {
  function at(t) { return t.text.replace(/\\n/g, "/") + "|" + t.cursorPosition + "|" + t.selectedText }
  PanelWindow { implicitWidth: 400; implicitHeight: 200; anchors { top: true; left: true } WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
  TextInput { id: f; x: 10; y: 10; width: 300; height: 30; font.pixelSize: 20; focus: true; text: "one two" }
  TextEdit { id: e; x: 10; y: 60; width: 300; height: 100; font.pixelSize: 20 }
  IpcHandler { target: "t"
    function field(): string { return at(f) } function page(): string { return at(e) }
    function x(i: int): int { return Math.round(f.x + f.positionToRectangle(i).x) } function look(): void { e.forceActiveFocus() } } } }"""
CTRL, SHIFT = ["-M", "ctrl"], ["-M", "shift"]
STEPS = [
    (["XY"], "one twoXY|9|"),
    (["-k", "Left", "-k", "Left", "-k", "BackSpace"], "one twXY|6|"),
    (["é😀"], "one twé😀XY|9|"),
    (["-k", "BackSpace", "-k", "Delete"], "one twéY|7|"),
    (["-k", "Home", "-k", "Delete"], "ne twéY|0|"),
    ([*SHIFT, "-k", "End", "-m", "shift"], "ne twéY|7|ne twéY"),
    (["-k", "Left", *CTRL, "-k", "Right", "-m", "ctrl"], "ne twéY|3|"),
    ([*SHIFT, "-k", "Right", "-k", "Right", "-m", "shift", "+"], "ne +éY|4|"),
    ([*CTRL, "z", "-m", "ctrl"], "ne twéY|5|tw"),
    ([*CTRL, "a", "-m", "ctrl", "q"], "q|1|"),
    (["-k", "Return"], "q|1|"),
]


def clean_env(tmp):
    return {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")} | {
        "HOME": tmp, "XDG_RUNTIME_DIR": tmp, "XDG_CONFIG_HOME": tmp, "XDG_CACHE_HOME": tmp}


def ask(args, **more):
    with tempfile.TemporaryDirectory(prefix="ost", dir="/tmp") as tmp:
        r = subprocess.run(args, env=clean_env(tmp) | more, capture_output=True, text=True, timeout=30)
    lines = [l.split("RESULT ", 1)[1].replace("\x1b[0m", "") for l in (r.stdout + r.stderr).split("\n") if "RESULT " in l]
    assert lines, r.stdout[-500:] + r.stderr[-500:]
    return lines


def keys(prog):
    missing = [t for t in ("osmund-wm", "wtype", "wlrctl") if not shutil.which(t)]
    if missing:
        if os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
            sys.exit(f"FAIL: not installed: {', '.join(missing)}")
        print(f"SKIP: real keys need {', '.join(missing)}")
        return
    with tempfile.TemporaryDirectory(prefix="ost", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        page = os.path.join(tmp, "shell.qml")
        Path(page).write_text(FIELD)
        env, up = clean_env(tmp) | {"OSMUND_SHELL_DISPLAY": "direct"}, []

        def call(*what):
            return subprocess.run([prog, "-p", page, "ipc", "call", "t", *what], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout.rstrip("\n")

        def until(what, want):
            end = time.time() + 15
            while (got := call(what)) != want:
                assert time.time() < end, f"{done}: {got!r}, not {want!r}\n" + Path(tmp, "log").read_text()[-700:]
                time.sleep(0.05)

        def mouse(*what):
            subprocess.run(["wlrctl", "pointer", *map(str, what)], env=env, check=True)

        try:
            with open(os.path.join(tmp, "log"), "w") as log:
                up.append(subprocess.Popen(["osmund-wm", "--backend", "headless", "--width", "800", "--height", "600"], env=env, stdout=log, stderr=log))
                end = time.time() + 15
                while not (at := [n for n in os.listdir(tmp) if n.startswith("wayland-") and not n.endswith(".lock")]):
                    assert time.time() < end, "osmund-wm didn't start"
                    time.sleep(0.05)
                env["WAYLAND_DISPLAY"] = at[0]
                up.append(subprocess.Popen([prog, "-p", page], env=env, stdout=log, stderr=log))
                done = "start"
                until("field", "one two|7|")
                time.sleep(0.5)
                for done, want in STEPS:
                    subprocess.run(["wtype", *done], env=env, check=True, timeout=20)
                    until("field", want)
                # A click puts the cursor between the letters it is nearest to, a second one takes the word
                done = "click"
                subprocess.run(["wtype", *CTRL, "a", "-m", "ctrl", "one two three"], env=env, check=True, timeout=20)
                until("field", "one two three|13|")
                mouse("move", -2000, -2000)
                mouse("move", int(call("x", "5")) + 1, 25)
                mouse("click", "left")
                until("field", "one two three|5|")
                mouse("click", "left")
                until("field", "one two three|7|two")
                done = "lines"
                call("look")
                subprocess.run(["wtype", "ab", "-k", "Return", "cde", "-k", "Up", "X", "-k", "Down", "-k", "Home", "Y"], env=env, check=True, timeout=20)
                until("page", "abX/Ycde|5|")
        finally:
            for p in reversed(up):
                p.terminate()
                p.wait()
    print(f"PASS: {len(STEPS) + 3} steps with real keys and a real mouse in text fields")


def main():
    if "--answers" in sys.argv:
        ANSWERS.write_text("\n".join(ask(["quickshell", "-p", str(SCRIPT)], QT_QPA_PLATFORM="offscreen")) + "\n")
        return
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    prog = os.path.abspath(args[0]) if args else str(HERE.parents[1] / "build" / "osmund-shell")
    want, got = (dict(l.split(" ", 1) if " " in l else (l, "") for l in lines) for lines in (ANSWERS.read_text().splitlines(), ask([prog, "--headless", "-p", str(SCRIPT)])))
    wrong = [f"{k}: {got.get(k)!r}, not {OURS.get(k, want[k])!r}" for k in want if got.get(k) != OURS.get(k, want[k])]
    assert not wrong, "\n".join(wrong)
    print(f"PASS: {len(want)} answers about text fields, as Quickshell gives them")
    keys(prog)


main()
