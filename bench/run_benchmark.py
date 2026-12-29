#!/usr/bin/env python3
"""
Head-to-head benchmark suite: OSmund Shell (pure Bloodlang, zero unsafe)
vs upstream C++/Qt6 Quickshell (/usr/bin/quickshell 0.3.2).

Measures on this machine:
  1. Binary size (--opt 3 and --opt z), dynamic library count (ldd), OS threads
  2. Cold startup latency (10 runs, median/min/max) on identical QML configs
  3. Idle & active RSS / PSS / Private Dirty memory (/proc/<pid>/smaps_rollup)
  4. QML parse throughput (all 72 real OSmund .qml files), reactive binding
     propagation, zero-alloc layout, and AVX2 SIMD full vs damage-tracked render
  5. Live QML hot-reload latency (file modification -> reloaded frame)
  6. Visual PPM frame verification on TopBar.qml
"""

import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN_OPT3 = os.path.join(REPO_ROOT, "build", "osmund-shell")
BIN_OPTZ = os.path.join(REPO_ROOT, "build", "osmund-shell-optz")
UPSTREAM_QS = "/usr/bin/quickshell"
OSMUND_QML_DIR = "/home/jordan/osmund/core/ui/quickshell"

REACTIVE_QML = """import Quickshell
import Quickshell.Io
import QtQuick
import QtQuick.Layouts
ShellRoot {
    id: root
    property int tick: 1
    property string clockText: "Tue 29 Dec  16:45"
    property color bgCol: "#040b1c"
    property color accentCol: "#c8102e"
    property color fgCol: "#f8fafc"
    property bool alert: tick > 0
    IpcHandler {
        target: "bench"
        function ping(): string { return "pong"; }
    }
    Timer { interval: 1000; running: false; repeat: true }
    Component.onCompleted: console.log("QS_BENCH_READY")
}
"""

BAR_QML = """import Quickshell
import QtQuick
import QtQuick.Layouts
ShellRoot {
    id: root
    property string clockText: "Tue 29 Dec  16:45"
    property color bgCol: "#040b1c"
    property color accentCol: "#c8102e"
    property color fgCol: "#f8fafc"
    PanelWindow {
        id: bar
        anchors { top: true; left: true; right: true }
        implicitHeight: 24
        exclusiveZone: 24
        color: root.bgCol
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 10
            anchors.rightMargin: 10
            spacing: 12
            Rectangle { Layout.preferredWidth: 16; Layout.preferredHeight: 16; radius: 4; color: root.accentCol }
            Text { text: "OSmund"; color: root.fgCol; font.pixelSize: 12 }
            Item { Layout.fillWidth: true }
            Text { text: root.clockText; color: root.fgCol; font.pixelSize: 12 }
            Item { Layout.fillWidth: true }
            Text { text: "BAT 98%"; color: "#94a3b8"; font.pixelSize: 11 }
        }
    }
    Component.onCompleted: console.log("QS_BENCH_READY")
}
"""


def read_proc_cpu_ticks(pid):
    try:
        with open(f"/proc/{pid}/stat", "r") as f:
            data = f.read()
        rparen = data.rfind(")")
        fields = data[rparen + 2:].split()
        return int(fields[11]) + int(fields[12])
    except Exception:
        return 0


def read_proc_mem(pid):
    out = {"rss_kb": 0, "pss_kb": 0, "priv_dirty_kb": 0, "threads": 0}
    try:
        with open(f"/proc/{pid}/smaps_rollup", "r") as f:
            for line in f:
                if line.startswith("Rss:"):
                    out["rss_kb"] = int(line.split()[1])
                elif line.startswith("Pss:"):
                    out["pss_kb"] = int(line.split()[1])
                elif line.startswith("Private_Dirty:"):
                    out["priv_dirty_kb"] = int(line.split()[1])
    except Exception:
        pass
    try:
        with open(f"/proc/{pid}/status", "r") as f:
            for line in f:
                if line.startswith("Threads:"):
                    out["threads"] = int(line.split()[1])
                elif line.startswith("VmRSS:") and out["rss_kb"] == 0:
                    out["rss_kb"] = int(line.split()[1])
    except Exception:
        pass
    return out


def count_ldd(binary):
    r = subprocess.run(["ldd", binary], capture_output=True, text=True)
    return len([ln for ln in r.stdout.splitlines() if ln.strip()])


