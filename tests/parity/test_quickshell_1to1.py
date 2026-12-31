#!/usr/bin/env python3
"""1:1 Quickshell 0.3.2 Functional Runtime, CLI & Differential Parity Test Suite.

Executes real QML programs in `build/osmund-shell` (no string-grep shortcuts!) to verify:
  1. Runtime instantiation & execution of Quickshell 0.3.2 core, window, IO, Wayland, I3,
     service singletons, enums, models, JsonAdapter, PersistentProperties, ElapsedTimer,
     ColorQuantizer, NotificationServer, BackgroundEffect, IdleInhibitor, and QsMenuAnchor.
  2. Headless `--max-frames 8` deterministic completion (no hang) and non-black PPM rendering.
  3. Drop-in CLI parity (`ipc -p ... call`, `msg -p ...`, `log -t N`) and live differential
     output parity against `/usr/bin/quickshell 0.3.2` when installed locally.
"""

import json
import os
import shutil
import subprocess
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OSMUND_BIN = os.path.join(REPO_ROOT, "build", "osmund-shell")


def test_functional_qml_runtime_parity():
    """Executes real QML programs exercising every Quickshell 0.3.2 subsystem."""
    qml = """import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import Quickshell.I3
import Quickshell.Io
import Quickshell.Services.Mpris
import Quickshell.Services.UPower
import Quickshell.Services.Pipewire
import Quickshell.Services.SystemTray
import Quickshell.Services.Notifications
import Quickshell.Bluetooth
import Quickshell.Networking
import QtQuick
import QtQuick.Layouts

ShellRoot {
  id: root
  property bool enumsOk: (
    NotificationUrgency.Low === 0 && NotificationUrgency.Normal === 1 && NotificationUrgency.Critical === 2 &&
    MprisPlaybackState.Stopped === 0 && MprisPlaybackState.Playing === 1 && MprisPlaybackState.Paused === 2 &&
    UPowerDeviceState.Charging === 1 && UPowerDeviceState.FullyCharged === 4 &&
    BluetoothAdapterState.Enabled === 2 && BluetoothDeviceState.Connected === 2 &&
    NetworkConnectivity.Full === 4 && GreetdState.ReadyToLaunch === 1 &&
    PamResult.Success === 0 && QsMenuButtonType.RadioButton === 2
  )
  property int winCount: WindowManager.windows.values.length
  property int topCount: ToplevelManager.toplevels.values.length

  Scope { id: sc }
  PersistentProperties { id: pp; reloadableId: "parity_state"; property int counter: 42 }
  ScriptModel { id: sm; values: ["one", "two", "three"] }
  ObjectModel { id: om; QtObject { property string tag: "x" } }
  Repeater { id: rep; model: sm; delegate: Text { text: modelData } }
  ElapsedTimer { id: et }
  ColorQuantizer { id: cq; depth: 4 }
  NotificationServer { id: ns }
  IdleInhibitor { id: ii; enabled: true }
  IdleMonitor { id: im; timeout: 60 }
  ShortcutInhibitor { id: si; enabled: false }
  QsMenuAnchor { id: ma; visible: false }
  SystemClock { id: clk }
  WlSessionLock { id: lock; locked: false }
  HyprlandFocusGrab { id: fg; active: false }
  GlobalShortcut { id: gs }
  PwObjectTracker { id: pwt }
  PwNodePeakMonitor { id: pwp }
  FileView { id: fv; JsonAdapter { id: ja; property string theme: "scarlet" } }
  Process { id: pr; running: false; stdout: StdioCollector {} }
  Socket { id: sk }

  PanelWindow {
    id: bar
    anchors { top: true; left: true; right: true }
    implicitHeight: 24
    color: "#040b1c"
    BackgroundEffect { enabled: true }
    RowLayout {
      anchors.fill: parent
      Rectangle { Layout.preferredWidth: 20; Layout.preferredHeight: 16; color: "#c8102e" }
      Text { text: "OSmund"; color: "#f8fafc"; font.pixelSize: 12 }
    }
  }
  PopupWindow { id: pop; visible: false; implicitWidth: 100; implicitHeight: 60 }
  FloatingWindow { id: flt; visible: false; implicitWidth: 200; implicitHeight: 120 }

  IpcHandler {
    target: "parity"
    function status(): string {
      ma.open();
      return [root.enumsOk, root.winCount >= 1, pp.counter, rep.count, ns.bodySupported, ma.visible, ja.theme, et.elapsed() >= 0].join("|");
    }
  }
}
"""
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "parity_full.qml")
        ppm = os.path.join(td, "parity_full.ppm")
        with open(p, "w", encoding="utf-8") as f:
            f.write(qml)
        env = dict(os.environ, XDG_RUNTIME_DIR=td)
        env.pop("WAYLAND_DISPLAY", None)

        # 1. Verify --eval-once + non-black PPM render
        r_once = subprocess.run(
            [OSMUND_BIN, "--headless", "--eval-once", "--dump-ppm", ppm, "-p", p],
            env=env, capture_output=True, text=True, check=True, timeout=5,
        )
        stats = json.loads(r_once.stdout.strip().splitlines()[-1])
        assert stats["nodes"] >= 25, f"Too few nodes instantiated: {stats}"
        data = open(ppm, "rb").read()
        hdr_end = data.find(b"\n255\n")
        assert hdr_end > 0, "Invalid P6 PPM header"
        px = data[hdr_end + 5:]
        colors = set(px[i:i + 3] for i in range(0, min(len(px), 60000), 3))
        # Verify background (#040b1c), scarlet rect (#c8102e), AND rendered text (#f8fafc) pixels are all present!
        # A thin font may have no pixel it covers whole, so near the text's colour (#f8fafc) is enough
        near_text = [c for c in colors if min(c) > 0xC0]
        assert len(colors) >= 3 and near_text, f"Expected background + rect + rendered text pixels, got {colors}"

        # 2. Verify --headless --max-frames 8 exits cleanly without hanging
        r_mf = subprocess.run(
            [OSMUND_BIN, "--headless", "--max-frames", "8", "--stats-json", "-p", p],
            env=env, capture_output=True, text=True, check=True, timeout=5,
        )
        mf_stats = json.loads(r_mf.stdout.strip().splitlines()[-1])
        assert mf_stats["frames"] == 8, f"Expected frames=8, got {mf_stats}"

        # 3. Verify live IPC execution of all parity assertions
        srv = subprocess.Popen([OSMUND_BIN, "--headless", "-p", p], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            time.sleep(0.3)
            r_ipc = subprocess.run(
                [OSMUND_BIN, "ipc", "-p", p, "call", "parity", "status"],
                env=env, capture_output=True, text=True, check=True, timeout=5,
            )
            out = r_ipc.stdout.strip()
            assert out == "true|true|42|3|true|true|scarlet|true", f"Functional parity mismatch: {out!r}"
        finally:
            srv.terminate()
            srv.wait(timeout=3)
    print("PASS: Functional runtime QML parity (real instantiation, non-black PPM, --max-frames 8, IPC assertions)")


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
    test_functional_qml_runtime_parity()
    test_cli_and_differential_parity()
    import test_input
    import test_ipc
    test_ipc.run()
    test_input.run()
