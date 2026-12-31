#!/usr/bin/env python3
"""IPC: every shell keeps its own socket, and `ipc` answers what Quickshell 0.3.2's `qs` answers.

The expected values were recorded from /usr/bin/quickshell 0.3.2; when it is installed they are checked against it again.
"""

import os
import shutil
import signal
import subprocess
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OSMUND_BIN = os.path.join(REPO_ROOT, "build", "osmund-shell")

QML = """import Quickshell
import Quickshell.Io
import QtQuick
ShellRoot { id: root
  property int n: 3
  IpcHandler { target: "s"
    property int count: root.n
    function who(): string { return Quickshell.env("WHO"); }
    function nothing(): void { root.n = 4; }
    function empty(): string { return ""; }
    function add(a: int, b: int): int { return a + b; }
    function b(v: bool): string { return typeof v + v; }
    function r(v: real): real { return v; }
    function c(v: color): color { return v; }
    function s(v: string): string { return v.length + "|" + v; }
    function big(n: int): string { return "x".repeat(n); }
  } }
"""

# Known difference, not checked: a `color` property reads back as it was written (qs prints #aarrggbb).
CASES = [
    (["ipc", "call", "s", "nothing"], ""),
    (["ipc", "prop", "get", "s", "count"], "4\n"),
    (["ipc", "call", "s", "empty"], "\n"),
    (["ipc", "call", "s", "add", "2", "3"], "5\n"),
    (["ipc", "call", "s", "b", "1"], "booleantrue\n"),
    (["ipc", "call", "s", "b", "false"], "booleanfalse\n"),
    (["ipc", "call", "s", "r", "2.25"], "2.25\n"),
    (["ipc", "call", "s", "c", "red"], "#ffff0000\n"),
    (["ipc", "call", "s", "s", "007"], "3|007\n"),
    (["ipc", "call", "s", "s", "true"], "4|true\n"),
    (["ipc", "call", "s", "s", ""], "0|\n"),
    (["ipc", "call", "s", "s", "a\tb\nc\\t\\n "], "10|a\tb\nc\\t\\n \n"),
    (["ipc", "call", "s", "s", "-5"], "2|-5\n"),
    (["ipc", "call", "s", "s", "--", "-x"], "2|-x\n"),
]
# Errors are in our own words; like qs, they go to stdout with exit code 0
ERRORS = [
    (["ipc", "prop", "get", "s", "zz"], "s has no property zz\n"),
    (["ipc", "call", "s", "add", "2"], "add takes 2 arguments, got 1: function add(a: int, b: int): int\n"),
    (["ipc", "call", "s", "add", "1", "2", "3"], "add takes 2 arguments, got 3: function add(a: int, b: int): int\n"),
    (["ipc", "call", "s", "add", "x", "1"], 'argument 1 is not of type int: "x" (function add(a: int, b: int): int)\n'),
    (["ipc", "call", "s", "nofn"], "s has no function nofn\n"),
    (["ipc", "call", "nope", "x"], "no such IPC target: nope\n"),
]


