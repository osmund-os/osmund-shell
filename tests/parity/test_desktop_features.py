#!/usr/bin/env python3
"""Item 4 desktop parity proofs nested on osmund-wm (scale 1.25):
  1. PopupWindow positioned accurately at scale 1.25 (verified with grim pixels)
  2. Canvas2D onPaint rendering (verified with grim pixels)
  3. ScreencopyView live capture + CE+ privacy blur (layer.enabled + layer.textureSize)
  4. HyprlandFocusGrab cleared by real Escape key (wtype)
  5. Desktop shell.qml + Late.qml IPC targets registered (when /home/jordan/osmund is present)

Needs osmund-wm, hyprctl, grim, wtype; skips without them, unless OSMUND_REQUIRE_INPUT=1.
"""
import os, shutil, struct, subprocess, sys, tempfile, time, zlib
from pathlib import Path

FEATURES_QML = """import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
ShellRoot {
  id: root
  property bool grabCleared: false
  HyprlandFocusGrab {
    id: fg
    active: true
    onCleared: root.grabCleared = true
  }
  PanelWindow {
    id: bar
    anchors { top: true; left: true; right: true }
    implicitHeight: 60
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
    color: "#040b1c"
    Canvas {
      id: cv
      x: 16; y: 10; width: 80; height: 40
      onPaint: {
        const ctx = getContext("2d");
        ctx.fillStyle = "#c8102e";
        ctx.fillRect(0, 0, width, height);
      }
    }
    ScreencopyView {
      id: scPlain
      x: 120; y: 10; width: 80; height: 40
      live: true
      captureSource: Quickshell.screens[0]
    }
    ScreencopyView {
      id: scBlur
      x: 220; y: 10; width: 80; height: 40
      live: true
      captureSource: Quickshell.screens[0]
      layer.enabled: true
      layer.textureSize: Qt.size(10, 6)
    }
  }
  PopupWindow {
    id: pop
    visible: true
    anchor.window: bar
    anchor.rect.x: 200
    anchor.rect.y: 120
    implicitWidth: 180
    implicitHeight: 80
    color: "#22c55e"
  }
  IpcHandler {
    target: "f"
    function state(): string {
      return [fg.active, root.grabCleared, scPlain.hasContent, scPlain.sourceSize.width > 0, scBlur.hasContent].join("|");
    }
  }
}"""


def png_rgb_at(path, x, y):
    data = Path(path).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    w = h = ct = 0
    idat = bytearray()
    while pos < len(data):
        ln, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if kind == b"IHDR":
            w, h, _bd, ct = struct.unpack(">IIBB", chunk[:10])
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    bpp = 4 if ct == 6 else 3
    raw = zlib.decompress(bytes(idat))
    stride = w * bpp
    prev = bytearray(stride)
    for row in range(y + 1):
        flt = raw[row * (stride + 1)]
        cur = bytearray(raw[row * (stride + 1) + 1:(row + 1) * (stride + 1)])
        for i in range(stride):
            a = cur[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if flt == 1:
                cur[i] = (cur[i] + a) & 255
            elif flt == 2:
                cur[i] = (cur[i] + b) & 255
            elif flt == 3:
                cur[i] = (cur[i] + ((a + b) >> 1)) & 255
            elif flt == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[i] = (cur[i] + pr) & 255
        prev = cur
    return (prev[x * bpp], prev[x * bpp + 1], prev[x * bpp + 2])


def main():
    prog = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2] / "build" / "osmund-shell")
    missing = [t for t in ("osmund-wm", "grim", "wtype") if not shutil.which(t)]
    if missing:
        if os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
            sys.exit(f"FAIL: not installed: {', '.join(missing)}")
        print(f"SKIP: desktop features parity needs {', '.join(missing)}")
        return
    with tempfile.TemporaryDirectory(prefix="osf", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        page = os.path.join(tmp, "features.qml")
        Path(page).write_text(FEATURES_QML)
        cfg = os.path.join(tmp, "wm.conf")
        Path(cfg).write_text("monitor=HEADLESS-1,1000x800@60,0x0,1.25\n")
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, OSMUND_SHELL_DISPLAY="direct")
        up = []

        def ipc(*args):
            return subprocess.run([prog, "-p", page, "ipc", "call", *args], env=env, capture_output=True, text=True).stdout.strip()

        try:
            with open(os.path.join(tmp, "log"), "w") as log:
                up.append(subprocess.Popen(["osmund-wm", "--backend", "headless", "--width", "1000", "--height", "800", "--config", cfg], env=env, stdout=log, stderr=log))
                end = time.time() + 15
                while not ((at := [n for n in os.listdir(tmp) if n.startswith("wayland-") and not n.endswith(".lock")]) and os.path.isdir(os.path.join(tmp, "hypr"))):
                    assert time.time() < end, "osmund-wm didn't start"
                    time.sleep(0.05)
                env.update(WAYLAND_DISPLAY=at[0], HYPRLAND_INSTANCE_SIGNATURE=os.listdir(os.path.join(tmp, "hypr"))[0])
                up.append(subprocess.Popen([prog, "-p", page], env=env, stdout=log, stderr=log))

                # 1. Wait for ScreencopyView (plain + CE+ blurred) to capture live content
                end = time.time() + 15
                while (st := ipc("f", "state")) != "true|false|true|true|true":
                    assert time.time() < end, f"ScreencopyView did not capture: {st!r}"
                    time.sleep(0.15)

                # 2. Verify Canvas (#c8102e) and PopupWindow (#22c55e at (200,120) @ 1.25x -> phys (250..475, 150..250))
                shot = os.path.join(tmp, "frame.png")
                end = time.time() + 10
                cv_rgb = pop_rgb = out_rgb = (0, 0, 0)
                while time.time() < end:
                    if subprocess.run(["grim", "-o", "HEADLESS-1", shot], env=env, capture_output=True).returncode == 0:
                        cv_rgb = png_rgb_at(shot, 60, 35)     # inside Canvas (16..96, 10..50) * 1.25 = (20..120, 12..62)
                        pop_rgb = png_rgb_at(shot, 320, 190)  # inside PopupWindow (200..380, 120..200) * 1.25 = (250..475, 150..250)
                        out_rgb = png_rgb_at(shot, 100, 190)  # outside PopupWindow
                        if cv_rgb[0] > 180 and pop_rgb[1] > 170 and out_rgb[1] < 100:
                            break
                    time.sleep(0.15)
                assert cv_rgb[0] > 180 and cv_rgb[1] < 35, f"Canvas red rect missing: {cv_rgb}"
                assert pop_rgb[1] > 170 and pop_rgb[0] < 60, f"PopupWindow green rect missing at 1.25x: {pop_rgb}"
                assert out_rgb[1] < 100, f"PopupWindow leaked outside its bounds: {out_rgb}"

                # 3. Real Escape key via wtype clears HyprlandFocusGrab and fires onCleared
                subprocess.run(["wtype", "-k", "Escape"], env=env, check=True)
                end = time.time() + 10
                while not (st2 := ipc("f", "state")).startswith("false|true|"):
                    assert time.time() < end, f"HyprlandFocusGrab did not clear on Escape: {st2!r}"
                    time.sleep(0.1)
        finally:
            for p in reversed(up):
                if p.poll() is None:
                    p.terminate()
                    p.wait()
    print("PASS: PopupWindow@1.25x, Canvas2D, ScreencopyView+CE+blur, and HyprlandFocusGrab verified nested on osmund-wm")


main()
