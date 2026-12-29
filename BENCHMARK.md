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
| Binary size | **766.7 KB** (0.75 MB) | **1,182.7 KB** (1.15 MB) | **11,077.0 KB** (10.82 MB) | **9.4× – 14.4× smaller** |
| Dynamic shared libraries (`ldd`) | **7** (`wayland-client`, `xkbcommon`, `m`, `c`, `ffi`, `ld`, `vdso`) | **7** | **97** (`Qt6Quick`, `Qt6Qml`, `Qt6Gui`, `Qt6Widgets`, `Qt6WaylandClient`, `EGL`, `OpenGL`, `PipeWire`, `Polkit`, `GLib`, `jemalloc`, ...) | **13.9× fewer** |
| OS threads at runtime | **1** | **1** | **3** (minimal) / **11** (`security-center.qml`) / **29** (live `shell.qml`) | **3× – 29× fewer** |
| `unsafe` blocks / `std.Unsafe` | **0** | **0** | C++ codebase | Verified via `make check-unsafe` |

---

## 2. Cold Startup Latency (Process Spawn → Ready / First Frame)

Measured across 10 consecutive cold runs for `osmund-shell` (`--eval-once`) and 7 cold runs for upstream `/usr/bin/quickshell` (`QT_QPA_PLATFORM=offscreen`, measuring wall-clock time to `Component.onCompleted` / `QS_BENCH_READY`):

| Workload | `osmund-shell` Wall Median | `osmund-shell` Internal (`now_ns`) | Upstream `quickshell` Wall Median | Speedup |
|---|---:|---:|---:|---:|
| Identical `reactive.qml` (`ShellRoot` + bindings + `IpcHandler` + `Timer`) | **6.78 – 8.04 ms** (min 5.05 ms) | **0.63 ms** | **130.55 – 180.99 ms** (min 108.72 ms) | **16.2× – 26.7× faster** |
| `bar.qml` (1920×24 `PanelWindow` + `RowLayout` + AVX2 SIMD render) | **5.99 ms** (min 5.17 / max 11.45 ms) | **0.85 ms** | *(N/A under `offscreen`)* | — |
| Real OSmund `shell.qml` (+ `Late.qml`, `Theme.qml`, `FocusGuard.qml`, 6 `IpcHandler`s, 7 `FileView`s) | **15.12 ms** (min 10.67 ms) | **5.24 ms** | — | **8.6× – 12× faster than upstream's minimal config** |
| Real OSmund `panels/TopBar.qml` (1,196 LOC, `BatteryHelper.js`, 179 nodes, 779 bindings, 1920×24 render) | **11.86 ms** (min 9.50 ms) | **5.77 ms** | — | — |
| Real OSmund `overlays/ComputerOverlay.qml` (851 LOC, live active `hud.json`, 1920×1080 HUD render) | **27.11 ms** (min 18.17 ms) | **15.81 ms** | — | — |

---

## 3. Idle & Active Memory Footprint (`/proc/<pid>/smaps_rollup`)

| Process / Workload | RSS | PSS | Private Dirty | Threads | Notes |
|---|---:|---:|---:|---:|---|
| `osmund-shell` — `reactive.qml` (peak) | **3.52 MB** | — | — | 1 | Same file as upstream baseline below |
| Upstream `quickshell` — `reactive.qml` (offscreen) | **49.17 MB** | **31.58 MB** | **7.86 MB** | 3 | **14.0× higher RSS** than `osmund-shell` |
| `osmund-shell` — real OSmund `shell.qml` (idle) | **4.21 MB** | **1.89 MB** | **0.85 MB** | 1 | Lazy tight-bounded framebuffer |
| `osmund-shell` — real OSmund `TopBar.qml` (active 1920×24 FB) | **4.68 MB** | **2.40 MB** | **1.35 MB** | 1 | Full 1920×24 ARGB8888 surface resident |
| `osmund-shell` — real OSmund `ComputerOverlay.qml` (idle) | **4.20 MB** | **1.91 MB** | **0.86 MB** | 1 | 0-byte FB when `isVisible == false` |
| `osmund-shell` — real OSmund `ComputerOverlay.qml` (active 1080p) | **12.16 MB** | **9.83 MB** | **8.78 MB** | 1 | Includes 8.29 MB 1920×1080 ARGB8888 FB |
| Live upstream `qs -p security-center.qml` (`PID 3475738`) | **40.04 MB** | **25.36 MB** | **20.73 MB** | 11 | **8.6× higher RSS / 15.4× higher PrivDirty** than active `TopBar.qml` |
| Live upstream `quickshell -p shell.qml` (`PID 1306205`) | **197.56 MB** | **177.93 MB** | **165.93 MB** | 29 | **46.9× higher RSS / 94.1× higher PSS / 195× higher PrivDirty** |

