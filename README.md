# OSmund Shell (`osmund-shell`)

Pure-Bloodlang, **zero-`unsafe`** drop-in replacement for **Quickshell** with native **QML & ECMAScript compatibility**, built for [OSmund](https://osmund.uk).

## Highlights

- **Direct QML & Quickshell Compatibility** — Parses all **72 real OSmund `.qml` files and 3 `.js` helper modules (1.87 MB, 4,271 QML objects) with 0 errors**, and executes `ShellRoot`, `PanelWindow` (`zwlr_layer_shell_v1`), `PopupWindow`, `FloatingWindow`, `Region`, `FileView` (with `watchChanges` + live `hud.json` / `shell.json` updates), `Process` (`StdioCollector`, `SplitParser`), `Timer`, `IpcHandler`, `Variants`, `Repeater`, `LazyLoader`, `Loader`, `RowLayout` / `ColumnLayout`, `anchors`, `Singleton` (`Theme.qml`, `FocusGuard.qml`), and `.pragma library` JS modules (`BatteryHelper.js`, `RichTextRender.js`, `SpotlightHelpers.js`).
- **Zero `unsafe` in Bloodlang** — Verified automatically by `make check-unsafe` (0 `unsafe` blocks and 0 `std.Unsafe` references across `src/*.blood`).
- **Decisively Faster & Lighter than Upstream C++/Qt6 Quickshell `0.3.2`:**

| Metric | `osmund-shell` (Bloodlang) | Upstream `quickshell 0.3.2` | Improvement |
|---|---:|---:|---:|
| Binary size (`--opt z` / `--opt 3`) | **767 KB** / **1.15 MB** | **10.82 MB** | **9.4× – 14.4× smaller** |
| Dynamic shared libs (`ldd`) | **7** | **97** | **13.9× fewer** |
| OS threads at runtime | **1** | **3 – 29** | **3× – 29× fewer** |
| Cold startup (`reactive.qml`, wall median) | **6.8 – 8.0 ms** (0.63 ms internal) | **130.6 – 181.0 ms** | **16.2× – 26.7× faster** |
| Memory (`reactive.qml` RSS) | **3.52 MB** | **49.17 MB** | **14.0× less RAM** |
| Memory (`shell.qml` idle RSS / PrivDirty) | **4.21 MB** / **0.85 MB** | **197.56 MB** / **165.93 MB** | **46.9× less RSS** (**195× less PrivDirty**) |
| Zero-alloc reactive binding propagation (`@budget`) | **1.28 – 1.79 µs** p50 / **2.76 µs** p99 | — | ~557k – 779k updates/sec |
| Zero-alloc QML layout (`@budget`) | **0.75 – 1.00 µs** p50 / **0.98 µs** p99 | — | ~1.0M – 1.33M frames/sec |
| Zero-alloc AVX2 SIMD TopBar render (`@budget`) | **34.4 µs** full / **2.87 µs** delta p50 | — | ~29k full / ~348k delta fps |
| Hot-reload (`shell.qml`) | **3.56 – 6.33 ms** | **11.58 – 18.03 ms** (18-line file) | **1.8× – 3.2× faster** |

See [BENCHMARK.md](BENCHMARK.md) for the full methodology, hardware details, and fairness notes.

## Architecture

| Module | Responsibility |
|---|---|
| `src/intern.blood` | Dense `u32` `SymId` string interner with pre-interned hot QML/Quickshell property IDs |
| `src/lexer.blood` | AVX2 `std.simd.u8x32` zero-allocation QML & ECMAScript tokenizer (comments, pragmas, regexes, templates, arrow fns) |
| `src/ast.blood` & `src/parser.blood` | Flat arena-backed QML + Pratt JS AST & recursive-descent parser (100% pass on all 72 OSmund `.qml` + 3 `.js` files) |
| `src/value.blood` | Tagged `QmlVal` runtime, `ValueHeap`, CSS/Qt ARGB8888 color engine, `JSON.parse`/`stringify`, `Qt.formatDateTime` |
| `src/reactive.blood` | Arena-backed `SceneNode` graph with inline hot fields, dependency-tracked reactive bindings, JS evaluator & Quickshell builtins |
| `src/layout.blood` | Iterative QML `PanelWindow`/`anchors`/`RowLayout`/`ColumnLayout` engine verified with `@budget(max_heap_allocs: 0)` |
| `src/render.blood` | AVX2 `std.simd.u32x8` ARGB8888 software renderer, compact 5×7 pixel font, per-node dirty-region damage tracker & PPM dumper |
| `src/runtime.blood` | Multi-file component & `LazyLoader` hydration, `FileView` watcher, QML hot-reload, `Process` runner, Unix-socket IPC server/client, Hyprland IPC & Wayland presentation |
| `src/wl_ffi.blood` & `csrc/wl_client_bridge.{h,c}` | Safe `extern service WaylandClient` bridge for `zwlr_layer_shell_v1`, `xdg_wm_base`, double-buffered `memfd` `wl_shm`, `wl_output`, and `wl_seat` |
| `src/main.blood` | Drop-in Quickshell CLI (`-p`, `-c`, `ipc show`, `ipc call`, `list`, `kill`, `--headless`, `--check-qml`, `--eval-once`, `--bench-suite`, `--dump-ppm`) |

## Build, Test & Benchmark

Requires Bloodlang `0.0.26` (`blood` on `PATH` or `~/.local/opt/blood-0.0.26/blood`), `wayland-scanner`, `libwayland-client`, and `libxkbcommon`.

```bash
# Generate Wayland protocol glue, enforce zero-unsafe check, typecheck & run all 13 tests
make check
make test

# Build release binaries (--opt 3 and size-optimized --opt z)
make build
make build-optz

# Run reproducible head-to-head benchmark vs upstream /usr/bin/quickshell
make bench
```

## Drop-In CLI Usage

```bash
# Run an existing Quickshell config directly
./build/osmund-shell -p /usr/share/obuntu/quickshell/shell.qml

# Validate an entire QML config tree
./build/osmund-shell --check-qml -p /usr/share/obuntu/quickshell

# Cold-boot headless, render 1st frame, dump PPM, and print JSON telemetry
./build/osmund-shell --eval-once -p /usr/share/obuntu/quickshell/panels/TopBar.qml --dump-ppm /tmp/topbar.ppm

# Communicate with a running instance via Unix-domain socket IPC
./build/osmund-shell ipc show
./build/osmund-shell ipc call shell ready
./build/osmund-shell ipc call expose toggle
```
