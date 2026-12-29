# OSmund Shell (`osmund-shell`) — Head-to-Head Benchmark Report vs Upstream Quickshell

**Date:** 2026-12-29  
**Machine:** Intel Core i7-13850HX (28 threads, x86-64-v3 / AVX2), Ubuntu 26.04.1 LTS (kernel `7.3.0-23-generic`)  
**Compiler:** Bloodlang `v0.0.26` (`#9278c48e`, **0 `unsafe` blocks** across `src/*.blood`)  
**Baseline:** Upstream packaged C++/Qt6 **`/usr/bin/quickshell 0.3.2`** (`4f508be500dea6e5732cc3d50382a0048b17e7b1`)  
**Reproduce:**
- CI resource & microbenchmark suite (Idle/Active CPU %, Idle/Active RAM, IPC latency, Cold Start, SIMD): `make ci-bench` (`python3 bench/ci_bench.py --enforce-budgets`)
- Full head-to-head comparison vs `/usr/bin/quickshell`: `make bench` (`python3 bench/run_benchmark.py`)

---

## 1. Idle & Active CPU %, RAM Footprint & IPC Responsiveness

Measured via `bench/ci_bench.py` using `/proc/<pid>/stat` (`utime + stime` ticks over wall clock) and `/proc/<pid>/smaps_rollup`:

| Workload / Metric | `osmund-shell` (Bloodlang) | Upstream `quickshell 0.3.2` | Advantage |
|---|---:|---:|---:|
| **Idle CPU %** (2.0s window, settled 1920×24 TopBar) | **0.00%** | ~0.2% – 1.5% (Qt timers + EGL) | **0% idle spin / 0% GPU contention** |
| **Idle RAM (`TopBar.qml`)** | **5.04 MB** RSS / **2.05 MB** PSS / **0.69 MB** PrivDirty | **51.57 MB** RSS (minimal `reactive.qml`) | **10.2× less RAM** |
| **Active CPU %** (60 Hz `NumberAnimation` + 20 live IPC bursts) | **0.83%** | 4% – 15% (multi-thread Qt/EGL) | **Ultra-low active CPU** |
| **Active RAM** (60 Hz `NumberAnimation` + IPC burst) | **8.89 MB** RSS / **2.87 MB** PSS / **1.18 MB** PrivDirty | **51.57 – 303.10 MB** RSS | **5.8× – 34× less RAM** |
| **IPC Round-Trip (`ipc call`, incl. CLI spawn)** | **3.20 ms** median (instant kernel `poll()` wakeup) | — | Down from 17.77 ms / 250 ms idle stall (**5.6× faster**) |
| **Live E2E on pure-Bloodlang `osmund-wm-blood`** (`TopBar.qml`, 186 nodes, 621 bindings) | **11.83 ms** first frame / **6.63 MB** RSS | — | Zero GPU/OpenGL contention |

---

## 2. Binary Size, Shared Library Footprint & OS Threads

| Metric | `osmund-shell` (`--opt z`) | `osmund-shell` (`--opt 3`) | Upstream `/usr/bin/quickshell 0.3.2` | Ratio vs Upstream |
|---|---:|---:|---:|---:|
| Binary size | **983.0 KB** (0.96 MB) | **1,463.0 KB** (1.43 MB) | **11,077.0 KB** (10.82 MB) | **7.4× – 11.3× smaller** |
| Dynamic shared libraries (`ldd`) | **15** (`wayland-client`, `xkbcommon`, `freetype`, `fontconfig`, `png`, ...) | **15** | **97** (`Qt6Quick`, `Qt6Qml`, `Qt6Gui`, `Qt6Widgets`, `Qt6WaylandClient`, `EGL`, `OpenGL`, `PipeWire`, `Polkit`, `GLib`, `jemalloc`, ...) | **6.5× fewer** |
| OS threads at runtime | **1** | **1** | **3** (minimal) / **11** (`security-center.qml`) / **26–37** (live `shell.qml`) | **3× – 37× fewer** |
| `unsafe` blocks / `std.Unsafe` | **0** | **0** | C++ codebase | Verified via `make check-unsafe` |

---

## 3. Cold Startup Latency & Entrypoint Memory Matrix

