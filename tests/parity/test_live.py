#!/usr/bin/env python3
"""A live picture (`frame:///path`) on a screen nobody sees: right pixels, under a button, moved, mirrored, hidden, its file taken away.

Needs osmund-wm and grim; skips without them, unless OSMUND_REQUIRE_INPUT=1.
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OSMUND_BIN = os.path.join(REPO_ROOT, "build", "osmund-shell")
W, H = 320, 240
RED, BLUE, YELLOW, DARK = (255, 0, 0), (0, 0, 255), (255, 255, 0), (16, 16, 16)

QML = """import Quickshell
import QtQuick
ShellRoot { id: root; property bool on: true; property real top: 20; property bool turn: false; property bool tall: false
  PanelWindow { anchors { top: true; bottom: true; left: true; right: true } color: "#101010"
    Image { id: cam; y: root.top; width: 180; height: 240; visible: root.on; fillMode: Image.PreserveAspectCrop; mirror: root.turn; source: "frame://FILE" }
    Rectangle { x: 80; y: root.top + 200; width: 20; height: 20; color: "#ffff00" } }
  PanelWindow { anchors { top: true; right: true } implicitWidth: 40; implicitHeight: root.tall ? 300 : 100; exclusiveZone: -1; color: "#00ff00" }
  IpcHandler { target: "t"; function tall(on: bool): void { root.tall = on; } function show(on: bool): void { root.on = on; } function mirror(on: bool): void { root.turn = on; }
    function move(y: int): void { root.top = y; } function info(): string { return cam.stale + " " + cam.pixelWidth + "x" + cam.pixelHeight; } } }"""


class Camera:
    """Writes the same picture, red on its left half and blue on its right, 30 times a second."""

    def __init__(self, path):
        self.path, self.on = path, True
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        row = bytes((0, 0, 255, 0)) * (W // 2) + bytes((255, 0, 0, 0)) * (W // 2)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        os.ftruncate(fd, 64 + 4 * len(row) * H)
        n = int(time.time() * 1000)
        while self.on:
            n += 1
            at = 64 + (n % 4) * len(row) * H
            os.pwrite(fd, row * H, at)
            os.pwrite(fd, struct.pack("<8sIIIIQI28x", b"OSFRAME1", W, H, W * 4, 0, n, at), 0)
            time.sleep(1 / 30)
        os.close(fd)

    def stop(self):
        self.on = False
        self.thread.join()


def run(prog=OSMUND_BIN):
    missing = [t for t in ("osmund-wm", "grim") if not shutil.which(t)]
    if missing:
        if os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
            sys.exit(f"FAIL: {', '.join(missing)} not installed")
        print(f"SKIP: live pictures need {', '.join(missing)}")
        return
    with tempfile.TemporaryDirectory(prefix="osl", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        frames, qml = os.path.join(tmp, "cam.frame"), os.path.join(tmp, "shell.qml")
        with open(qml, "w") as f:
            f.write(QML.replace("FILE", frames))
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, OSMUND_SHELL_DISPLAY="direct")
        up, camera = [], None

        def ipc(*args):
            return subprocess.run([prog, "-p", qml, "ipc", "call", "t", *args], env=env, capture_output=True, text=True).stdout.strip()

        def colours(top):
            ppm = subprocess.run(["grim", "-t", "ppm", "-"], env=env, check=True, capture_output=True).stdout
            _, size, _, pixels = ppm.split(b"\n", 3)
            wide = int(size.split()[0])
            return [tuple(pixels[(y * wide + x) * 3:(y * wide + x) * 3 + 3]) for x, y in ((40, top + 20), (140, top + 20), (90, top + 210), (40, top + 250))]

        def side():
            ppm = subprocess.run(["grim", "-t", "ppm", "-"], env=env, check=True, capture_output=True).stdout
            _, size, _, pixels = ppm.split(b"\n", 3)
            wide = int(size.split()[0])
            return [tuple(pixels[(y * wide + wide - 20) * 3:(y * wide + wide - 20) * 3 + 3]) == (0, 255, 0) for y in (50, 150, 290, 310)]

        def until(what, get, want):
            end = time.time() + 15
            while (got := get()) != want:
                assert time.time() < end, f"{what}: {got}, not {want}"
                time.sleep(0.1)

        try:
            with open(os.path.join(tmp, "log"), "w") as log:
                up.append(subprocess.Popen(["osmund-wm", "--backend", "headless", "--width", "800", "--height", "600"], env=env, stdout=log, stderr=log))
                end = time.time() + 15
                while not os.path.exists(os.path.join(tmp, "wayland-0")):
                    assert time.time() < end, "osmund-wm didn't start"
                    time.sleep(0.05)
                env["WAYLAND_DISPLAY"] = "wayland-0"
                up.append(subprocess.Popen([prog, "-p", qml], env=env, stdout=log, stderr=log))
            nothing = [DARK, DARK, YELLOW, DARK]
            shown = [RED, BLUE, YELLOW, DARK]
            until("before the camera runs", lambda: colours(20), nothing)
            until("no picture yet", lambda: ipc("info"), "true 180x240")
            # A window that asks for more room is drawn into all of it, though the room comes later
            until("the low window", side, [True, False, False, False])
            ipc("tall", "true")
            until("the window made higher", side, [True, True, True, False])
            ipc("tall", "false")
            until("and low again", side, [True, False, False, False])
            camera = Camera(frames)
            until("the picture, with the button on it", lambda: colours(20), shown)
            until("a picture came", lambda: ipc("info"), "false 180x240")
            ipc("move", "80")
            until("moved", lambda: colours(80), shown)
            ipc("mirror", "true")
            until("mirrored", lambda: colours(80), [BLUE, RED, YELLOW, DARK])
            ipc("mirror", "false")
            until("not mirrored any more", lambda: colours(80), shown)
            ipc("show", "false")
            until("hidden", lambda: colours(80), nothing)
            ipc("show", "true")
            until("shown again", lambda: colours(80), shown)
            camera.stop()
            os.unlink(frames)
            until("its file is gone", lambda: ipc("info"), "true 180x240")
            until("nothing in its place", lambda: colours(80), nothing)
            camera = Camera(frames)
            until("a new file", lambda: colours(80), shown)
            camera.stop()
            fd = os.open(frames, os.O_RDWR)
            os.pwrite(fd, bytes(8), 24)
            os.close(fd)
            until("the camera is shut", lambda: colours(80), nothing)
            assert all(p.poll() is None for p in up), "the shell or the compositor stopped: " + open(os.path.join(tmp, "log")).read()[-2000:]
        finally:
            if camera:
                camera.stop()
            for p in reversed(up):
                p.kill()
                p.wait()
    print("PASS: a live picture shows below the window, follows its item and goes with its file")


if __name__ == "__main__":
    run()