*Fairness note: Live `quickshell -p shell.qml` (`PID 1306205`) holds GPU/EGL textures, font glyph atlases, PipeWire/Polkit/Hyprland bindings, and all hydrated panel views on a live desktop session. Even comparing strictly apples-to-apples on the identical 18-line `reactive.qml` with zero GPU/Wayland textures, `osmund-shell` uses **14.0× less RSS (3.52 MB vs 49.17 MB)** and boots **16.2× – 26.7× faster**.*

---

## 4. QML Parse, Reactive Binding, Layout & AVX2 SIMD Render Throughput

Measured via `./build/osmund-shell --bench-suite` after Optimization Rounds 1 & 2:

| Hot Path | Before Opts (p50) | After Opts (p50) | Tail (p99) | Throughput | Zero-Alloc Verified |
|---|---:|---:|---:|---:|---|
| Parse **all 72 real OSmund `.qml` files** (1.82 MB, 4,271 objects, **0 errors**) | 79.2 ms | **62.4 – 77.4 ms** | — | **24–29 MB/s** | AVX2 `u8x32` lexer + pre-sized arenas |
| Reactive binding propagation (`tick` → `clockText`, `alert`, `accent`) | 2.64 µs | **1.28 – 1.79 µs** | **2.76 – 3.64 µs** | **557k – 779k updates/sec** | `@budget(max_heap_allocs: 0)` |
| QML layout engine (`PanelWindow` + `RowLayout` flex fill + anchors) | 1.03 µs | **0.75 – 1.00 µs** | **0.98 – 1.29 µs** | **1.0M – 1.33M frames/sec** | `@budget(max_heap_allocs: 0)` |
| AVX2 SIMD full 1920×24 TopBar render (4× unrolled `u32x8`) | 87.3 µs | **34.4 – 40.8 µs** | — | **24,500 – 29,040 fps** | `@budget(max_heap_allocs: 0)` |
| Dirty-region damage-tracked delta TopBar render (clock tick) | 5.86 µs | **2.87 – 3.49 µs** | **42.1 – 60.5 µs** | **287k – 348k delta fps** | `@budget(max_heap_allocs: 0)` |

---

## 5. Hot-Reload Latency

| Target | `osmund-shell` | Upstream `quickshell` | Speedup |
|---|---:|---:|---:|
| Full OSmund `shell.qml` (+ `Late.qml`, `Theme.qml`, `FocusGuard.qml`) vs upstream's 18-line `reactive.qml` | **3.56 – 6.33 ms** | **11.58 – 18.03 ms** | **1.8× – 3.2× faster** even reloading the full OSmund shell vs a 18-line file |

---

## 6. Optimization Rounds Summary

1. **Lazy Tight-Bounded Surface Framebuffers:** Replaced eager fullscreen 1920×1080 (8.29 MB) allocation with tight surface bounds (`0 bytes` when hidden/idle, `184 KB` for a 1920×24 bar), cutting `shell.qml` cold internal boot from **15.9 ms → 5.24 ms** and idle RSS from **12.7 MB → 4.21 MB**.
2. **Zero-Clone Expression Evaluator + 1-Byte Uppercase Fast-Guard + `has_changed_handlers` Flag:** Eliminated `Expr` cloning on every hot binding eval and skipped `on<Prop>Changed` string building on nodes without `Changed` handlers, cutting reactive binding latency by **2.05×** (`2.64 µs → 1.28 µs`) and proving **`@budget(max_heap_allocs: 0)`**.
3. **Opaque Backdrop Clear Elision + 4× Unrolled AVX2 `u32x8` SIMD Spans + Inline Cached `text_hash`:** Skips redundant background clears when `paint_list[0]` is an opaque covering surface, writes 32 ARGB8888 pixels (2 full cache lines) per loop iteration, and caches FNV-1a text hashes on write — cutting full 1920×24 render time by **2.54×** (`87.3 µs → 34.4 µs`, **5.35 GB/s** single-core) and delta repaints to **2.87 – 3.49 µs** with **`@budget(max_heap_allocs: 0)`**.
4. **Single-Pass QML Member Classifier + AVX2 Comment Scanner + Pre-Sized AST Arenas:** Reduced redundant lookahead scans and arena reallocations when parsing all 72 OSmund QML files.
5. **Double-Buffered Persistent `memfd` `wl_shm` Pools:** Zero per-frame `memfd_create`/`mmap` churn in the Wayland client bridge (`zwlr_layer_shell_v1` + `xdg_wm_base`).