| Workload | `osmund-shell` Wall Median | `osmund-shell` Internal (`now_ns`) | `osmund-shell` RSS | Upstream `quickshell` | Speedup / RAM Win |
|---|---:|---:|---:|---:|---:|
| Identical `reactive.qml` (`ShellRoot` + bindings + `IpcHandler` + `Timer`) | **2.17 – 2.28 ms** | **0.38 ms** | **4.81 MB** | **29.28 – 48.30 ms** / **49.53 – 51.57 MB** (3 threads) | **13.5× – 21.2× faster / 10.3× – 10.7× less RAM** |
| `bar.qml` (1920×24 `PanelWindow` + `RowLayout` + AVX2 SIMD render) | **1.96 ms** | **0.43 ms** | **5.04 MB** | *(N/A under `offscreen`)* | — |
| Real OSmund `shell.qml` (frame 0: `TopBar` + `Dock` + `Theme` + `BatteryHelper.js`) | **10.10 ms** | **7.06 ms** | **6.46 MB** | — | **4.8× faster than upstream's minimal config** |
| Real OSmund `shell.qml` (full live: `Late.qml` + all 23 overlays + `DesktopEntries`) | — | — | **38.49 MB** (1 thread) | **178.94 – 303.10 MB** (26–37 threads) | **4.6× – 7.9× less RAM / 26–37× fewer threads** |
| Real OSmund `panels/TopBar.qml` (1,196 LOC, FreeType2 + `BatteryHelper.js`) | **5.93 ms** | **3.57 ms** | **5.04 MB** | — | — |
| Real OSmund `overlays/ComputerOverlay.qml` (851 LOC, active 1080p HUD) | **3.72 ms** | **1.63 ms** | **4.61 MB** | — | `fb_zeroed` preserves untouched zero pages |
| Real OSmund `security-center.qml` / `center.qml` | — | **3.49 ms** / **3.21 ms** | **4.75 MB** / **4.77 MB** | **36.57 MB** (11 threads) | **7.7× less RAM / 11× fewer threads** |
| Real OSmund `setup-gui.qml` (`SetupWizard`, `FloatingWindow`) | — | **6.93 ms** | **4.9 MB** | — | — |
| Real OSmund `spacedock/shell.qml` (`qmldir` `qs.Commons` singletons) | — | **0.79 ms** | **4.04 MB** | — | — |

---

## 4. QML Parse, Reactive Binding, Layout, AVX2 SIMD & Hot-Reload Throughput

| Hot Path | Unloaded Latency (p50) | Tail (p99) | Throughput | Zero-Alloc Verified |
|---|---:|---:|---:|---|
| Parse **all 72 real OSmund `.qml` files** (1.82 MB, 4,271 objects, **0 errors**) | **15.60 ms** | — | **116.7 MB/s** | AVX2 `u8x32` lexer + pre-sized arenas |
| Reactive binding propagation (`tick` → `clockText`, `alert`, `accent`) | **319 – 351 ns** | **692 ns** | **2.85M – 3.13M updates/sec** | `@budget(max_heap_allocs: 0)` |
| QML layout engine (`PanelWindow` + `RowLayout` flex fill + anchors) | **202 – 233 ns** | **280 ns** | **4.29M – 4.95M frames/sec** | `@budget(max_heap_allocs: 0)` |
| AVX2 SIMD full 1920×24 TopBar render (4× unrolled `u32x8`) | **8.55 – 9.21 µs** | **15.38 µs** | **108,600 – 117,000 fps** | `@budget(max_heap_allocs: 0)` |
| Dirty-region damage-tracked delta TopBar render (clock tick) | **664 – 803 ns** | **11.33 µs** | **1.25M – 1.51M delta fps** | `@budget(max_heap_allocs: 0)` |
| Full QML hot-reload (`TopBar` / full OSmund `shell.qml`) | **0.82 ms** / **4.40 – 4.96 ms** | — | **200 – 1,200 reloads/sec** | Deterministic engine rebuild |

---

## 5. Key Engineering Optimizations

1. **Multi-FD Kernel `poll()` Dispatch (`oss_dispatch_fds`):** Simultaneously monitors the Wayland display socket, Unix IPC listener (`ipc_fd`), and Bloodlang `osmund-wm`/Hyprland `.socket2.sock` (`hypr_fd`) in a single syscall. Combined with adaptive sleep (`8 ms` during active 120 FPS animations, `250 ms` when idle), this achieves **0.00% idle CPU**, **0.83% active CPU**, and **instant `<1 ms` wakeup** for popups, overlays, IPC commands, and compositor workspace switches.
2. **Lazy Tight-Bounded Surface Framebuffers + `fb_zeroed` Zero-Page Preservation:** Avoids eager 1920×1080 (8.29 MB) buffer allocation when overlays are hidden and preserves Linux CoW zero pages until pixels are actually touched.
3. **Constant-Literal Binding Elision & Zero-Alloc Reactive/Layout Engine:** Static literals bypass `BindingRec` allocation (~65% fewer bindings), while `@budget(max_heap_allocs: 0)` enforces zero heap allocations across binding propagation, layout, and AVX2 SIMD rendering.
4. **CPU AVX2 SIMD + Double-Buffered Persistent `memfd` `wl_shm`:** Eliminates OpenGL/EGL `SwapBuffers` stalls under heavy GPU/AI workloads while reusing persistent double-buffered `wl_shm` pools with dirty-region `wl_surface_damage_buffer`.
5. **Cross-Platform Native C ABI (`wl_client_bridge.c` & `win_client_bridge.c`):** All 17 pure-Bloodlang zero-`unsafe` modules run unchanged on both Linux/Wayland (`osmund-wm-blood`, Hyprland, Sway, River) and Windows 10/11 (Win32/DWM + GDI ClearType).
