#!/usr/bin/env python3
"""Bars keep the edges of a screen nobody sees: two on one edge add up, and another program's bar counts too.

Needs osmund-wm; skips without it, unless OSMUND_REQUIRE_INPUT=1. Another program's bar needs a compositor that
tells windows about it: Sway does, osmund-wm not yet. That step runs where Sway is installed.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OSMUND_BIN = os.path.join(REPO_ROOT, "build", "osmund-shell")

FIRST = """import Quickshell
import QtQuick
ShellRoot {
  component Bar: PanelWindow { anchors { top: true; left: true; right: true } color: "#204080" }
  Bar { implicitHeight: 30; exclusiveZone: 30 }
  Bar { implicitHeight: 20; exclusiveZone: 20 }
  PanelWindow { id: page; anchors { top: true; bottom: true; left: true; right: true } color: "#101010" }
  IpcHandler { target: "t"; function size(): string { return page.width + "x" + page.height; } } }"""
SECOND = """import Quickshell
import QtQuick
ShellRoot { PanelWindow { anchors { bottom: true; left: true; right: true } implicitHeight: 70; exclusiveZone: 70; color: "#802040" } }"""


def run(prog=OSMUND_BIN):
    found = [c for c in ("osmund-wm", "sway") if shutil.which(c)]
    if "osmund-wm" not in found and os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
        sys.exit("FAIL: osmund-wm not installed")
    if not found:
        print("SKIP: edges need osmund-wm or sway")
    for c in found:
        check(prog, c)


def check(prog, compositor):
    with tempfile.TemporaryDirectory(prefix="ose", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        for name, text in (("first", FIRST), ("second", SECOND)):
            os.mkdir(os.path.join(tmp, name))
            with open(os.path.join(tmp, name, "shell.qml"), "w") as f:
                f.write(text)
        first, second = (os.path.join(tmp, n, "shell.qml") for n in ("first", "second"))
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, OSMUND_SHELL_DISPLAY="direct")
        up = []

        def until(what, want):
            end = time.time() + 15
            while (got := subprocess.run([prog, "-p", first, "ipc", "call", "t", "size"], env=env, capture_output=True, text=True).stdout.strip()) != want:
                assert time.time() < end, f"{what}: {got}, not {want}"
                time.sleep(0.1)

        try:
            with open(os.path.join(tmp, "log"), "w") as log:
                def start(*args):
                    up.append(subprocess.Popen(args, env=env, stdout=log, stderr=log))
                if compositor == "sway":
                    with open(os.path.join(tmp, "sway.conf"), "w") as f:
                        f.write("output HEADLESS-1 mode 800x600\nxwayland disable\n")
                    env.update(WLR_BACKENDS="headless", WLR_LIBINPUT_NO_DEVICES="1", WLR_RENDERER="pixman")
                    start("sway", "-c", os.path.join(tmp, "sway.conf"))
                else:
                    start("osmund-wm", "--backend", "headless", "--width", "800", "--height", "600")
                end = time.time() + 15
                while not (up_at := [n for n in os.listdir(tmp) if n.startswith("wayland-") and not n.endswith(".lock")]):
                    assert time.time() < end, f"{compositor} didn't start"
                    time.sleep(0.05)
                env["WAYLAND_DISPLAY"] = up_at[0]
                start(prog, "-p", first)
                until("under two bars", "800x550")
                if compositor == "sway":
                    start(prog, "-p", second)
                    until("with another program's bar", "800x480")
                    gone = up.pop()
                    gone.terminate()
                    gone.wait(timeout=10)
                    until("when that one is gone", "800x550")
        finally:
            for p in reversed(up):
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
    print(f"PASS: bars on one edge add up{', and another program\'s bar counts too' if compositor == 'sway' else ''} ({compositor})")


if __name__ == "__main__":
    run(*sys.argv[1:2])
