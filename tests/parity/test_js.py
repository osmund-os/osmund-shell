#!/usr/bin/env python3
"""JavaScript the shell runs, held against what Node answers.

  test_js.py [SHELL]        run every case; fails if one that is known to work doesn't
  test_js.py --answers      write js_answers.json again, with Node
  test_js.py --list [SHELL] show what differs
"""
import json, os, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANSWERS = HERE / "js_answers.json"
SHOW = "JSON.stringify([f()], (k, v) => v === undefined ? '~undefined' : typeof v === 'number' && !isFinite(v) ? '~' + v : v)"


def cases():
    """A case goes on until the next line starts one: only template strings and escaped ends do."""
    out, group = [], ""
    for line in (HERE / "js_cases.txt").read_text().split("\n"):
        if line.startswith("# "):
            group = line[2:]
        elif out and (out[-1][1].endswith("\\") or out[-1][1].count("`") % 2):
            out[-1][1] += "\n" + line
        elif line:
            out.append([group, line])
    return out[0:0] + [c for c in out if c[0] != "One case a line: the body of a function. `js_answers.json` holds what Node returns for each."]


def node(code):
    r = subprocess.run(["node", "-e", f"function f() {{ {code}\n}} console.log({SHOW})"], capture_output=True, text=True, timeout=20, env={**os.environ, "TZ": "UTC"})
    return r.stdout.rstrip("\n") if r.returncode == 0 else "ERROR " + r.stderr


# What a value looks like, written so that even an engine with few parts can run it
QML = """import QtQuick
Item {
    function f() { %s
    }
    function show(v) {
        if (v === undefined) return '"~undefined"';
        if (v === null) return 'null';
        if (typeof v === 'number') return isFinite(v) ? '' + v : '"~' + v + '"';
        if (typeof v === 'boolean') return v ? 'true' : 'false';
        if (typeof v === 'string') return JSON.stringify(v);
        if (typeof v === 'function') return 'null';
        const parts = [];
        if (Array.isArray(v)) { for (let i = 0; i < v.length; i++) parts.push(show(v[i])); return '[' + parts.join(',') + ']'; }
        for (const k in v) parts.push(JSON.stringify(k) + ':' + show(v[k]));
        return '{' + parts.join(',') + '}';
    }
    Component.onCompleted: { console.log('ANSWER [' + show(f()) + ']'); Qt.quit() }
}
"""


def shell(binary, code):
    with tempfile.TemporaryDirectory(prefix="osmund-js-") as d:
        os.chmod(d, 0o700)
        (Path(d) / "shell.qml").write_text(QML % code)
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE")}
        env.update(HOME=d, XDG_RUNTIME_DIR=d, XDG_CONFIG_HOME=d, TZ="UTC", QT_QPA_PLATFORM="offscreen")
        args = [binary, "-p", d + "/shell.qml"] if "quickshell" in binary else [binary, "--headless", "--max-frames", "20", "-p", d + "/shell.qml"]
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=20 if "quickshell" not in binary else 5, env=env)
            text = r.stdout + r.stderr
        except subprocess.TimeoutExpired as e:
            text = (e.stdout or b"").decode() + (e.stderr or b"").decode()
        if "ANSWER " not in text:
            return "NOTHING " + " ".join(l for l in text.split("\n") if "rror" in l)[:200]
        return text.split("ANSWER ", 1)[1].split("\n")[0].replace("\x1b[0m", "")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    todo = cases()
    if "--answers" in sys.argv:
        with ThreadPoolExecutor(8) as pool:
            got = list(pool.map(lambda c: node(c[1]), todo))
        bad = [(c, g) for c, g in zip(todo, got) if g.startswith("ERROR")]
        assert not bad, bad
        old = json.loads(ANSWERS.read_text()) if ANSWERS.exists() else {}
        ANSWERS.write_text(json.dumps({c[1]: {"group": c[0], "want": g, **({"not_yet": True} if old.get(c[1], {}).get("not_yet") else {})} for c, g in zip(todo, got)}, indent=1, ensure_ascii=False) + "\n")
        print(f"{len(got)} answers from Node")
        return
    want = json.loads(ANSWERS.read_text())
    assert set(want) == {c[1] for c in todo}, "run test_js.py --answers"
    binary = args[0] if args else str(HERE.parents[1] / "build" / "osmund-shell")
    with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as pool:
        got = dict(zip(want, pool.map(lambda c: shell(binary, c), want)))

    def same(a, b):
        try:
            return json.loads(a) == json.loads(b)
        except ValueError:
            return a == b

    wrong = {c for c in want if not same(got[c], want[c]["want"])}
    if "--not-yet" in sys.argv:
        for c in want:
            want[c].pop("not_yet", None)
            if c in wrong:
                want[c]["not_yet"] = True
        ANSWERS.write_text(json.dumps(want, indent=1, ensure_ascii=False) + "\n")
    if "--list" in sys.argv:
        for c in want:
            if c in wrong:
                print(f"{want[c]['group']}: {c}\n   want {want[c]['want']}\n   got  {got[c]}")
    for g in dict.fromkeys(v["group"] for v in want.values()):
        mine = [c for c in want if want[c]["group"] == g]
        print(f"  {g}: {sum(c not in wrong for c in mine)} of {len(mine)}")
    broken = [c for c in wrong if not want[c].get("not_yet")]
    for c in broken:
        print(f"FAIL {c}\n   want {want[c]['want']}\n   got  {got[c]}")
    for c in want:
        if want[c].get("not_yet") and c not in wrong:
            print(f"now works, take its not_yet away: {c}")
    # Text nobody expects, through every method and into text items: an exception at most, never a stop
    with tempfile.TemporaryDirectory(prefix="osmund-js-") as d:
        os.chmod(d, 0o700)
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY")} | {"HOME": d, "XDG_RUNTIME_DIR": d, "XDG_CONFIG_HOME": d}
        r = subprocess.run([binary, "--headless", "--max-frames", "5", "-p", str(HERE / "odd_text.qml")], capture_output=True, text=True, timeout=60, env=env)
    if r.returncode or "odd text done" not in r.stdout + r.stderr:
        print("FAIL odd text stopped the shell\n" + (r.stdout + r.stderr)[-800:])
        broken.append("odd text")
    print(f"{'FAIL' if broken else 'PASS'}: {len(want) - len(wrong)} of {len(want)} JavaScript cases answer as Node does")
    sys.exit(bool(broken))


main()
