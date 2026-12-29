# OSmund Shell (`osmund-shell`)

Pure-Bloodlang, **zero-`unsafe`** drop-in replacement for **Quickshell** with full **QML & ECMAScript compatibility**, **1:1 Hyprland & pure-Bloodlang `osmund-wm` interop**, **native Windows Win32/DWM + GDI ClearType support**, and **0.00% idle CPU / 0% GPU contention** — built as the default desktop shell for [OSmund](https://osmund.uk).

---

## Performance & Footprint Benchmarks (vs Upstream C++/Qt6 Quickshell `0.3.2`)

> **Low footprint never means slow:** `osmund-shell` uses single-syscall kernel `poll()` across Wayland + IPC + compositor events (`0.00%` idle CPU, instant `<1 ms` wakeup), adaptive 120 FPS animation pacing, `@budget(max_heap_allocs: 0)` reactive/layout hot paths, and 4× unrolled AVX2 `u32x8` SIMD software blitting (immune to GPU/OpenGL training contention).
>
> Every pull request automatically runs `bench/ci_bench.py` against `main` and posts a live **PR Performance & Footprint Benchmark comment** covering Idle/Active CPU %, Idle/Active RAM, IPC latency, cold startup, SIMD frame times, hot-reload, and binary size.

| Metric | `osmund-shell` (Bloodlang) | Upstream `quickshell 0.3.2` (C++/Qt6) | Improvement |
|---|---:|---:|---:|
| **Idle CPU %** (settled TopBar) | **0.00%** (adaptive `poll()`) | ~0.2% – 1.5% (Qt timers + EGL) | **0% idle CPU / 0% GPU contention** |
| **Active CPU %** (60 Hz animation + IPC bursts) | **0.83%** (1 thread) | 4% – 15% (multi-thread Qt/EGL) | **Ultra-light active draw** |
| **Idle RAM (`TopBar` RSS / PSS / PrivDirty)** | **5.04 MB** / **2.05 MB** / **0.69 MB** | **51.57 MB** (minimal `reactive.qml`) | **10.2× less RAM** |
| **Active RAM (60 Hz anim + IPC burst)** | **8.89 MB** RSS / **2.87 MB** PSS | **51.57 – 303.10 MB** | **5.8× – 34× less RAM** |
| **Full 23-overlay `shell.qml` RAM (live)** | **6.46 MB** (frame 0) / **38.49 MB** (all 23 overlays) | **178.9 – 303.1 MB** (26–37 threads) | **4.6× – 7.9× less RAM** |
| **Cold startup (`reactive.qml`, wall median)** | **2.17 ms** (0.38 ms internal) | **29.28 – 48.30 ms** | **13.5× – 22.3× faster** |
| **Live compositor E2E (`TopBar.qml` on `osmund-wm-blood`)** | **11.83 ms** first frame / **6.63 MB** RSS | — | Instant native Wayland SHM |
| **IPC Round-Trip (`ipc call`, incl. CLI spawn)** | **3.20 ms** median (instant kernel wakeup) | — | Zero 250 ms idle poll stall |
| **Zero-alloc reactive binding (`@budget`)** | **319 ns** p50 / **692 ns** p99 | — | **3.1M updates/sec** |
| **Zero-alloc QML layout (`@budget`)** | **202 ns** p50 / **280 ns** p99 | — | **4.9M frames/sec** |
| **Zero-alloc AVX2 SIMD 1920×24 TopBar render** | **8.55 – 9.21 µs** full / **664 – 803 ns** delta | — | **108k – 117k full / 1.25M+ delta fps** |
| **Full QML hot-reload (`TopBar` / 23-overlay `shell.qml`)** | **0.82 ms** / **4.40 – 4.96 ms** | — | Deterministic instant reload |
| **Binary size (`--opt z` / `--opt 3`)** | **983 KB** / **1.46 MB** | **10.82 MB** | **7.4× – 11.3× smaller** |
| **Dynamic shared libs (`ldd`)** | **15** (with FreeType2 + Fontconfig + libpng) | **97** | **6.5× fewer libs** |
| **OS threads at runtime** | **1** | **3 – 37** | **3× – 37× fewer threads** |
| **`unsafe` blocks / `std.Unsafe`** | **0** (CI-enforced via `make check-unsafe`) | C++ codebase | 100% memory-safe Bloodlang |

See [BENCHMARK.md](BENCHMARK.md) for the full methodology, hardware details, all 5 OSmund entrypoint profiles, and fairness notes.

---

## Key Capabilities

- **Full Quickshell & QML Parity (Zero Stubs):**
  - **Windowing & Wayland Protocols:** `ShellRoot`, `PanelWindow` (`zwlr_layer_shell_v1` + automatic `xdg_wm_base` fallback + `WlrLayershell` + window-local click-through `Region` input masks), fit-anchored `PopupWindow` (defaults hidden, destroys surface + frees FB on close), `FloatingWindow` (`xdg_toplevel`), independent per-window framebuffers & damage tracking, `WlSessionLock` (`ext-session-lock-v1`), `cursor-shape-v1`, `ext-foreign-toplevel-list-v1`, `HyprlandFocusGrab`, `Shortcut`, full `MouseArea` (`acceptedButtons`, `Left/Right/MiddleButton`, `onEntered/Exited/Pressed/Released/Clicked/DoubleClicked`, `cursorShape`), `HoverHandler`, `WheelHandler`, and full XKB UTF-32 keyboard input (`TextInput`/`TextEdit`, password masking + caret).
  - **Typography, Graphics, Liquid Glass & Animations:** Real FreeType2 + Fontconfig anti-aliased UTF-8 & Nerd Font glyph cache (`TextMetrics`, alignment/family/bold), Apple-grade lazy Dual-Kawase `BackdropBlur` (13-tap downsample / 9-tap upsample, shadows/borders painted after blur), `Gradient` / `LinearGradient` / `GradientStop`, `clip: true` scissor clipping & inherited `opacity`, `libpng` + pure-Bloodlang SVG icon rasterizer, live `Canvas` (`CanvasRenderingContext2D`), `QtQuick.Shapes` (`Shape`/`ShapePath`/`PathSvg`), and `NumberAnimation` / `ColorAnimation` / `Behavior` with 16 `Easing` curves at 120 FPS active pacing.
  - **Strictly Opt-In Zero-Vision `osmund-ui` MCP Server (`osmund-shell mcp`) & Model-Aware AI Diagnostics:** 1:1 aligned with `core/mcp-spec/osmund-mcp-contract.json` (`schema_version: "1.0.0"`, protocols `2024-11-05` / `2025-03-26` / `2025-06-18`) exposing all **13 canonical `ui_*` tools** (`ui_observe`, `ui_find`, `ui_click`, `ui_right_click`, `ui_hover`, `ui_type`, `ui_key`, `ui_scroll`, `ui_focus`, `ui_set_prop`, `ui_ipc_call`, `ui_set_layout`, `ui_stop`) plus `ui_diagnose`, `SemanticTree` / `SemanticNode` (`semanticId`, `objectName`, `Accessible.role`, `Accessible.name`, `Accessible.ignored: true` exclusion, `<REDACTED_SECRET>` password masking). **Disabled by default** (zero background overhead until enabled via `--enable-ai-mcp`, `OSMUND_AI_MCP=1`, `~/.config/osmund/ai-mcp.json`, or `osmund-shell ai enable`, and instantly re-disabled by `ui_stop` / `ai stop`); on-demand `ai diagnose` checks whether a local AI model is loaded before running automated shell diagnostics.
  - **Dynamic Models, Declarative Layouts, Display Safe Areas & Headless Testing:** Live reactive model re-expansion for `Repeater`, `Variants`, `ListView`, `GridView`, `ListModel`, and `Loader` (`sourceComponent`/`active`/`onLoaded`/`PolkitAgent`), native `~/.config/osmund/current/layout.json` hot-reload (`osmund`, `windows-11`, `omarchy`, `ubuntu`, `macos` via `OSmundLayout` / `Quickshell.layout`), per-monitor **Display Safe Area / Broken Screen Dead-Zone Masking** (`~/.config/osmund/display-safe-areas.json`, `EdgeInsets { top, bottom, left, right }`, MCP `display_safe_area` tool) so panels, docks, and overlays shift cleanly out of cracked LCD strips, and deterministic headless `--scene-snapshot` layout/hitbox/surface inspection for zero-compositor CI testing.
  - **1:1 Hyprland & Pure-Bloodlang `osmund-wm` Interop:** Auto-discovers `$OSMUND_WM_IPC_SOCK` / `$OSMUND_WM_EVENT_SOCK` (Bloodlang `osmund-wm-blood`) and `$HYPRLAND_INSTANCE_SIGNATURE` (`.socket.sock` + `.socket2.sock`), polling compositor events in the same kernel `poll()` as Wayland + IPC for `<1 ms` workspace, monitor, and active-window reactivity (`Hyprland.dispatch`, `monitors`, `monitorFor(screen)`, `focusedMonitor`, `focusedWorkspace`, `workspaces`, `toplevels`, `activeToplevel`, `refreshMonitors/Workspaces/Toplevels`).
  - **Native Linux Desktop Services:** Live backends for `DesktopEntries`, `Quickshell.iconPath`, `UPower` (multi-device `/sys/class/power_supply`), `Pipewire` (`wpctl`), `Bluetooth` (`bluetoothctl`), `Networking` (`nmcli`), `Mpris` (`playerctl`), `SystemTray`, `Notifications`, `Polkit`, `Pam`, `Greetd` (`$GREETD_SOCK`), `Process` (`StdioCollector`/`SplitParser`), `FileView` (`watchChanges`), `Quickshell.Io.Socket`, and per-config Unix-socket `IpcHandler`.
  - **Native Windows Win32/DWM & GDI ClearType Backend:** `csrc/win_client_bridge.c` + `csrc/gfx_bridge_win.c` implement the identical `oss_*` / `oss_gfx_*` C ABI via `EnumDisplayMonitors`, `WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED`, `SetWindowRgn` click-through masks, 32-bit BGRA `StretchDIBits`, `MsgWaitForMultipleObjects`, and GDI `GetGlyphOutlineW` / `GetTextExtentPoint32W` — continuously compiled and smoke-tested on `windows-latest` CI.
  - **100% OSmund QML/JS Compatibility:** Parses all **75 OSmund files (72 `.qml` + 3 `.js`, 1.88 MB, 4,271 objects)** and all **5 `qml-smoke` harness files with 0 errors**, booting all **5 OSmund entrypoints** (`shell.qml` + deferred `Late.qml`, `center.qml`, `security-center.qml`, `setup-gui.qml`, `spacedock/shell.qml`) with full `qmldir`, `.pragma library` JS modules, and backtracking ECMAScript regex support.

---

## Architecture

| Module | Responsibility |
|---|---|
| `src/intern.blood` | Dense `u32` `SymId` string interner with pre-interned hot QML/Quickshell property IDs |
| `src/lexer.blood` | AVX2 `std.simd.u8x32` zero-allocation QML & ECMAScript tokenizer |
| `src/ast.blood` & `src/parser.blood` | Flat arena-backed QML + Pratt JS AST & recursive-descent parser |
| `src/regex.blood` | Pure safe ECMAScript regex engine (continuation-stack backtracking, lookaheads, `\uXXXX`, `\b`, `{m,n}`, callback `replace`) |
| `src/value.blood` | Tagged `QmlVal` runtime, `ValueHeap`, CSS/Qt ARGB8888 color engine, `JSON.parse`/`stringify`, `Qt.formatDateTime` |
| `src/reactive.blood` | Arena-backed `SceneNode` graph, constant-literal binding elision, dependency-tracked bindings, JS evaluator, signals/`Connections`, `LazyLoader`, Quickshell/Hyprland builtins |
| `src/layout.blood` | Iterative QML `PanelWindow`/`FloatingWindow`/`PopupWindow`/`anchors`/`RowLayout`/`ColumnLayout`/`GridLayout`/`Flow` engine (`@budget(max_heap_allocs: 0)`) |
| `src/font.blood` & `csrc/gfx_bridge*.c` | FreeType2 + Fontconfig + libpng (Linux) and GDI ClearType (Windows) anti-aliased glyph & image caches |
| `src/canvas.blood` | Live `CanvasRenderingContext2D` rasterizer, `QtQuick.Shapes` (`PathSvg`), and pure-Bloodlang `<svg>` icon rasterizer |
| `src/animation.blood` | `NumberAnimation`, `ColorAnimation`, `Behavior`, and 16 `Easing` curves |
| `src/render.blood` | AVX2 `std.simd.u32x8` ARGB8888 software renderer, `fb_zeroed` zero-page preservation, per-node dirty-region damage tracker & PPM dumper |
| `src/hyprland.blood` | Live `.socket.sock` dispatch & `.socket2.sock` reactive event stream for Bloodlang `osmund-wm` and Hyprland |
| `src/services.blood` & `src/services_live.blood` | Live Linux desktop service backends (`DesktopEntries`, `UPower`, `Pipewire`, `Bluetooth`, `Networking`, `Mpris`, `SystemTray`, `Notifications`, `Polkit`, `Pam`, `Greetd`, `Socket`) |
| `src/runtime.blood` | Multi-file hydration, `FileView` watcher, QML hot-reload, adaptive idle/120 FPS wake scheduler, `Process` runner, per-config Unix IPC |
| `src/ai_mcp.blood` | Zero-vision `osmund.semantic.v1` accessibility tree, direct AI semantic control verbs, and built-in JSON-RPC 2.0 MCP stdio server (`osmund-shell mcp`) |
| `src/wl_ffi.blood` & `csrc/{wl,win}_client_bridge.c` | Safe `extern service WaylandClient` bridge for Wayland (`zwlr_layer_shell_v1`, `xdg_wm_base`, `ext-session-lock-v1`, `cursor-shape-v1`, `ext-foreign-toplevel-list-v1`, multi-FD `poll()`) and Windows Win32/DWM |
| `src/main.blood` | Drop-in Quickshell CLI (`-p`, `-c`, `-n`, `ipc show/call/prop`, `list`, `kill`, `--headless`, `--check-qml`, `--eval-once`, `--bench-suite`, `--dump-ppm`) |

---

## CI/CD & Automated Performance Tracking

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push to `main` and every pull request:

1. **Zero-`unsafe` gate** (`make check-unsafe`) — guarantees `0` `unsafe` blocks or `std.Unsafe` imports across `src/*.blood`.
2. **Typecheck, unit/integration/parity tests, and dual release builds** (`make check && make test && make build && make build-optz` — 35 tests + headless `--scene-snapshot` + live stdio `osmund-shell mcp` E2E verification).
3. **Automated PR Benchmark Comparison & Sticky Comment** — builds both the PR head and `origin/main`, runs `bench/ci_bench.py --compare --enforce-budgets` (measuring Idle CPU %, Idle RAM, Active CPU %, Active RAM, IPC latency, Cold Startup, Reactive/Layout/SIMD microbenchmarks, Hot-Reload, Binary size, `ldd` libs, OS threads), uploads JSON + Markdown artifacts, writes to the GitHub Actions Step Summary, and posts/updates a sticky benchmark diff table directly on the PR.
4. **Native Windows Win32/DWM & GDI Verification** (`windows-latest`) — compiles `csrc/win_client_bridge.c`, `csrc/gfx_bridge_win.c`, and `csrc/win_bridge_smoke.c` under `cl /W3 /WX /O2` and runs the native Win32 bridge smoke test.

---

## Build, Test, Install & Benchmark

Requires Bloodlang `0.0.26` (`blood` on `PATH` or `~/.local/opt/blood-0.0.26/blood`), `wayland-scanner`, `libwayland-client`, `libxkbcommon`, `libfreetype`, `libfontconfig`, and `libpng`.

```bash
# Generate Wayland protocol glue, enforce zero-unsafe check, typecheck & run all 29 tests
make check
make test

# Build release binaries (--opt 3 and size-optimized --opt z)
make build
make build-optz

# Run CI performance & resource suite (Idle/Active CPU & RAM, IPC, Cold Start, SIMD, Budgets)
make ci-bench

# Run head-to-head benchmark vs upstream /usr/bin/quickshell (if installed)
make bench

# Install osmund-shell (or drop-in symlinks for quickshell / qs)
make install
# make install-dropin
```

## Drop-In CLI Usage

Canonical config discovery checks `~/.config/osmund/quickshell/shell.qml`, `~/.config/quickshell/shell.qml`, `/usr/share/osmund/quickshell/shell.qml`, and falls back to `/usr/share/obuntu/quickshell/shell.qml`.

```bash
# Run an existing OSmund / Quickshell config directly
osmund-shell -p /usr/share/osmund/quickshell/shell.qml

# Validate an entire QML config tree
osmund-shell --check-qml -p /usr/share/osmund/quickshell

# Cold-boot headless, render 1st frame, dump PPM, and print JSON telemetry
osmund-shell --eval-once -p /usr/share/osmund/quickshell/panels/TopBar.qml --dump-ppm /tmp/topbar.ppm

# Communicate with a running instance via instant-wakeup Unix-domain socket IPC
osmund-shell ipc show
osmund-shell ipc call shell ready
osmund-shell ipc call ui describe
osmund-shell ipc prop probe status

# Zero-vision AI semantic control (strictly opt-in; 0 overhead when off)
osmund-shell ai status
osmund-shell ai enable
osmund-shell ai diagnose      # on-demand model-aware shell health & a11y audit
osmund-shell ai tree
osmund-shell ai click "Power saver"
osmund-shell ai type "App search" "terminal" 1
osmund-shell ai layout windows-11
osmund-shell ai stop          # emergency stop & disable AI MCP gate

# Launch built-in canonical `osmund-ui` JSON-RPC 2.0 MCP stdio server (13 `ui_*` tools, 0 vision tokens)
osmund-shell mcp
```
