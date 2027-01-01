#!/usr/bin/env python3
"""Open apps: windows that open and close after the shell is there, as a dock lists them.

Needs osmund-wm and foot; skips without them, unless OSMUND_REQUIRE_INPUT=1.
"""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

# The ways Dock.qml reads the list: itself, by a bare line before a call, and only inside the function called
DOCK = """import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Wayland
ShellRoot { id: root
  function ids() { return ToplevelManager.toplevels.values.map(w => w.appId).sort().join() }
  function windowsOf(id) { return ToplevelManager.toplevels.values.filter(w => w.appId === id) }
  readonly property string direct: ToplevelManager.toplevels.values.map(w => w.appId).sort().join()
  readonly property string bare: { ToplevelManager.toplevels.values.length; return root.ids() }
  readonly property string through: root.ids()
  readonly property var others: { const out = []; for (const w of ToplevelManager.toplevels.values) if (w.appId !== "one") out.push(w.appId); return out }
  PanelWindow { anchors { bottom: true; left: true; right: true } implicitHeight: 40
    Row { Repeater { id: row; model: root.others; Rectangle { required property var modelData; width: 20; height: 20; readonly property int count: { ToplevelManager.toplevels.values.length; return root.windowsOf(modelData).length } } } } }
  IpcHandler { target: "t"; function seen(): string { const counts = []; for (let i = 0; i < row.count; i++) counts.push(row.itemAt(i).modelData + "x" + row.itemAt(i).count); return [root.direct, root.bare, root.through, counts.join(), Hyprland.toplevels.values.length].join("|") } } }"""


def main():
    prog = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2] / "build" / "osmund-shell")
    missing = [t for t in ("osmund-wm", "foot") if not shutil.which(t)]
    if missing:
        if os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
            sys.exit(f"FAIL: not installed: {', '.join(missing)}")
        print(f"SKIP: open apps need {', '.join(missing)}")
        return
    with tempfile.TemporaryDirectory(prefix="osw", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        page = os.path.join(tmp, "shell.qml")
        Path(page).write_text(DOCK)
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, OSMUND_SHELL_DISPLAY="direct")
        up = []

        def until(what, want):
            end = time.time() + 20
            while (got := subprocess.run([prog, "-p", page, "ipc", "call", "t", "seen"], env=env, capture_output=True, text=True).stdout.strip()) != want:
                assert time.time() < end, f"{what}: {got!r}, not {want!r}"
                time.sleep(0.1)

        try:
            with open(os.path.join(tmp, "log"), "w") as log:
                def start(*args):
                    up.append(subprocess.Popen(args, env=env, stdout=log, stderr=log))
                    return up[-1]
                start("osmund-wm", "--backend", "headless", "--width", "800", "--height", "600")
                end = time.time() + 15
                while not ((at := [n for n in os.listdir(tmp) if n.startswith("wayland-") and not n.endswith(".lock")]) and os.path.isdir(os.path.join(tmp, "hypr"))):
                    assert time.time() < end, "osmund-wm didn't start"
                    time.sleep(0.05)
                env.update(WAYLAND_DISPLAY=at[0], HYPRLAND_INSTANCE_SIGNATURE=os.listdir(os.path.join(tmp, "hypr"))[0])
                start(prog, "-p", page)
                until("no window yet", "||||0")
                start("foot", "-a", "one", "sleep", "60")
                until("one opened", "one|one|one||1")
                two = start("foot", "-a", "org.example.Two", "sleep", "60")
                until("another app", "one,org.example.Two|one,org.example.Two|one,org.example.Two|org.example.Twox1|2")
                start("foot", "-a", "org.example.Two", "sleep", "60")
                until("its second window", "one,org.example.Two,org.example.Two|one,org.example.Two,org.example.Two|one,org.example.Two,org.example.Two|org.example.Twox2,org.example.Twox2|3")
                two.terminate()
                until("one closed", "one,org.example.Two|one,org.example.Two|one,org.example.Two|org.example.Twox1|2")
        finally:
            for p in reversed(up):
                p.terminate()
                p.wait()
    print("PASS: windows that open and close later are in the list, each way a dock reads it")


main()
