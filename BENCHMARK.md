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
| Binary size | **870.7 KB** (0.85 MB) | **1,310.7 KB** (1.28 MB) | **11,077.0 KB** (10.82 MB) | **8.5× – 12.7× smaller** |
| Dynamic shared libraries (`ldd`) | **7** (`wayland-client`, `xkbcommon`, `m`, `c`, `ffi`, `ld`, `vdso`) | **7** | **97** (`Qt6Quick`, `Qt6Qml`, `Qt6Gui`, `Qt6Widgets`, `Qt6WaylandClient`, `EGL`, `OpenGL`, `PipeWire`, `Polkit`, `GLib`, `jemalloc`, ...) | **13.9× fewer** |
| OS threads at runtime | **1** | **1** | **3** (minimal) / **11** (`security-center.qml`) / **26–29** (live `shell.qml`) | **3× – 29× fewer** |
| `unsafe` blocks / `std.Unsafe` | **0** | **0** | C++ codebase | Verified via `make check-unsafe` |

---

## 2. Cold Startup Latency (Process Spawn → Ready / First Frame)

Measured across 10 consecutive cold runs for `osmund-shell` (`--eval-once`) and 7 cold runs for upstream `/usr/bin/quickshell` (`QT_QPA_PLATFORM=offscreen`, measuring wall-clock time to `Component.onCompleted` / `QS_BENCH_READY`):

| Workload | `osmund-shell` Wall Median | `osmund-shell` Internal (`now_ns`) | Upstream `quickshell` Wall Median | Speedup |
|---|---:|---:|---:|---:|
| Identical `reactive.qml` (`ShellRoot` + bindings + `IpcHandler` + `Timer`) | **2.28 ms** (min 2.21 ms) | **0.38 ms** | **48.30 ms** (min 34.33 ms; 130–181 ms under load) | **21.2× faster** |
| `bar.qml` (1920×24 `PanelWindow` + `RowLayout` + AVX2 SIMD render) | **1.96 ms** (min 1.73 ms) | **0.43 ms** | *(N/A under `offscreen`)* | — |
| Real OSmund `shell.qml` (frame 0: `TopBar` + `Dock` + `Theme` + `BatteryHelper.js`, 287 nodes, 810 reactive bindings) | **10.10 ms** (min 6.93 ms) | **7.06 ms** | — | **4.8× faster than upstream's 18-line minimal config** |
| Real OSmund `panels/TopBar.qml` (1,196 LOC, `BatteryHelper.js`, 1920×24 render) | **5.93 ms** (min 4.47 ms) | **3.57 ms** | — | — |
| Real OSmund `overlays/ComputerOverlay.qml` (851 LOC, live active `hud.json`, 1920×1080 HUD) | **3.72 ms** (min 2.75 ms) | **1.63 ms** | — | — |
| Real OSmund `center.qml` (`EnterpriseCenter` hydrated, 3 `IpcHandler`s) | — | **3.21 ms** | — | — |
| Real OSmund `security-center.qml` (`SecurityCenter` hydrated, 3 `IpcHandler`s) | — | **3.49 ms** | — | — |
| Real OSmund `setup-gui.qml` (`SetupWizard` hydrated, `FloatingWindow`, 150 nodes) | — | **6.93 ms** | — | — |
| Real OSmund `spacedock/shell.qml` (`qmldir` `qs.Commons` singletons + `FileView`s) | — | **0.79 ms** | — | — |

---

## 3. Idle & Active Memory Footprint (`/proc/<pid>/smaps_rollup`)

| Process / Workload | RSS | PSS | Private Dirty | Threads | Notes |
|---|---:|---:|---:|---:|---|
| `osmund-shell` — `reactive.qml` (peak) | **3.70 MB** | — | — | 1 | Identical file to upstream baseline below |
| Upstream `quickshell` — `reactive.qml` (offscreen) | **49.53 MB** | **33.07 MB** | **7.88 MB** | 3 | **13.4× higher RSS** than `osmund-shell` |
| `osmund-shell` — `spacedock/shell.qml` | **4.04 MB** | — | — | 1 | Full `qs.Commons` `qmldir` singletons hydrated |
| `osmund-shell` — `ComputerOverlay.qml` (idle) | **4.37 MB** | **2.19 MB** | **0.92 MB** | 1 | 0-byte FB when `isVisible == false` |
| `osmund-shell` — `ComputerOverlay.qml` (active 1080p) | **4.61 MB** | **2.42 MB** | **1.09 MB** | 1 | `fb_zeroed` preserves untouched zero pages |
| `osmund-shell` — `security-center.qml` / `center.qml` | **4.75 MB** / **4.77 MB** | — | — | 1 | **7.7× less RSS** than live upstream `security-center.qml` |
| `osmund-shell` — `TopBar.qml` (active 1920×24 FB) | **4.99 MB** | **2.73 MB** | **1.50 MB** | 1 | Full 1920×24 ARGB8888 surface resident |
| `osmund-shell` — `shell.qml` (cold frame 0: `TopBar` + `Dock`) | **6.46 MB** | — | — | 1 | Before 16ms `Timer` triggers `Late.qml` |
| `osmund-shell` — `shell.qml` (full live: `Late.qml` + all 23 overlays + `DesktopEntries`) | **32.98 MB** | **30.73 MB** | **29.54 MB** | 1 | All 23 IPC targets + `UiDescribe` + `.desktop` scan live |
| Live upstream `qs -p security-center.qml` (`PID 3475738`) | **36.57 MB** | **24.22 MB** | **20.92 MB** | 11 | **7.7× higher RSS / 11× more threads** |
| Live upstream `quickshell -p shell.qml` (`PID 1306205`) | **178.94 MB** | **163.29 MB** | **157.45 MB** | 26 | **5.4× higher RSS / 5.3× higher PrivDirty / 26× more threads** (even vs full 23-overlay `Late.qml`) |

