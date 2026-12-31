#!/usr/bin/env python3
"""A real pointer and keyboard, through a compositor nobody sees: what QML gets, as Quickshell gives it.

Needs osmund-wm (headless backend), wlrctl, wtype and grim, and a GPU driver unless OSMUND_SHELL_DISPLAY=direct; skips without them. `--headless`
has no input at all, so nothing else here notices a click that lands in the wrong place.

OSMUND_TEST_SCALE=1.25 runs it on a screen with that scale.
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OSMUND_BIN = os.path.join(REPO_ROOT, "build", "osmund-shell")
SCALE = float(os.environ.get("OSMUND_TEST_SCALE", "1"))
WIDTH, HEIGHT = round(1920 / SCALE), round(1080 / SCALE)  # in points

QML = """import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import QtQuick
ShellRoot { id: root
  property string log: ""
  function note(t) { root.log = root.log + t + ";"; }
  PanelWindow { anchors { top: true; left: true; right: true } implicitHeight: 40; color: "#203040"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
    Item { focus: true; anchors.fill: parent
      Keys.onPressed: e => { root.note("k" + e.key.toString(16) + "/" + (e.modifiers & 0x1e000000).toString(16)); e.accepted = true; } }
    Rectangle { x: 400; y: 5; width: 60; height: 30; color: "#406080"
      MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
        onEntered: root.note("in"); onExited: root.note("out")
        onClicked: m => root.note(({ [Qt.LeftButton]: "L", [Qt.RightButton]: "R", [Qt.MiddleButton]: "M" })[m.button] + Math.round(m.x) + "," + Math.round(m.y))
        onWheel: w => root.note(w.angleDelta.y > 0 ? "up" : "down") } } }
  PanelWindow { id: dock; anchors.bottom: true; implicitWidth: 200; implicitHeight: 40; color: "#203040"; WlrLayershell.namespace: "dock"
    Rectangle { id: tile; x: 40; y: 4; width: 32; height: 32; color: "#406080"; Accessible.role: Accessible.Button; Accessible.name: "Files"
      Text { text: "\\uf011 98%"; font.family: "JetBrains Mono"; font.pixelSize: 11 } }
    PopupWindow { id: tip; visible: false; implicitWidth: 60; implicitHeight: 20; color: "#22c55e"; anchor.window: dock; anchor.rect.x: 26; anchor.rect.y: -26 } }
  PanelWindow { id: ghost; visible: false; color: "transparent"; mask: Region {}
    anchors { top: true; bottom: true; left: true; right: true }
    WlrLayershell.layer: WlrLayer.Overlay; exclusionMode: ExclusionMode.Ignore
    MouseArea { anchors.fill: parent; onClicked: root.note("ghost") } }
  PanelWindow { id: o; property bool open: false; visible: open; color: "transparent"
    anchors { top: true; bottom: true; left: true; right: true }
    WlrLayershell.layer: WlrLayer.Overlay; exclusionMode: ExclusionMode.Ignore
    Rectangle { width: Math.min(640, o.width - 40); height: 100; x: Math.round((o.width - width) / 2); y: Math.round(o.height * 0.4); color: "#c8102e"
      Behavior on x { NumberAnimation { duration: 120 } }
      Behavior on y { NumberAnimation { duration: 120 } }
      Behavior on width { NumberAnimation { duration: 120 } } } }
  function said(it) { return it.Accessible.role === Accessible.Button ? it.Accessible.name : "?"; }
  IpcHandler { target: "t"; function tip(on: bool): void { tip.visible = on; } function tipTo(x: int): void { tip.anchor.rect.x = x; }
    function reads(): string { return [dock.WlrLayershell.namespace, root.said(dock.contentItem.children[0]), tile.opacity, tile.enabled, dock.screen !== null, tip.anchor.rect.x, dock.contentItem.opacity, tile.mapToItem(null, 1, 2).x, tile.mapToItem(null, 1, 2).y, tile.mapFromItem(null, 50, 9).x].join(); }
    function ghost(on: bool): void { ghost.visible = on; }
    function overlay(on: bool): void { o.open = on; }
    function take(): string { const l = root.log; root.log = ""; return l; } } }
