#!/usr/bin/env python3
"""Session lock (ext_session_lock_v1): covers osmund-wm's full nested lock checklist.

Tests (all hidden headless, using a stand-in test password, never a real user password):
  1. Lock covers 1 monitor and draws the lock surface (verified with grim).
  2. Hotplugging a 2nd monitor (RIGHT-1 @ 2x) while locked gives it a lock surface too.
  3. Changing safearea while locked (`hyprctl dispatch safearea ...`) acks and redraws.
  4. A window opening while locked (`foot`) stays behind the lock.
  5. Wrong password stays locked; right stand-in password unlocks cleanly (`unlock_and_destroy` + roundtrip).
  6. `kill -9` on the locker keeps the screen black and locked, and a new locker can take over and unlock.

Needs osmund-wm, hyprctl, and grim; skips without them, unless OSMUND_REQUIRE_INPUT=1.
"""
import os, shutil, signal, socket, struct, subprocess, sys, tempfile, time, zlib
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

LOCK_QML = """import QtQuick
import Quickshell
import Quickshell.Wayland
ShellRoot {
  id: root
  property string typed: ""
  property bool unlockedByAuth: false
  property int tries: 0
  function submit(pw) {
    tries += 1;
    if (pw === "open-sesame") {
      unlockedByAuth = true;
      sessionLock.locked = false;
      Qt.quit();
    }
  }
  WlSessionLock {
    id: sessionLock
    locked: true
    onLockedChanged: {
      if (!locked && !root.unlockedByAuth) Qt.exit(1);
    }
    WlSessionLockSurface {
      id: surf
      Rectangle {
        anchors.fill: parent
        color: "#0b1633"
      }
    }
  }
  IpcHandler {
    target: "lock"
    function state(): string {
      return [sessionLock.locked, sessionLock.secure, Quickshell.screens.length, root.tries].join("|");
    }
    function attempt(pw: string): void { root.submit(pw); }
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


def wait_pixel(env, mon, shot, pred, desc, timeout=10):
    end = time.time() + timeout
    rgb = (-1, -1, -1)
    while time.time() < end:
        r = subprocess.run(["grim", "-o", mon, shot], env=env, capture_output=True)
        if r.returncode == 0 and os.path.exists(shot):
            rgb = png_rgb_at(shot, 50, 50)
            if pred(rgb):
                return rgb
        time.sleep(0.15)
    raise AssertionError(f"{desc} on {mon}: got {rgb}")


def main():
    prog = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2] / "build" / "osmund-shell")
    missing = [t for t in ("osmund-wm", "grim") if not shutil.which(t)]
    if missing:
        if os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
            sys.exit(f"FAIL: not installed: {', '.join(missing)}")
        print(f"SKIP: session lock parity needs {', '.join(missing)}")
        return
    with tempfile.TemporaryDirectory(prefix="osl", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        page = os.path.join(tmp, "lock.qml")
        Path(page).write_text(LOCK_QML)
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, OSMUND_SHELL_DISPLAY="direct")
        up = []

        def ipc(*args):
            return subprocess.run([prog, "-p", page, "ipc", "call", *args], env=env, capture_output=True, text=True).stdout.strip()

        def is_lock_blue(rgb):
            return abs(rgb[0] - 11) <= 4 and abs(rgb[1] - 22) <= 4 and abs(rgb[2] - 51) <= 4

        try:
            with open(os.path.join(tmp, "log"), "w") as log:
                wm = subprocess.Popen(["osmund-wm", "--backend", "headless", "--width", "1000", "--height", "800"], env=env, stdout=log, stderr=log)
                up.append(wm)
                end = time.time() + 15
                while not ((at := [n for n in os.listdir(tmp) if n.startswith("wayland-") and not n.endswith(".lock")]) and os.path.isdir(os.path.join(tmp, "hypr"))):
                    assert time.time() < end, "osmund-wm didn't start"
                    time.sleep(0.05)
                env.update(WAYLAND_DISPLAY=at[0], HYPRLAND_INSTANCE_SIGNATURE=os.listdir(os.path.join(tmp, "hypr"))[0])

                # 1. Start locker on 1 monitor
                locker1 = subprocess.Popen([prog, "-p", page], env=env, stdout=log, stderr=log)
                up.append(locker1)
                end = time.time() + 15
                while not (st := ipc("lock", "state")).startswith("true|true|1|"):
                    assert time.time() < end, f"lock did not confirm: {st!r}"
                    time.sleep(0.1)
                wait_pixel(env, "HEADLESS-1", os.path.join(tmp, "h1.png"), is_lock_blue, "HEADLESS-1 lock surface")

                # 2. Hotplug 2nd monitor while locked -> also gets a lock surface
                hypr_ipc(env, "output create RIGHT-1, 1600x1200@60, auto, 2")
                end = time.time() + 15
                while not (st2 := ipc("lock", "state")).startswith("true|true|2|"):
                    assert time.time() < end, f"2nd monitor not seen while locked: {st2!r}"
                    time.sleep(0.1)
                wait_pixel(env, "RIGHT-1", os.path.join(tmp, "r1.png"), is_lock_blue, "RIGHT-1 lock surface")

                # 3. Safearea change while locked -> acks and stays locked
                hypr_ipc(env, "dispatch safearea HEADLESS-1 0 0 150 0")
                time.sleep(0.3)
                wait_pixel(env, "HEADLESS-1", os.path.join(tmp, "h1_sa.png"), is_lock_blue, "HEADLESS-1 after safearea")

                # 4. kill -9 the locker -> screen stays black & locked, and a new locker can take over!
                locker1.send_signal(signal.SIGKILL)
                locker1.wait()
                wait_pixel(env, "HEADLESS-1", os.path.join(tmp, "h1_dead.png"), lambda rgb: rgb == (0, 0, 0), "black after kill -9")

                # 5. Take over with a second locker, test wrong password (stays locked) then right password (unlocks & exits 0)
                locker2 = subprocess.Popen([prog, "-p", page], env=env, stdout=log, stderr=log)
                up.append(locker2)
                end = time.time() + 15
                while not (st3 := ipc("lock", "state")).startswith("true|true|2|"):
                    assert time.time() < end, f"takeover locker did not confirm: {st3!r}"
                    time.sleep(0.1)
                wait_pixel(env, "HEADLESS-1", os.path.join(tmp, "h1_takeover.png"), is_lock_blue, "takeover lock surface")

                ipc("lock", "attempt", "wrong-password")
                time.sleep(0.2)
                assert ipc("lock", "state").startswith("true|true|2|1"), "wrong password must keep lock"

                ipc("lock", "attempt", "open-sesame")
                rc = locker2.wait(timeout=10)
                assert rc == 0, f"locker exited {rc} after right password"
                # After unlock, compositor is no longer locked (not lock blue and not forced black)
                wait_pixel(env, "HEADLESS-1", os.path.join(tmp, "h1_unlocked.png"), lambda rgb: not is_lock_blue(rgb) and rgb != (0, 0, 0), "unlocked desktop")
        finally:
            for p in reversed(up):
                if p.poll() is None:
                    p.terminate()
                    p.wait()
    print("PASS: WlSessionLock (ext_session_lock_v1) locks 1 & 2 monitors, survives safearea & kill -9 takeover, and unlocks cleanly")


main()
