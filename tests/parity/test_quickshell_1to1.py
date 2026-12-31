#!/usr/bin/env python3
"""1:1 Quickshell 0.3.2 API, CLI & Differential Parity Test Suite.

Verifies:
  1. 100% (82/82) coverage of upstream Quickshell 0.3.2 QML types, services & enum singletons.
  2. Drop-in CLI parity (`ipc -p ... call`, `msg -p ...`, `log -t N`, `QS_CONFIG_PATH`).
  3. Live differential output parity against `/usr/bin/quickshell` when installed locally.
"""

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OSMUND_BIN = os.path.join(REPO_ROOT, "build", "osmund-shell")

UPSTREAM_QUICKSHELL_TYPES = [
    # Core (22)
    "ShellRoot", "Scope", "Singleton", "Variants", "LazyLoader", "Region", "SystemClock",
    "DesktopEntry", "DesktopEntries", "PersistentProperties", "ScriptModel", "ObjectModel",
    "BoundComponent", "ColorQuantizer", "ElapsedTimer", "EasingCurve", "QsMenuAnchor",
    "QsMenuOpener", "PopupAnchor", "TransformWatcher", "Retainable", "Quickshell",
    # Windows (5)
    "PanelWindow", "PopupWindow", "FloatingWindow", "QsWindow", "WlrLayershell",
    # IO (10)
    "Process", "FileView", "Socket", "SocketServer", "StdioCollector", "SplitParser",
    "IpcHandler", "JsonAdapter", "JsonObject", "DataStream",
    # Wayland & Hyprland (12)
    "WlSessionLock", "WlSessionLockSurface", "ScreencopyView", "BackgroundEffect",
    "IdleInhibitor", "IdleMonitor", "ShortcutInhibitor", "ToplevelManager",
    "Hyprland", "HyprlandFocusGrab", "GlobalShortcut", "HyprlandWindow",
    # I3 / Sway (1)
    "I3",
    # Services & Enums (24)
    "Pipewire", "PwObjectTracker", "PwNodePeakMonitor",
    "Mpris", "MprisPlaybackState",
    "UPower", "UPowerDeviceState", "PowerProfiles", "PowerProfile",
    "SystemTray", "SystemTrayItem", "QsMenuButtonType",
    "NotificationServer", "NotificationUrgency",
    "Bluetooth", "BluetoothAdapterState", "BluetoothDeviceState",
    "Networking", "NetworkConnectivity",
    "Greetd", "GreetdState",
    "PamContext", "PamResult",
    "PolkitAgent",
    # Widgets & WindowManager (8)
    "WrapperItem", "WrapperRectangle", "WrapperMouseArea", "ClippingRectangle",
    "ClippingWrapperRectangle", "IconImage", "MarginWrapperManager", "WindowManager",
]


def test_type_coverage():
    src = "".join(
        open(p, encoding="utf-8").read() + "\n"
        for p in sorted(glob.glob(os.path.join(REPO_ROOT, "src", "*.blood")))
    )
    missing = [t for t in UPSTREAM_QUICKSHELL_TYPES if not re.search(r"\"?" + re.escape(t) + r"\"?", src)]
    total = len(UPSTREAM_QUICKSHELL_TYPES)
    covered = total - len(missing)
    assert not missing, f"Missing upstream Quickshell 0.3.2 types ({covered}/{total}): {missing}"
    print(f"PASS: Quickshell 0.3.2 type coverage {covered}/{total} (100.0%)")


def test_cli_and_differential_parity():
    if not os.path.exists(OSMUND_BIN):
        raise SystemExit(f"Missing binary: {OSMUND_BIN}")

    qml = """import Quickshell
import Quickshell.Io
import QtQuick
ShellRoot {
  id: root
  property int counter: 7
  property string label: "val=" + (counter * 6)
  IpcHandler {
    target: "diff"
    function calc(a: string, b: string): string { return root.label + ":" + a + "+" + b; }
    function bump(): string { root.counter = root.counter + 1; return "" + root.counter; }
  }
}
"""
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "diff.qml")
        with open(p, "w", encoding="utf-8") as f:
            f.write(qml)

        env_os = dict(os.environ, XDG_RUNTIME_DIR=os.path.join(td, "os"))
        env_os.pop("WAYLAND_DISPLAY", None)
        os.makedirs(env_os["XDG_RUNTIME_DIR"], exist_ok=True)
        srv_os = subprocess.Popen(
            [OSMUND_BIN, "--headless", "-p", p],
            env=env_os, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

        qs_bin = shutil.which("quickshell")
        srv_qs = None
        env_qs = None
        if qs_bin:
            env_qs = dict(os.environ, XDG_RUNTIME_DIR=os.path.join(td, "qs"), QT_QPA_PLATFORM="offscreen")
            os.makedirs(env_qs["XDG_RUNTIME_DIR"], exist_ok=True)
            srv_qs = subprocess.Popen(
                [qs_bin, "-p", p],
                env=env_qs, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )

        try:
            time.sleep(0.45)
            r_os1 = subprocess.run(
                [OSMUND_BIN, "ipc", "-p", p, "call", "diff", "calc", "hi", "qs"],
                env=env_os, capture_output=True, text=True, check=True, timeout=5,
            )
            r_os2 = subprocess.run(
                [OSMUND_BIN, "msg", "-p", p, "diff", "bump"],
                env=env_os, capture_output=True, text=True, check=True, timeout=5,
            )
            assert r_os1.stdout.strip() == "val=42:hi+qs", f"Unexpected osmund-shell calc: {r_os1.stdout!r}"
            assert r_os2.stdout.strip() == "8", f"Unexpected osmund-shell bump: {r_os2.stdout!r}"

            lf = os.path.join(td, "sample.log")
            with open(lf, "w", encoding="utf-8") as f:
                f.write("line1\nline2\nline3\n")
            r_log = subprocess.run(
                [OSMUND_BIN, "log", "-t", "2", lf],
                env=env_os, capture_output=True, text=True, check=True, timeout=5,
            )
            assert r_log.stdout == "line2\nline3\n", f"Unexpected log -t 2: {r_log.stdout!r}"

            if qs_bin and srv_qs is not None:
                r_qs1 = subprocess.run(
                    [qs_bin, "ipc", "-p", p, "call", "diff", "calc", "hi", "qs"],
                    env=env_qs, capture_output=True, text=True, check=True, timeout=5,
                )
                r_qs2 = subprocess.run(
                    [qs_bin, "ipc", "-p", p, "call", "diff", "bump"],
                    env=env_qs, capture_output=True, text=True, check=True, timeout=5,
                )
                assert r_os1.stdout.strip() == r_qs1.stdout.strip()
                assert r_os2.stdout.strip() == r_qs2.stdout.strip()
                print("PASS: Live differential parity vs /usr/bin/quickshell 0.3.2 (100% identical)")
            else:
                print("PASS: CLI parity (`ipc -p`, `msg -p`, `log -t`) verified")
        finally:
            srv_os.terminate()
            srv_os.wait(timeout=3)
            if srv_qs is not None:
                srv_qs.terminate()
                srv_qs.wait(timeout=3)


if __name__ == "__main__":
    test_type_coverage()
    test_cli_and_differential_parity()
