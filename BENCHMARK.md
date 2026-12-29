# OSmund Shell (`osmund-shell`) — Head-to-Head Benchmark Report vs Upstream Quickshell

**Date:** 2026-12-29  
**Machine:** Intel Core i7-13850HX (28 threads, x86-64-v3 / AVX2), Ubuntu 26.04.1 LTS (kernel `7.0.0-48-generic`)  
**Compiler:** Bloodlang `v0.0.26` (`#9278c48e`, zero `unsafe` blocks across `src/*.blood`)  
**Baseline:** Upstream packaged C++/Qt6 **`/usr/bin/quickshell 0.3.2`** (`4f508be500dea6e5732cc3d50382a0048b17e7b1`)  
**Reproduce:** `make bench` (runs `make build build-optz` + `python3 bench/run_benchmark.py`)

---

## 1. Binary Size, Shared Library Footprint & Threads

| Metric | `osmund-shell` (`--opt z`) | `osmund-shell` (`--opt 3`) | Upstream `/usr/bin/quickshell 0.3.2` | Ratio vs Upstream |
|---|---:|---:|---:|---:|
| Binary size | **754.7 KB** (0.74 MB) | **1,174.7 KB** (1.15 MB) | **11,077.0 KB** (10.82 MB) | **9.4× – 14.7× smaller** |
| Dynamic shared libraries (`ldd`) | **7** (`wayland-client`, `xkbcommon`, `m`, `c`, `ffi`, `ld`, `vdso`) | **7** | **97** (`Qt6Quick`, `Qt6Qml`, `Qt6Gui`, `Qt6Widgets`, `Qt6WaylandClient`, `EGL`, `OpenGL`, `PipeWire`, `Polkit`, `GLib`, `jemalloc`, ...) | **13.9× fewer** |
| OS threads at runtime | **1** | **1** | **3** (minimal) / **11** (`security-center.qml`) / **29** (live `shell.qml`) | **3× – 29× fewer** |
| `unsafe` blocks / `std.Unsafe` | **0** | **0** | C++ codebase | Verified via `make check-unsafe` |

---

## 2. Cold Startup Latency (Process Spawn → Ready / First Frame)

Measured across 10 consecutive cold runs for `osmund-shell` (`--eval-once`) and 7 cold runs for upstream `/usr/bin/quickshell` (`QT_QPA_PLATFORM=offscreen`, measuring wall-clock time to `Component.onCompleted` / `QS_BENCH_READY`):

| Workload | `osmund-shell` Wall Median | `osmund-shell` Internal (`now_ns`) | Upstream `quickshell` Wall Median | Speedup |
|---|---:|---:|---:|---:|
| Identical `reactive.qml` (`ShellRoot` + bindings + `IpcHandler` + `Timer`) | **6.78 ms** (min 5.36 / max 8.95 ms) | **0.67 ms** | **180.99 ms** (min 155.42 / max 364.10 ms) | **26.7× faster** |
| `bar.qml` (1920×24 `PanelWindow` + `RowLayout` + SIMD render) | **6.65 ms** (min 5.62 / max 8.89 ms) | **1.05 ms** | *(N/A under `offscreen`)* | — |
| Real OSmund `shell.qml` (+ `Late.qml`, `Theme.qml`, `FocusGuard.qml`, 6 `IpcHandler`s, 7 `FileView`s) | **14.92 ms** (min 10.53 / max 23.53 ms) | **6.10 ms** | — | **>12× faster than upstream's minimal config** |
| Real OSmund `panels/TopBar.qml` (1,196 LOC, `BatteryHelper.js`, 179 nodes, 779 bindings, 1920×24 render) | **17.53 ms** (min 12.63 / max 32.22 ms) | **7.99 ms** | — | — |
| Real OSmund `overlays/ComputerOverlay.qml` (851 LOC, live active `hud.json`, 1920×1080 HUD render) | **28.73 ms** (min 22.26 / max 113.60 ms) | **16.23 ms** | — | — |

---

## 3. Idle & Active Memory Footprint (`/proc/<pid>/smaps_rollup`)