class Shells:
    """Shells and clients that see only a runtime directory of their own."""

    def __init__(self, tmp):
        self.tmp, self.up = tmp, []
        self.qml = os.path.join(tmp, "shell.qml")
        with open(self.qml, "w") as f:
            f.write(QML)

    def env(self, display, **more):
        env = {k: v for k, v in os.environ.items() if k not in ("HYPRLAND_INSTANCE_SIGNATURE", "DISPLAY")}
        env.update(XDG_RUNTIME_DIR=self.tmp, XDG_CACHE_HOME=self.tmp, XDG_STATE_HOME=self.tmp,
                   WAYLAND_DISPLAY=display, WHO=display, QT_QPA_PLATFORM="offscreen", **more)
        return env

    def ask(self, args, display="d1", prog=OSMUND_BIN, **more):
        return subprocess.run([prog, "-p", self.qml, *args], env=self.env(display, **more), capture_output=True, text=True, timeout=20)

    def start(self, display, prog=OSMUND_BIN, flags=("--headless",)):
        p = subprocess.Popen([prog, *flags, "-p", self.qml], env=self.env(display), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.up.append(p)
        for _ in range(100):
            if self.ask(["ipc", "call", "s", "who"], display, prog).stdout == display + "\n":
                return p
            time.sleep(0.1)
        raise AssertionError(f"{prog} did not answer on {display}")

    def close(self):
        for p in self.up:
            p.kill()
            p.wait()


def with_shells(test):
    # A short path: a Unix socket's may be 107 bytes at most
    with tempfile.TemporaryDirectory(prefix="oss", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        s = Shells(tmp)
        try:
            test(s)
        finally:
            s.close()
    print("PASS:", test.__doc__.strip())


def answers_like_qs(s):
    """`ipc` output matches Quickshell's for types, void, escapes and long answers"""
    progs = [(OSMUND_BIN, ("--headless",), "d1")]
    qs = "/usr/bin/quickshell"
    if os.path.exists(qs) and os.path.basename(os.path.realpath(qs)) == "quickshell":
        progs.append((qs, (), "d2"))
    for prog, flags, display in progs:
        s.start(display, prog, flags)
        for args, want in CASES + (ERRORS if prog == OSMUND_BIN else []):
            got = s.ask(args, display, prog)
            assert (got.stdout, got.returncode) == (want, 0), (prog, args, got.stdout[:300], got.stderr[:300], got.returncode)
    long = "y" * 100000
    assert s.ask(["ipc", "call", "s", "s", long]).stdout == f"100000|{long}\n"
    assert s.ask(["ipc", "call", "s", "big", "200000"]).stdout == "x" * 200000 + "\n"
    show = s.ask(["ipc", "show"]).stdout
    assert "target s\n" in show and "  function add(a: int, b: int): int\n" in show, show


def keeps_its_socket(s):
    """a second shell with the same config neither takes nor removes the first one's socket"""
    who = ["ipc", "call", "s", "who"]
    pointer = os.path.join(s.tmp, "osmund-shell", "default.path")
    first = s.start("d1")
    named = open(pointer).read()
    second = s.start("d2")
    assert s.ask(who, "d1").stdout == "d1\n" and s.ask(who, "d2").stdout == "d2\n"
    assert open(pointer).read() == named, "the first shell keeps default.path"
    assert s.ask(["kill"], "d2").stdout == f"stopped {second.pid}\n"
    second.wait(5)
    assert s.ask(who, "d1").stdout == "d1\n", "the first shell still answers"
    gone = s.ask(who, "d2")
    assert gone.returncode == 255 and "--any-display" in gone.stderr, gone
    assert s.ask(["ipc", "--any-display", "call", "s", "who"], "d2").stdout == "d1\n"
    # Same display: a restart that overlaps, then the old one goes
    third = s.start("d1")
    for _ in range(100):  # the first one answers for the display until this one is up
        if f"{third.pid}\td1\t" in s.ask(["list"], "d1").stdout:
            break
        time.sleep(0.1)
    first.send_signal(signal.SIGKILL)
    first.wait(5)
    assert s.ask(who, "d1").stdout == "d1\n"
    listed = s.ask(["list"], "d1").stdout
    assert f"{third.pid}\td1\t" in listed and str(first.pid) not in listed, listed
    for _ in range(80):
        if f"-{third.pid}.sock" in open(pointer).read():
            break
        time.sleep(0.1)
    else:
        raise AssertionError("default.path was not taken over from the dead shell")


def hands_over_as_qs(s):
    """run as `qs`, it answers for OSmund Shell and leaves the rest to Quickshell"""
    qs = os.path.join(s.tmp, "qs")
    os.symlink(OSMUND_BIN, qs)
    real = os.path.join(s.tmp, "real-quickshell")
    with open(real, "w") as f:
        f.write('#!/bin/sh\necho "real $WHO $*"\nexit 7\n')
    os.chmod(real, 0o755)
    got = s.ask(["ipc", "call", "s", "who"], "d1", qs, OSMUND_QS_FALLBACK=real)
    assert (got.stdout, got.returncode) == (f"real d1 -p {s.qml} ipc call s who\n", 7), got
    # A link back to this program is not Quickshell (the .deb ships /usr/bin/quickshell as one): no exec loop
    got = s.ask(["ipc", "call", "s", "who"], "d1", qs, OSMUND_QS_FALLBACK=qs)
    assert got.returncode == 255, got
    s.start("d1")
    assert s.ask(["ipc", "call", "s", "who"], "d1", qs, OSMUND_QS_FALLBACK=real).stdout == "d1\n"


def run():
    assert shutil.which(OSMUND_BIN), "build it first: make build"
    for test in (answers_like_qs, keeps_its_socket, hands_over_as_qs):
        with_shells(test)


if __name__ == "__main__":
    run()
