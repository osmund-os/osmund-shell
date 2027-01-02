#!/usr/bin/env python3
"""Direct Wayland path: multi-screen outputs (including hotplug) and FloatingWindow (xdg_toplevel).

Needs osmund-wm and hyprctl; skips without them, unless OSMUND_REQUIRE_INPUT=1.
"""
import json, os, shutil, socket, struct, subprocess, sys, tempfile, time, zlib
from pathlib import Path

def hypr_ipc(env, cmd):
    p = os.path.join(env["XDG_RUNTIME_DIR"], "hypr", env["HYPRLAND_INSTANCE_SIGNATURE"], ".socket.sock")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(5.0)
        s.connect(p)
        s.sendall(cmd.encode("utf-8"))
        out = bytearray()
        while chunk := s.recv(65536):
            out.extend(chunk)
        return out.decode("utf-8", errors="replace")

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

QML = """import QtQuick
import Quickshell
import Quickshell.Wayland
ShellRoot {
  id: root
  Variants {
    model: Quickshell.screens
    PanelWindow {
      required property var modelData
      screen: modelData
      anchors { top: true; left: true; right: true }
      implicitHeight: 28
      color: "#c8102e"
    }
  }
  FloatingWindow {
    id: fw
    title: "DirectFloat"
    width: 320
    height: 200
    visible: true
    color: "#012169"
  }
  IpcHandler {
    target: "t"
    function screens(): string {
      return Quickshell.screens.map(s => s.name + ":" + s.width + "x" + s.height).join(",")
    }
  }
}"""


def main():
    prog = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2] / "build" / "osmund-shell")
    missing = [t for t in ("osmund-wm",) if not shutil.which(t)]
    if missing:
        if os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
            sys.exit(f"FAIL: not installed: {', '.join(missing)}")
        print(f"SKIP: direct desktop parity needs {', '.join(missing)}")
        return
    with tempfile.TemporaryDirectory(prefix="osd", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        page = os.path.join(tmp, "shell.qml")
        Path(page).write_text(QML)
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, OSMUND_SHELL_DISPLAY="direct")
        up = []

        def ipc(*args):
            return subprocess.run([prog, "-p", page, "ipc", "call", *args], env=env, capture_output=True, text=True).stdout.strip()

        try:
            with open(os.path.join(tmp, "log"), "w") as log:
                up.append(subprocess.Popen(["osmund-wm", "--backend", "headless", "--width", "1000", "--height", "800"], env=env, stdout=log, stderr=log))
                end = time.time() + 15
                while not ((at := [n for n in os.listdir(tmp) if n.startswith("wayland-") and not n.endswith(".lock")]) and os.path.isdir(os.path.join(tmp, "hypr"))):
                    assert time.time() < end, "osmund-wm didn't start"
                    time.sleep(0.05)
                env.update(WAYLAND_DISPLAY=at[0], HYPRLAND_INSTANCE_SIGNATURE=os.listdir(os.path.join(tmp, "hypr"))[0])
                up.append(subprocess.Popen([prog, "-p", page], env=env, stdout=log, stderr=log))

                # 1. Primary screen shows up in Quickshell.screens
                end = time.time() + 20
                while not (got := ipc("t", "screens")):
                    assert time.time() < end, "shell IPC did not answer"
                    time.sleep(0.1)
                assert "1000x800" in got, f"unexpected primary screen: {got!r}"

                # 2. FloatingWindow appears as a real xdg_toplevel in hypr clients
                end = time.time() + 15
                found_float = False
                while time.time() < end:
                    raw = hypr_ipc(env, "j/clients")
                    try:
                        clients = json.loads(raw) if raw.strip() else []
                    except json.JSONDecodeError:
                        clients = []
                    if any(c.get("title") == "DirectFloat" for c in clients):
                        found_float = True
                        break
                    time.sleep(0.1)
                assert found_float, f"FloatingWindow 'DirectFloat' not found in hypr clients: {raw!r}"

                # 3. Hotplug a second monitor at scale 2 and verify Quickshell.screens updates live
                hypr_ipc(env, "output create RIGHT-1, 1600x1200@60, auto, 2")
                end = time.time() + 15
                while "RIGHT-1" not in (got2 := ipc("t", "screens")):
                    assert time.time() < end, f"second screen RIGHT-1 did not appear: {got2!r}"
                    time.sleep(0.1)
                assert "RIGHT-1:800x600" in got2, f"unexpected logical size for RIGHT-1@2x: {got2!r}"

                # 4. If grim is installed, verify the red top bar (#c8102e) is actually painted on BOTH monitors
                if shutil.which("grim"):
                    for mon in ("HEADLESS-1", "RIGHT-1"):
                        shot = os.path.join(tmp, f"{mon}.png")
                        end = time.time() + 10
                        rgb = (0, 0, 0)
                        while time.time() < end:
                            r = subprocess.run(["grim", "-o", mon, shot], env=env, capture_output=True)
                            if r.returncode == 0 and os.path.exists(shot):
                                rgb = png_rgb_at(shot, 50, 10)
                                if rgb[0] > 180 and rgb[1] < 35 and rgb[2] < 65:
                                    break
                            time.sleep(0.15)
                        assert rgb[0] > 180 and rgb[1] < 35 and rgb[2] < 65, f"{mon} top bar not red (#c8102e): got {rgb}"
        finally:
            for p in reversed(up):
                p.terminate()
                p.wait()
    print("PASS: direct path supports multi-screen hotplug and FloatingWindow (xdg_toplevel)")


main()