"""

STEPS = [
    (["wlrctl", "pointer", "move", "420", "15"], "in;"),
    (["wlrctl", "pointer", "click", "left"], "L20,10;"),
    (["wlrctl", "pointer", "click", "right"], "R20,10;"),
    (["wlrctl", "pointer", "click", "middle"], "M20,10;"),
    (["wlrctl", "pointer", "move", "0", "300"], "out;"),
    (["wtype", "-k", "Escape", "-k", "Return", "-k", "Down", "-k", "Home", "-k", "Tab", "aZ", "-k", "space"],
     "k1000000/0;k1000004/0;k1000015/0;k1000010/0;k1000001/0;k41/0;k5a/0;k20/0;"),
    # Shortcuts are keys like any other. Ctrl+Q once ended the shell
    (["wtype", "-M", "ctrl", "q", "-m", "ctrl"], "k51/4000000;"),
]


def show_overlay(prog, qml, env, on):
    subprocess.run([prog, "-p", qml, "ipc", "call", "t", "overlay", on], env=env, check=True, capture_output=True, timeout=20)


def box(env, colour=(200, 16, 46)):
    """Where that colour is on the screen: left, top, right, bottom."""
    ppm = subprocess.run(["grim", "-t", "ppm", "-"], env=env, check=True, capture_output=True).stdout
    size, px = ppm.split(b"\n", 3)[1], ppm.split(b"\n", 3)[3]
    w, h = map(int, size.split())
    red, rows = bytes(colour), []
    for y in range(0, h):
        row = px[y * w * 3:(y + 1) * w * 3]
        first = row.find(red)
        if first >= 0:
            rows.append((y, first // 3, (row.rfind(red) + 3) // 3))
    return (min(r[1] for r in rows), rows[0][0], max(r[2] for r in rows), rows[-1][0] + 1) if rows else None


def is_sharp(env):
    """Whether the card's left edge goes from see-through to red in one pixel."""
    at = box(env)
    if not at:
        return False
    ppm = subprocess.run(["grim", "-t", "ppm", "-"], env=env, check=True, capture_output=True).stdout
    size, px = ppm.split(b"\n", 3)[1], ppm.split(b"\n", 3)[3]
    i = ((at[1] + at[3]) // 2 * int(size.split()[0]) + at[0]) * 3
    return px[i:i + 3] == bytes((200, 16, 46)) and px[i - 3] < 60


def is_at(got, want):
    """Whether a box of pixels is where these points are, give or take the pixel that rounding may move an edge."""
    return bool(got) and all(abs(g - w * SCALE) <= (0 if SCALE == 1 else 1.5) for g, w in zip(got, want))


def run(prog=OSMUND_BIN):
    missing = [t for t in ("osmund-wm", "wlrctl", "wtype", "grim") if not shutil.which(t)]
    if missing:
        # Where it has to run (CI), a missing tool is a failure, not a pass
        assert not os.environ.get("OSMUND_REQUIRE_INPUT"), f"real input needs {missing}"
        print("SKIP: real input needs", ", ".join(missing))
        return
    with tempfile.TemporaryDirectory(prefix="osi", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        gone = ("HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS")
        env = {k: v for k, v in os.environ.items() if k not in gone}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, XDG_STATE_HOME=tmp, QT_QPA_PLATFORM="wayland")
        qml = os.path.join(tmp, "input.qml")
        with open(qml, "w") as f:
            f.write(QML)
        quiet = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        conf = os.path.join(tmp, "wm.conf")
        with open(conf, "w") as f:
            f.write(f"monitor = , 1920x1080@60, 0x0, {SCALE}\n")
        up = [subprocess.Popen(["osmund-wm", "--backend", "headless", "--config", conf], env=env, **quiet)]

        def take():
            return subprocess.run([prog, "-p", qml, "ipc", "call", "t", "take"], env=env, capture_output=True, text=True, timeout=20)

        def wait_for(want, what):
            got, end = "", time.time() + 10
            while time.time() < end:
                r = take()
                got += r.stdout.strip() if r.returncode == 0 else ""
                if got == want:
                    return
                time.sleep(0.1)
            raise AssertionError(f"{what}: wanted {want!r}, got {got!r}")

        try:
            for _ in range(100):
                if os.path.exists(os.path.join(tmp, "wayland-0")):
                    break
                time.sleep(0.1)
            env["WAYLAND_DISPLAY"] = "wayland-0"
            up.append(subprocess.Popen([prog, "-p", qml], env=env, **quiet))
            for _ in range(200):
                if take().returncode == 0:
                    break
                time.sleep(0.1)
            time.sleep(1.5)  # the first frame maps the bar
            subprocess.run(["wlrctl", "pointer", "move", "-5000", "-5000"], env=env, check=True)
            time.sleep(0.5)
            take()
            for cmd, want in STEPS:
                subprocess.run(cmd, env=env, check=True)
                wait_for(want, " ".join(cmd))
            # A popup opens where its anchor says
            def ipc(*a):
                return subprocess.run([prog, "-p", qml, "ipc", "call", "t", *a], env=env, capture_output=True, text=True, timeout=20).stdout.strip()

            assert ipc("reads") == "dock,Files,1,true,true,26,1,41,6,10", ipc("reads")
            direct = env.get("OSMUND_SHELL_DISPLAY") == "direct"
            left = WIDTH // 2 - 100  # the dock's
            for x in (26, 100):
                want = (left + x, HEIGHT - 66, left + x + 60, HEIGHT - 46)
                ipc("tipTo", str(x))
                ipc("tip", "true")
                end = time.time() + 15
                while not is_at(box(env, (34, 197, 94)), want):
                    assert time.time() < end, f"the popup is at {box(env, (34, 197, 94))}, not {want}"
                    time.sleep(0.1)
                if direct:  # an open popup follows its anchor
                    continue
                ipc("tip", "false")
                while box(env, (34, 197, 94)):
                    assert time.time() < end, "the popup stayed up"
            ipc("tip", "false")
            # A window with an empty mask lets clicks through to what's behind it (not on the GPU path, whose host can't)
            if direct or prog != OSMUND_BIN:
                ipc("ghost", "true")
                time.sleep(1)
                subprocess.run(["wlrctl", "pointer", "move", "-5000", "-5000"], env=env, check=True)
                time.sleep(0.5)
                take()
                subprocess.run(["wlrctl", "pointer", "move", "419", "15"], env=env, check=True)
                subprocess.run(["wlrctl", "pointer", "move", "1", "0"], env=env, check=True)  # Qt hovers from the second move on
                wait_for("in;", "the pointer over what's behind an empty mask")
                subprocess.run(["wlrctl", "pointer", "click", "left"], env=env, check=True)
                wait_for("L20,10;", "a click through an empty mask")
                ipc("ghost", "false")
            # With nothing to do it does nothing. (An icon in the text: icon fonts have once kept it redrawing for ever)
            def cpu_ms():
                f = open(f"/proc/{up[-1].pid}/stat").read().rsplit(")", 1)[1].split()
                return (int(f[11]) + int(f[12])) * 1000 // os.sysconf("SC_CLK_TCK")

            time.sleep(3)
            before = cpu_ms()
            time.sleep(5)
            used = cpu_ms() - before
            assert used < 150, f"{used} ms of CPU in 5 idle seconds"
            # The screen changes its scale while the shell runs: it is drawn anew, not stretched
            if direct:
                show_overlay(prog, qml, env, "true")
                sig = next(d for d in os.listdir(os.path.join(tmp, "hypr")) if d.startswith("osmund_wm"))
                for scale in (2, SCALE):
                    with socket.socket(socket.AF_UNIX) as wm:
                        wm.connect(os.path.join(tmp, "hypr", sig, ".socket.sock"))
                        wm.sendall(f"keyword monitor ,1920x1080@60,0x0,{scale}".encode())
                        assert wm.recv(64) == b"ok"
                    # osmund-wm tells open windows only when they next draw, and new ones at once
                    ipc("tip", "false")
                    ipc("tip", "true")
                    end = time.time() + 15
                    while not is_sharp(env):
                        assert time.time() < end, f"still drawn for the old scale after a change to {scale}"
                        time.sleep(0.2)
                show_overlay(prog, qml, env, "false")
                ipc("tip", "false")
                while box(env):
                    assert time.time() < end + 15, "the overlay stayed up"
            # The last frame of an animation is the one the compositor turns down most easily
            card_w, card_y = min(640, WIDTH - 40), round(HEIGHT * 0.4)
            card_x = round((WIDTH - card_w) / 2)
            card = (card_x, card_y, card_x + card_w, card_y + 100)
            for _ in range(5):
                show_overlay(prog, qml, env, "true")
                end = time.time() + 15
                while not is_at(box(env), card):
                    assert time.time() < end, f"the card stayed at {box(env)}"
                    time.sleep(0.1)
                show_overlay(prog, qml, env, "false")
                while box(env):
                    assert time.time() < end + 15, "the overlay stayed up"
        finally:
            for p in reversed(up):
                p.kill()
                p.wait()
    print(f"PASS: real pointer and keyboard input reaches QML, and animations end where they should ({len(STEPS)} steps, {os.path.basename(prog)}, scale {SCALE:g})")


if __name__ == "__main__":
    run(*sys.argv[1:])
