# OSmund Shell (`osmund-shell`)

Pure-Bloodlang, **zero-`unsafe`** drop-in replacement for **Quickshell** with native **QML & ECMAScript compatibility**, built for [OSmund](https://osmund.uk).

## Highlights

- **100% OSmund QML & JS Parity** — Parses all **75 OSmund files (72 `.qml` + 3 `.js`, 1.88 MB, 4,271 QML objects)** and all **5 `qml-smoke` harness files with 0 errors**, and boots all **5 OSmund entrypoints** (`shell.qml` + deferred `Late.qml`, `center.qml`, `security-center.qml`, `setup-gui.qml`, `spacedock/shell.qml`).
- **Full Quickshell & QML Runtime Surface** — `ShellRoot`, `PanelWindow` (`zwlr_layer_shell_v1` + `WlrLayershell` + click-through `Region` masks), `PopupWindow` & `FloatingWindow` (`xdg_toplevel`), `FileView` (live `watchChanges` for `hud.json`/`shell.json`), `Process` (`StdioCollector`, `SplitParser`), `Timer`, `IpcHandler` (`ipc show`/`call`/`prop`, including `UiDescribe.qml`), `Variants`, `Repeater`, `LazyLoader` (deferred `active`/`loading`), `Loader`, `Connections`, `signals`, `Component.onCompleted`, inline `component`, `RowLayout`/`ColumnLayout`/`GridLayout`/`Flow`/`anchors`, `TextMetrics`, `Keys` + hover input, `qmldir` module namespaces (`qs.Commons`), `.pragma library` JS modules (`BatteryHelper.js`, `RichTextRender.js`, `SpotlightHelpers.js`), ECMAScript regex engine (backtracking, lookaheads, `\uXXXX`, `\b`, `{m,n}`, callback `replace`), and real Linux backends for `DesktopEntries`, `Quickshell.iconPath`, `UPower`, `Pipewire`, `Bluetooth`, and `Hyprland` (`activeworkspace`, `workspaces`, `toplevels`).
- **Zero `unsafe` in Bloodlang** — Verified automatically by `make check-unsafe` (0 `unsafe` blocks and 0 `std.Unsafe` references across `src/*.blood`).
- **Decisively Faster & Lighter than Upstream C++/Qt6 Quickshell `0.3.2`:**

| Metric | `osmund-shell` (Bloodlang) | Upstream `quickshell 0.3.2` | Improvement |
|---|---:|---:|---:|
| Binary size (`--opt z` / `--opt 3`) | **871 KB** / **1.28 MB** | **10.82 MB** | **8.5× – 12.7× smaller** |
| Dynamic shared libs (`ldd`) | **7** | **97** | **13.9× fewer** |
| OS threads at runtime | **1** | **3 – 26** | **3× – 26× fewer** |
| Cold startup (`reactive.qml`, wall median) | **2.28 ms** (0.38 ms internal) | **48.30 ms** | **21.2× faster** |
| Memory (`reactive.qml` RSS) | **3.70 MB** | **49.53 MB** | **13.4× less RAM** |
| Memory (`security-center.qml` RSS) | **4.75 MB** | **36.57 MB** (11 threads) | **7.7× less RAM** |
| Memory (`shell.qml` frame 0 / full 23-overlay live) | **6.46 MB** / **32.98 MB** | **178.94 MB** (26 threads) | **5.4× – 27.7× less RAM** |
| Zero-alloc reactive binding (`@budget`) | **351 ns** p50 / **692 ns** p99 | — | **2.85M updates/sec** |
| Zero-alloc QML layout (`@budget`) | **233 ns** p50 / **280 ns** p99 | — | **4.29M frames/sec** |
| Zero-alloc AVX2 SIMD TopBar render (`@budget`) | **8.55 µs** full / **664 ns** delta p50 | — | **117k full / 1.51M delta fps** |
| Full `shell.qml` hot-reload | **4.40 ms** p50 | — | Deterministic rebuild |

See [BENCHMARK.md](BENCHMARK.md) for the full methodology, hardware details, all 5 entrypoint profiles, and fairness notes.

## Architecture

| Module | Responsibility |
|---|---|
| `src/intern.blood` | Dense `u32` `SymId` string interner with pre-interned hot QML/Quickshell property IDs |
| `src/lexer.blood` | AVX2 `std.simd.u8x32` zero-allocation QML & ECMAScript tokenizer (comments, pragmas, regexes, templates, arrow fns) |
| `src/ast.blood` & `src/parser.blood` | Flat arena-backed QML + Pratt JS AST & recursive-descent parser (100% pass on all 75 OSmund files + 5 `qml-smoke` files) |
| `src/regex.blood` | Pure safe ECMAScript regex engine (`^`/`$`, `\b`/`\B`, `\uXXXX`/`\xXX`, character classes, `{m,n}`, lazy quantifiers, lookaheads, continuation-stack backtracking, capture groups, callback `replace`) |
| `src/services.blood` | Pure safe Linux/Freedesktop service backends (`DesktopEntries` `.desktop` scanner, `Quickshell.iconPath`, `/sys/class/power_supply` `UPower.displayDevice`, `qmldir` manifest parser) |
| `src/value.blood` | Tagged `QmlVal` runtime, `ValueHeap`, CSS/Qt ARGB8888 color engine, `JSON.parse`/`stringify`, `Qt.formatDateTime` |
| `src/reactive.blood` | Arena-backed `SceneNode` graph with inline hot fields, constant-literal binding elision, dependency-tracked reactive bindings, JS evaluator, recursive component hydration, signals/`Connections`, and Quickshell builtins |
| `src/layout.blood` | Iterative QML `PanelWindow`/`FloatingWindow`/`PopupWindow`/`anchors`/`RowLayout`/`ColumnLayout`/`GridLayout`/`Flow` engine verified with `@budget(max_heap_allocs: 0)` |
| `src/render.blood` | AVX2 `std.simd.u32x8` ARGB8888 software renderer, `fb_zeroed` zero-page preservation, compact 5×7 pixel font, per-node dirty-region damage tracker & PPM dumper |
| `src/runtime.blood` | Multi-file component, `qmldir` singleton & `LazyLoader` hydration, `FileView` watcher, QML hot-reload, `Process` runner, Unix-socket IPC server/client, Hyprland IPC & Wayland presentation |
| `src/wl_ffi.blood` & `csrc/wl_client_bridge.{h,c}` | Safe `extern service WaylandClient` bridge for `zwlr_layer_shell_v1`, `xdg_wm_base`, click-through `wl_region` input masks, double-buffered `memfd` `wl_shm`, `wl_output`, and `wl_seat` |
| `src/main.blood` | Drop-in Quickshell CLI (`-p`, `-c`, `ipc show`, `ipc call`, `ipc prop`, `list`, `kill`, `--headless`, `--check-qml`, `--eval-once`, `--bench-suite`, `--dump-ppm`) |

## Build, Test, Install & Benchmark

Requires Bloodlang `0.0.26` (`blood` on `PATH` or `~/.local/opt/blood-0.0.26/blood`), `wayland-scanner`, `libwayland-client`, and `libxkbcommon`.

```bash
# Generate Wayland protocol glue, enforce zero-unsafe check, typecheck & run all 22 tests
make check
make test

# Build release binaries (--opt 3 and size-optimized --opt z)
make build
make build-optz

# Install osmund-shell (or drop-in symlinks for quickshell / qs)
make install
# make install-dropin

# Run reproducible head-to-head benchmark vs upstream /usr/bin/quickshell
make bench
```

## Drop-In CLI Usage

```bash
# Run an existing Quickshell config directly
osmund-shell -p /usr/share/obuntu/quickshell/shell.qml

# Validate an entire QML config tree
osmund-shell --check-qml -p /usr/share/obuntu/quickshell

# Cold-boot headless, render 1st frame, dump PPM, and print JSON telemetry
osmund-shell --eval-once -p /usr/share/obuntu/quickshell/panels/TopBar.qml --dump-ppm /tmp/topbar.ppm

# Communicate with a running instance via Unix-domain socket IPC
osmund-shell ipc show
osmund-shell ipc call shell ready
osmund-shell ipc call ui describe
osmund-shell ipc prop probe status
```