def bench_osmund_cold_start(binary, qml_path, runs=10):
    wall_ms = []
    internal_ms = []
    peak_rss_mb = []
    for _ in range(runs):
        t0 = time.perf_counter()
        r = subprocess.run([binary, "--eval-once", "-p", qml_path], capture_output=True, text=True, check=True)
        wall_ms.append((time.perf_counter() - t0) * 1000.0)
        data = json.loads(r.stdout.strip())
        internal_ms.append(data["first_frame_us"] / 1000.0)
        peak_rss_mb.append(data["peak_rss_bytes"] / (1024.0 * 1024.0))
    return {
        "runs": runs,
        "wall_median_ms": round(statistics.median(wall_ms), 2),
        "wall_min_ms": round(min(wall_ms), 2),
        "wall_max_ms": round(max(wall_ms), 2),
        "internal_median_ms": round(statistics.median(internal_ms), 2),
        "peak_rss_mb": round(statistics.median(peak_rss_mb), 2),
    }


def bench_upstream_cold_start(qml_path, runs=7):
    wall_ms = []
    mem_samples = []
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QS_NO_RELOAD_POPUP"] = "1"
    for _ in range(runs):
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            [UPSTREAM_QS, "--no-color", "-p", qml_path],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        ready_ms = None
        try:
            for line in proc.stdout:
                if "QS_BENCH_READY" in line or "Configuration Loaded" in line:
                    ready_ms = (time.perf_counter() - t0) * 1000.0
                    mem_samples.append(read_proc_mem(proc.pid))
                    break
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if ready_ms is not None:
            wall_ms.append(ready_ms)
    return {
        "runs": len(wall_ms),
        "wall_median_ms": round(statistics.median(wall_ms), 2) if wall_ms else 0.0,
        "wall_min_ms": round(min(wall_ms), 2) if wall_ms else 0.0,
        "wall_max_ms": round(max(wall_ms), 2) if wall_ms else 0.0,
        "rss_mb": round(statistics.median([m["rss_kb"] for m in mem_samples]) / 1024.0, 2) if mem_samples else 0.0,
        "pss_mb": round(statistics.median([m["pss_kb"] for m in mem_samples]) / 1024.0, 2) if mem_samples else 0.0,
        "priv_dirty_mb": round(statistics.median([m["priv_dirty_kb"] for m in mem_samples]) / 1024.0, 2) if mem_samples else 0.0,
        "threads": int(statistics.median([m["threads"] for m in mem_samples])) if mem_samples else 0,
    }


def bench_osmund_idle_mem(binary, qml_path, extra_env=None, cpu_window_s=1.0):
    clk_tck = os.sysconf("SC_CLK_TCK")
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    proc = subprocess.Popen(
        [binary, "--headless", "-p", qml_path],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        time.sleep(0.3)
        t0_ticks = read_proc_cpu_ticks(proc.pid)
        t0 = time.perf_counter()
        time.sleep(cpu_window_s)
        t1_ticks = read_proc_cpu_ticks(proc.pid)
        dt = time.perf_counter() - t0
        m = read_proc_mem(proc.pid)
        cpu_pct = ((max(0, t1_ticks - t0_ticks) / float(clk_tck)) / dt) * 100.0 if dt > 0 else 0.0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    return {
        "cpu_pct": round(cpu_pct, 3),
        "rss_mb": round(m["rss_kb"] / 1024.0, 2),
        "pss_mb": round(m["pss_kb"] / 1024.0, 2),
        "priv_dirty_mb": round(m["priv_dirty_kb"] / 1024.0, 2),
        "threads": m["threads"],
    }


def bench_upstream_hot_reload(runs=5):
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QS_NO_RELOAD_POPUP"] = "1"
    samples = []
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "reload.qml")
        open(p, "w").write(REACTIVE_QML)
        proc = subprocess.Popen(
            [UPSTREAM_QS, "--no-color", "-p", p],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        try:
            # Wait for initial load
            for line in proc.stdout:
                if "QS_BENCH_READY" in line or "Configuration Loaded" in line:
                    break
            time.sleep(0.15)
            for i in range(runs):
                tag = f"QS_RELOAD_OK_{i}"
                new_src = REACTIVE_QML.replace("QS_BENCH_READY", tag)
                t0 = time.perf_counter()
                open(p, "w").write(new_src)
                for line in proc.stdout:
                    if tag in line:
                        samples.append((time.perf_counter() - t0) * 1000.0)
                        break
                time.sleep(0.1)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    return {
        "runs": len(samples),
        "median_ms": round(statistics.median(samples), 2) if samples else 0.0,
        "min_ms": round(min(samples), 2) if samples else 0.0,
        "max_ms": round(max(samples), 2) if samples else 0.0,
    }


def inspect_live_upstream_quickshell():
    live = []
    r = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True, text=True)
    for line in r.stdout.splitlines()[1:]:
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        pid_s, args = parts
        if ("quickshell -p " in args or "qs -p " in args) and "python3" not in args:
            pid = int(pid_s)
            m = read_proc_mem(pid)
            live.append({
                "pid": pid,
                "cmd": args,
                "rss_mb": round(m["rss_kb"] / 1024.0, 2),
                "pss_mb": round(m["pss_kb"] / 1024.0, 2),
                "priv_dirty_mb": round(m["priv_dirty_kb"] / 1024.0, 2),
                "threads": m["threads"],
            })
    return live