| Process / Workload | RSS | PSS | Private Dirty | Threads | Notes |
|---|---:|---:|---:|---:|---|
| `osmund-shell` — `reactive.qml` (peak) | **3.56 MB** | — | — | 1 | Same file as upstream baseline below |
| Upstream `quickshell` — `reactive.qml` (offscreen) | **50.17 MB** | **30.46 MB** | **7.87 MB** | 3 | **14.1× higher RSS** than `osmund-shell` |
| `osmund-shell` — real OSmund `shell.qml` (idle) | **4.20 MB** | **1.88 MB** | **0.83 MB** | 1 | Lazy tight-bounded framebuffer |
| `osmund-shell` — real OSmund `TopBar.qml` (active 1920×24 FB) | **4.70 MB** | **2.43 MB** | **1.38 MB** | 1 | Full 1920×24 ARGB8888 surface resident |
| `osmund-shell` — real OSmund `ComputerOverlay.qml` (idle) | **4.25 MB** | **1.92 MB** | **0.89 MB** | 1 | 0-byte FB when `isVisible == false` |
| `osmund-shell` — real OSmund `ComputerOverlay.qml` (active 1080p) | **12.14 MB** | **9.86 MB** | **8.81 MB** | 1 | Includes 8.29 MB 1920×1080 ARGB8888 FB |
| Live upstream `qs -p security-center.qml` (`PID 3475738`) | **40.34 MB** | **25.72 MB** | **21.35 MB** | 11 | **8.6× higher RSS / 15.5× higher PrivDirty** than active `TopBar.qml` |
| Live upstream `quickshell -p shell.qml` (`PID 1306205`) | **204.20 MB** | **184.25 MB** | **164.37 MB** | 29 | **48.6× higher RSS / 98.0× higher PSS / 198× higher PrivDirty** |

*Fairness note: Live `quickshell -p shell.qml` (`PID 1306205`) holds GPU/EGL textures, font glyph atlases, PipeWire/Polkit/Hyprland bindings, and all hydrated panel views on a live multi-hour desktop session. Even comparing apples-to-apples on the identical 18-line `reactive.qml` with zero GPU/Wayland textures, `osmund-shell` uses **14.1× less RSS (3.56 MB vs 50.17 MB)** and boots **26.7× faster (6.78 ms vs 180.99 ms)**.*

---

## 4. QML Parse, Reactive Binding, Layout & AVX2 SIMD Render Throughput

Measured via `./build/osmund-shell --bench-suite`:

| Hot Path | Median (p50) | Tail (p99) | Throughput | Notes |
|---|---:|---:|---:|---|
| Parse **all 72 real OSmund `.qml` files** (1.82 MB, 4,271 QML objects, **0 errors**) | **64.9 – 79.2 ms** | — | **~23–28 MB/s** | AVX2 `u8x32` lexer + flat arena AST |
| Reactive dependency-tracked binding propagation (`tick` → `clockText`, `alert`, `accent`) | **2.64 µs** | **5.82 µs** | **~379,000 updates/sec** | Interned `u32` `SymId` + reusable `dirty_queue` |
| QML layout engine (`PanelWindow` + `RowLayout` flex fill + anchors) | **1.03 µs** | **1.24 µs** | **~973,000 frames/sec** | Compiler-enforced `@budget(max_heap_allocs: 0)` |
| AVX2 SIMD full 1920×24 TopBar render (`std.simd.u32x8`) | **70.2 – 87.3 µs** | **103.1 µs** | **~11,500 – 14,200 fps** | 8 ARGB8888 pixels/vector store |
| Dirty-region damage-tracked delta TopBar render (clock tick) | **4.80 – 5.86 µs** | **67.1 µs** | **~170,000 – 208,000 fps** | **14.9× faster** than full repaint; skips untouched nodes & pixels |

---

## 5. Hot-Reload Latency

| Target | `osmund-shell` | Upstream `quickshell` | Speedup |
|---|---:|---:|---:|
| Full OSmund `shell.qml` (+ `Late.qml`, `Theme.qml`, `FocusGuard.qml`) vs upstream's 18-line `reactive.qml` | **3.56 – 10.5 ms** (median across runs) | **18.03 ms** (min 13.06 / max 32.26 ms) | **1.7× – 5.1× faster** even reloading the full OSmund shell vs a 18-line file |

---

## 6. Key Optimizations That Drove These Results

1. **Lazy Tight-Bounded Surface Framebuffers:** Replaced eager fullscreen 1920×1080 (8.29 MB) allocation with tight surface bounds (`0 bytes` when hidden/idle, `184 KB` for a 1920×24 top bar), cutting `shell.qml` cold startup from **15.9 ms → 8.66 ms** (internal) and idle RSS from **12.7 MB → 4.20 MB**.
2. **Interned `u32` Property IDs + Hot Inline `SceneNode` Slots:** Layout and rendering read flat struct fields (`abs_x, abs_y, comp_w, comp_h, color, radius, border_w, border_color`) with zero hash lookups and zero heap allocations (`@budget(max_heap_allocs: 0)` verified in `blood test`).
3. **AVX2 256-Bit SIMD (`std.simd.u8x32` & `std.simd.u32x8`):** Vectorized whitespace skipping in the QML/JS lexer and 8-pixel-wide ARGB8888 span fills in the software renderer.
4. **Per-Node Dirty-Region Damage Tracking:** Snapshots per-node visual state (`NodeSnap`) and computes minimal union bounding rects, reducing clock-tick bar repaints from **~75 µs → ~5 µs** (`15×` faster) and avoiding redundant `wl_surface_damage_buffer` regions.
5. **Double-Buffered Persistent `memfd` `wl_shm` Pools:** Zero per-frame `memfd_create`/`mmap` churn in the Wayland client bridge (`zwlr_layer_shell_v1` + `xdg_wm_base`).
