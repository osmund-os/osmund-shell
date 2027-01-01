#!/usr/bin/env python3
"""A screen of which part stops working while the shell runs: the window takes the good part's size, sharp at any
scale, and the whole screen again once it is whole.

Needs osmund-wm (from its PR #29 on) and grim; skips without them, unless OSMUND_REQUIRE_INPUT=1.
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
WIDE, HIGH, DEAD = 1920, 1200, 301  # the dead strip is in points, the screen in pixels

# A red bar at the right edge and a one point line beside it: neither may be cut off or blurred
PAGE = """import Quickshell
import QtQuick
ShellRoot {
  PanelWindow { id: page; anchors { top: true; bottom: true; left: true; right: true } color: "#000000"
    Rectangle { anchors { top: parent.top; bottom: parent.bottom; right: parent.right } width: 20; color: "#ff0000" }
    Rectangle { x: 40; y: 40; width: 40; height: 40; color: "#ffffff" } }
  IpcHandler { target: "t"; function size(): string { return page.width + "x" + page.height + " " + Quickshell.screens[0].width; } } }"""


def run(prog=OSMUND_BIN):
    missing = [t for t in ("osmund-wm", "grim") if not shutil.which(t)]
    if missing:
        if os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
            sys.exit(f"FAIL: not installed: {', '.join(missing)}")
        print(f"SKIP: the good part of a screen needs {', '.join(missing)}")
        return
    for scale in ("1", "1.25", "3"):
        check(prog, scale)


def check(prog, scale):
    with tempfile.TemporaryDirectory(prefix="osg", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        page = os.path.join(tmp, "shell.qml")
        with open(page, "w") as f:
            f.write(PAGE)
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, OSMUND_SHELL_DISPLAY="direct")
        up = []

        def wait(what, test):
            end = time.time() + 15
            while not (got := test()):
                assert time.time() < end, f"scale {scale}: {what}"
                time.sleep(0.1)
            return got

        def tell(words):
            at = [os.path.join(d, ".socket.sock") for d, _, names in os.walk(tmp) if ".socket.sock" in names]
            with socket.socket(socket.AF_UNIX) as s:
                s.connect(at[0])
                s.sendall(words.encode())
                assert s.recv(200).decode().strip() == "ok", words

        def picture():
            ppm = subprocess.run(["grim", "-t", "ppm", "-"], env=env, check=True, capture_output=True).stdout
            _, size, _, px = ppm.split(b"\n", 3)
            w, h = map(int, size.split())
            return w, h, px

        def fits(about):
            """The window is as wide as what is left of the screen, and drawn in its pixels."""
            w, h, px = picture()
            if abs(w - about) > float(scale):
                return None
            points = w / float(scale)
            said = subprocess.run([prog, "-p", page, "ipc", "call", "t", "size"], env=env, capture_output=True, text=True).stdout.split()
            if len(said) != 2 or abs(int(said[0].split("x")[0]) - points) > 1 or abs(int(said[1]) - points) > 1:
                return None
            row = [px[(h // 2 * w + x) * 3:(h // 2 * w + x) * 3 + 3] for x in range(w)]
            red = [x for x in range(w) if row[x] == b"\xff\x00\x00"]
            mixed = [x for x in range(w) if row[x] not in (b"\xff\x00\x00", b"\x00\x00\x00")]
            bar = round(20 * float(scale))
            if not red or mixed or abs(len(red) - bar) > 1 or red[-1] - red[0] + 1 != len(red):
                return None
            return red[-1] + 1 == w and said

        try:
            with open(os.path.join(tmp, "log"), "w") as log:
                up.append(subprocess.Popen(["osmund-wm", "--backend", "headless", "--width", str(WIDE), "--height", str(HIGH), "--scale", scale], env=env, stdout=log, stderr=log))
                env["WAYLAND_DISPLAY"] = wait("osmund-wm didn't start", lambda: [n for n in os.listdir(tmp) if n.startswith("wayland-") and not n.endswith(".lock")])[0]
                up.append(subprocess.Popen([prog, "-p", page], env=env, stdout=log, stderr=log))
                wait("the whole screen", lambda: fits(WIDE))
                tell(f"dispatch safearea HEADLESS-1 0 0 {DEAD} 0")
                part = wait("the good part", lambda: fits(WIDE - DEAD * float(scale)))
                tell("dispatch safearea_clear HEADLESS-1")
                wait("the whole screen again", lambda: fits(WIDE))
                print(f"OK: scale {scale}, good part {part[0]}")
        finally:
            for p in reversed(up):
                p.terminate()
                p.wait()


if __name__ == "__main__":
    run()