def main():
    results = {}

    # 1. Binary size & dynamic deps
    results["binaries"] = {
        "osmund_shell_opt3_kb": round(os.path.getsize(BIN_OPT3) / 1024.0, 1),
        "osmund_shell_optz_kb": round(os.path.getsize(BIN_OPTZ) / 1024.0, 1),
        "upstream_quickshell_kb": round(os.path.getsize(UPSTREAM_QS) / 1024.0, 1),
        "osmund_shell_ldd_libs": count_ldd(BIN_OPT3),
        "upstream_quickshell_ldd_libs": count_ldd(UPSTREAM_QS),
    }

    with tempfile.TemporaryDirectory() as d:
        min_qml = os.path.join(d, "reactive.qml")
        bar_qml = os.path.join(d, "bar.qml")
        ppm_out = os.path.join(d, "bar.ppm")
        empty_xdg = os.path.join(d, "empty_xdg")
        active_xdg = os.path.join(d, "active_xdg")
        os.makedirs(empty_xdg, exist_ok=True)
        os.makedirs(os.path.join(active_xdg, "obuntu", "computer"), exist_ok=True)
        open(os.path.join(active_xdg, "obuntu", "computer", "hud.json"), "w").write(
            '{"active":true,"status":"active","step":2,"max_steps":10,"caption":"Benchmark","owner":"pilot"}'
        )
        open(min_qml, "w").write(REACTIVE_QML)
        open(bar_qml, "w").write(BAR_QML)

        # 2. Cold startup head-to-head
        results["cold_start"] = {
            "osmund_reactive": bench_osmund_cold_start(BIN_OPT3, min_qml, runs=10),
            "upstream_reactive": bench_upstream_cold_start(min_qml, runs=7),
            "osmund_bar": bench_osmund_cold_start(BIN_OPT3, bar_qml, runs=10),
            "osmund_real_shell_qml": bench_osmund_cold_start(BIN_OPT3, os.path.join(OSMUND_QML_DIR, "shell.qml"), runs=10),
            "osmund_real_topbar_qml": bench_osmund_cold_start(BIN_OPT3, os.path.join(OSMUND_QML_DIR, "panels/TopBar.qml"), runs=10),
            "osmund_real_computer_overlay": bench_osmund_cold_start(BIN_OPT3, os.path.join(OSMUND_QML_DIR, "overlays/ComputerOverlay.qml"), runs=10),
        }

        # 3. Idle & active resident memory (smaps_rollup)
        results["memory"] = {
            "osmund_shell_qml_idle": bench_osmund_idle_mem(BIN_OPT3, os.path.join(OSMUND_QML_DIR, "shell.qml"), {"XDG_RUNTIME_DIR": empty_xdg}),
            "osmund_topbar_active": bench_osmund_idle_mem(BIN_OPT3, os.path.join(OSMUND_QML_DIR, "panels/TopBar.qml"), {"XDG_RUNTIME_DIR": empty_xdg}),
            "osmund_computer_overlay_idle": bench_osmund_idle_mem(BIN_OPT3, os.path.join(OSMUND_QML_DIR, "overlays/ComputerOverlay.qml"), {"XDG_RUNTIME_DIR": empty_xdg}),
            "osmund_computer_overlay_active": bench_osmund_idle_mem(BIN_OPT3, os.path.join(OSMUND_QML_DIR, "overlays/ComputerOverlay.qml"), {"XDG_RUNTIME_DIR": active_xdg}),
            "live_upstream_instances": inspect_live_upstream_quickshell(),
        }

        # 4. In-process nanosecond microbenchmarks (parse, bind, layout, SIMD render, hot-reload)
        r_bench = subprocess.run([BIN_OPT3, "--bench-suite"], capture_output=True, text=True, check=True)
        results["microbench"] = json.loads(r_bench.stdout.strip())

        # 5. Upstream Quickshell live hot-reload latency
        results["upstream_hot_reload"] = bench_upstream_hot_reload(runs=5)

        # 6. Visual PPM verification on bar.qml
        subprocess.run([BIN_OPT3, "--eval-once", "-p", bar_qml, "--dump-ppm", ppm_out], check=True, capture_output=True)
        ppm_bytes = open(ppm_out, "rb").read()
        results["visual_verify"] = {
            "ppm_bytes": len(ppm_bytes),
            "valid_p6_header": ppm_bytes.startswith(b"P6\n1920 24\n255\n"),
            "distinct_colors_sampled": len(set(ppm_bytes[15 + i:15 + i + 3] for i in range(0, min(len(ppm_bytes) - 18, 30000), 3))),
        }

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