*Fairness note: Live `quickshell -p shell.qml` (`PID 1306205`) holds GPU/EGL textures and font glyph atlases on a live Wayland session. Comparing strictly apples-to-apples on the identical 18-line `reactive.qml` with zero GPU/Wayland textures, `osmund-shell` uses **13.4× less RSS (3.70 MB vs 49.53 MB)** and boots **21.2× faster (2.28 ms vs 48.30 ms)**.*

---

## 4. QML Parse, Reactive Binding, Layout & AVX2 SIMD Render Throughput

Measured via `./build/osmund-shell --bench-suite` (plus `--check-qml` across all 75 OSmund files + 5 `qml-smoke` files):

| Hot Path | Latency (p50) | Tail (p99) | Throughput | Zero-Alloc Verified |
|---|---:|---:|---:|---|
| Parse **all 72 real OSmund `.qml` files** (1.82 MB, 4,271 objects, **0 errors**) | **15.60 ms** | — | **116.7 MB/s** | AVX2 `u8x32` lexer + pre-sized arenas |
| Parse **all 75 OSmund `.qml`+`.js` files** (`--check-qml` CLI, 1.88 MB, **0 errors**) | **38.83 ms** (wall incl. disk IO) | — | **48.3 MB/s** | + 5/5 `qml-smoke` files in 2.34 ms |
| Reactive binding propagation (`tick` → `clockText`, `alert`, `accent`) | **351 ns** | **692 ns** | **2.85M updates/sec** | `@budget(max_heap_allocs: 0)` |
| QML layout engine (`PanelWindow` + `RowLayout` flex fill + anchors) | **233 ns** | **280 ns** | **4.29M frames/sec** | `@budget(max_heap_allocs: 0)` |
| AVX2 SIMD full 1920×24 TopBar render (4× unrolled `u32x8`) | **8.55 µs** | **15.38 µs** | **117,000 fps** | `@budget(max_heap_allocs: 0)` |
| Dirty-region damage-tracked delta TopBar render (clock tick) | **664 ns** | **11.33 µs** | **1.51M delta fps** | `@budget(max_heap_allocs: 0)` |
| Full OSmund `shell.qml` hot-reload (`TopBar` + `Dock` + `Theme` + `BatteryHelper.js`) | **4.40 ms** | — | **227 reloads/sec** | Deterministic engine rebuild |

---

## 5. Optimization Rounds Summary

1. **Lazy Tight-Bounded Surface Framebuffers + `fb_zeroed` Zero-Page Preservation:** Eliminates eager 1920×1080 (8.29 MB) buffer allocation when idle/hidden and skips redundant `clear_rect_simd(..., 0x00000000)` on freshly allocated buffers — preserving Linux copy-on-write zero pages and cutting active `ComputerOverlay.qml` RSS from **12.32 MB → 4.61 MB** and `shell.qml` first-frame render from **17.77 ms → 227 µs**.
2. **Constant-Literal Binding Elision:** Static literal property assignments (`Bool`, `Number`, `Str`, `Null`, `Undefined`, `RegExp`) apply directly without allocating `BindingRec`s or queuing dirty-graph evaluations, eliminating ~65% of binding overhead across `shell.qml` and `Late.qml`.
3. **True `LazyLoader` Deferred Hydration (`active || loading` + `poll_lazy_loaders`) & Deduplicated `qmldir` Singletons:** Matches Quickshell's exact deferred boot lifecycle (`TopBar` + `Dock` paint frame 0 in **7.06 ms / 6.46 MB**, then `Timer` triggers `later.loading = true` to hydrate `Late.qml`), deduplicates `qmldir` singletons across component imports, caches component path resolution, and loads `DesktopEntries` lazily on first access.
4. **Zero-Clone Expression Evaluator + O(1) `bound_syms` + 1-Byte Uppercase Fast-Guard + `has_changed_handlers` Flag:** Cuts reactive binding latency to **351 ns p50** (`@budget(max_heap_allocs: 0)`) and eliminates O(N×B) scans during component hydration.
5. **Opaque Backdrop Clear Elision + 4× Unrolled AVX2 `u32x8` SIMD Spans + Inline Cached `text_hash`:** Writes 32 ARGB8888 pixels per iteration (**8.55 µs** full 1920×24 render, **664 ns** damage delta, `@budget(max_heap_allocs: 0)`).
6. **Double-Buffered Persistent `memfd` `wl_shm` Pools:** Zero per-frame `memfd_create`/`mmap` churn in the Wayland client bridge (`zwlr_layer_shell_v1` + `xdg_wm_base` + `wl_region` click-through input masks).
