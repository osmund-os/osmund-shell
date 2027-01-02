#!/usr/bin/env python3
"""Greetd IPC ($GREETD_SOCK) + Background wallpaper layer (WlrLayer.Background) parity test.

Runs a real mock greetd server over a Unix domain socket speaking greetd's 4-byte-LE length-prefixed
JSON protocol, plus a WlrLayer.Background wallpaper PanelWindow inside a hidden headless osmund-wm.
"""
import json, os, shutil, socket, struct, subprocess, sys, tempfile, threading, time, zlib
from pathlib import Path

QML = """import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Services.Greetd
ShellRoot {
  id: root
  property string pendingPw: ""
  property string lastErr: ""
  property int failures: 0
  property bool ready: false
  PanelWindow {
    WlrLayershell.layer: WlrLayer.Background
    WlrLayershell.namespace: "osmund-wallpaper"
    exclusionMode: ExclusionMode.Ignore
    anchors { top: true; bottom: true; left: true; right: true }
    color: "#123456"
  }
  Connections {
    target: Greetd
    function onAuthMessage(message, error, responseRequired, echoResponse) {
      if (!error && responseRequired && !echoResponse && root.pendingPw !== "") {
        const pw = root.pendingPw;
        root.pendingPw = "";
        Greetd.respond(pw);
      }
    }
    function onAuthFailure(message) {
      root.failures += 1;
      root.lastErr = message;
    }
    function onReadyToLaunch() {
      root.ready = true;
      Greetd.launch(["/usr/local/bin/obuntu-session"], ["XDG_SESSION_TYPE=wayland"], true);
    }
  }
  IpcHandler {
    target: "g"
    function state(): string {
      return [Greetd.available, Greetd.state, root.failures, root.lastErr, root.ready].join("|");
    }
    function login(user: string, pw: string): void {
      root.pendingPw = pw;
      Greetd.createSession(user);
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


def recv_exact(conn, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def send_frame(conn, obj):
    raw = json.dumps(obj).encode("utf-8")
    conn.sendall(struct.pack("<I", len(raw)) + raw)


def run_mock_greetd(sock_path, launched_box, stop_ev):
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sock_path)
    srv.listen(4)
    srv.settimeout(0.2)
    try:
        while not stop_ev.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            with conn:
                conn.settimeout(5.0)
                while not stop_ev.is_set():
                    hdr = recv_exact(conn, 4)
                    if not hdr:
                        break
                    (ln,) = struct.unpack("<I", hdr)
                    body = recv_exact(conn, ln)
                    if not body:
                        break
                    msg = json.loads(body.decode("utf-8"))
                    t = msg.get("type")
                    if t == "create_session":
                        send_frame(conn, {"type": "auth_message", "auth_message_type": "secret", "auth_message": "Password:"})
                    elif t == "post_auth_message_response":
                        if msg.get("response") == "correct":
                            send_frame(conn, {"type": "success"})
                        else:
                            send_frame(conn, {"type": "error", "error_type": "auth_error", "description": "Bad password"})
                            break
                    elif t == "start_session":
                        launched_box.append((msg.get("cmd"), msg.get("env")))
                        send_frame(conn, {"type": "success"})
                        break
                    elif t == "cancel_session":
                        send_frame(conn, {"type": "success"})
                        break
    finally:
        srv.close()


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


def main():
    prog = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2] / "build" / "osmund-shell")
    missing = [t for t in ("osmund-wm", "grim") if not shutil.which(t)]
    if missing:
        if os.environ.get("OSMUND_REQUIRE_INPUT") == "1":
            sys.exit(f"FAIL: not installed: {', '.join(missing)}")
        print(f"SKIP: greetd/wallpaper parity needs {', '.join(missing)}")
        return
    with tempfile.TemporaryDirectory(prefix="osg", dir="/tmp") as tmp:
        os.chmod(tmp, 0o700)
        page = os.path.join(tmp, "greeter.qml")
        Path(page).write_text(QML)
        gsock = os.path.join(tmp, "greetd.sock")
        launched = []
        stop_ev = threading.Event()
        thr = threading.Thread(target=run_mock_greetd, args=(gsock, launched, stop_ev), daemon=True)
        thr.start()
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, OSMUND_SHELL_DISPLAY="direct", GREETD_SOCK=gsock)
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
                sh = subprocess.Popen([prog, "-p", page], env=env, stdout=log, stderr=log)
                up.append(sh)

                end = time.time() + 15
                while not (st := ipc("g", "state")).startswith("true|0|0|"):
                    assert time.time() < end, f"greeter did not come up: {st!r}"
                    time.sleep(0.1)

                # 1. Verify WlrLayer.Background wallpaper surface at level 0 and #123456 pixels
                layers = json.loads(hypr_ipc(env, "j/layers"))
                bg = layers["HEADLESS-1"]["levels"]["0"]
                assert any(x.get("namespace") == "osmund-wallpaper" for x in bg), f"wallpaper layer missing: {layers}"
                shot = os.path.join(tmp, "bg.png")
                end = time.time() + 10
                rgb = (0, 0, 0)
                while time.time() < end:
                    if subprocess.run(["grim", "-o", "HEADLESS-1", shot], env=env, capture_output=True).returncode == 0:
                        rgb = png_rgb_at(shot, 50, 50)
                        if abs(rgb[0] - 18) <= 3 and abs(rgb[1] - 52) <= 3 and abs(rgb[2] - 86) <= 3:
                            break
                    time.sleep(0.15)
                assert abs(rgb[0] - 18) <= 3 and abs(rgb[1] - 52) <= 3 and abs(rgb[2] - 86) <= 3, f"wallpaper pixel mismatch: {rgb}"

                # 2. Wrong password -> onAuthFailure("Bad password")
                ipc("g", "login", "alex", "wrong")
                end = time.time() + 10
                while not (st2 := ipc("g", "state")).startswith("true|0|1|Bad password|false"):
                    assert time.time() < end, f"expected auth failure: {st2!r}"
                    time.sleep(0.1)

                # 3. Right password -> onReadyToLaunch -> Greetd.launch -> start_session -> exit 0
                ipc("g", "login", "alex", "correct")
                rc = sh.wait(timeout=10)
                assert rc == 0, f"greeter exited {rc} after launch"
                assert launched == [(["/usr/local/bin/obuntu-session"], ["XDG_SESSION_TYPE=wayland"])], f"unexpected launch: {launched}"
        finally:
            stop_ev.set()
            thr.join(timeout=2)
            for p in reversed(up):
                if p.poll() is None:
                    p.terminate()
                    p.wait()
    print("PASS: Greetd ($GREETD_SOCK) auth+launch and WlrLayer.Background wallpaper layer work end-to-end")


main()
