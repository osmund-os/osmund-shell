# OSmund Shell (`osmund-shell`)

**A Quickshell-compatible desktop shell in alpha — written 100% in Bloodlang (`0` Rust, `0` C, `0` `unsafe` in the `osmund-shell` source repo; zero Qt).**
**Runs on Linux, Windows, macOS & Mobile** (live GPU rendering links system graphics/text libraries such as `libwgpu_native.so`, Wayland, FreeType, HarfBuzz, and Fontconfig through Bloodlang `0.0.26`'s built-in `ui` package).

The desktop and mobile shell of [OSmund](https://osmund.uk): top bar, panels, dock, floating menus, 15-zone snap previews, MorphGlass overlays, notifications, and zero-vision AI MCP control — running existing Quickshell `.qml` configs directly with zero Rust, zero C, zero `unsafe`, and zero Qt.

---

## Status: alpha

It runs OSmund's own desktop QML. It is **not** yet a general replacement for Quickshell. Measured on 31 December 2026 against Quickshell 0.3.2:

- **JavaScript:** 124 of our 131 test cases give the answer Node gives (`tests/parity/js_cases.txt`; the other seven are marked `not_yet` in `js_answers.json`). Missing: classes, `new` on your own functions, generators, getters and setters, and `Symbol`. `Object.freeze` doesn't stop changes. This is our own set of cases, not test262.
- **Two ways to draw on Linux.** The default goes through the GPU. `OSMUND_SHELL_DISPLAY=direct` shares finished pixels with the compositor instead. OSmund's shell, idle, in the same hidden 1920x1080 session:

  | | PSS | RSS | Graphics memory | Idle CPU |
  |---|---:|---:|---:|---:|
  | Default (GPU) | 234 MiB | 312 MiB | 242 MiB | about 1.8% |
  | `direct` | **75 MiB** | **79 MiB** | **none** | 0.65% |
  | Quickshell 0.3.2 | 200 MiB | 291 MiB | 50 MiB | **0.40%** |

  `direct` supports fractional scaling (including 1.25×), multi-monitor `wl_output`/`zxdg_output_v1` hotplug, `FloatingWindow` (`xdg_toplevel`), OpenType kerning (`kern` + `GPOS` PairPos), and `CBDT`/`CBLC` colour emoji.
- **Live windows on the GPU path:** a layer or popup cannot be moved once open, and a `mask` does not let clicks through. Both work with `direct`.
- **Session lock & greetd:** `WlSessionLock` speaks `ext_session_lock_v1` across all connected outputs (including hotplugged monitors) with fail-closed lock semantics and async `PamContext` authentication (`tests/parity/test_session_lock.py`). `Greetd` connects over `$GREETD_SOCK` with `Connections` signal dispatch and `WlrLayer.Background` wallpaper support (`tests/parity/test_greetd_wallpaper.py`).
- **Live previews & CE+ privacy blur:** `ScreencopyView` captures live windows and enforces `layer.enabled` / `layer.textureSize` downscale blur (`tests/parity/test_desktop_features.py`).
- **Full desktop head-to-head (production `shell.qml` @ 1.25× in headless `osmund-wm`):** `osmund-shell (direct)` starts to IPC in **998 ms** (`15.8×` faster than Quickshell's `15,747 ms`), toggles the menu in **129 ms** (`10.0×` faster than `1,291 ms`), and uses **88.6 MB** RSS (`3.26×` less than `288.9 MB`).
- CI tests the mouse, keyboard, multi-monitor, lock screen, greetd, and desktop features with `direct` on Linux, and runs `blood check`, `blood test`, and release `.exe` builds on Windows.

The figures below that come from `--headless` runs do not include a window system or a GPU.

## Performance & Footprint Benchmarks (vs Upstream C++/Qt6 Quickshell `0.3.2`)

> **100% Pure Bloodlang (`34 .blood` files — `0` Rust, `0` C, `0` `unsafe`):** enforced on every commit by `tools/check_safe.py`.
> Every pull request automatically runs `bench/ci_bench.py` against `main` and posts a live **PR Performance & Footprint Benchmark comment**.

| Metric | `osmund-shell` (Pure Bloodlang) | Upstream `quickshell 0.3.2` (C++/Qt6) | Advantage |
|---|---:|---:|---:|
| **Headless / Pure-Bloodlang Engine Idle RAM** | **4.69 MB** RSS / **2.75 MB** PSS (`1` thread, `0.00%` CPU) | **51.21 MB** (minimal, `3` threads, with a window system) | Not like for like: ours has no window here |
| **Live Windows 11 Desktop (`osmund-shell.exe`)** | **9.35 MB** RSS (`2.29 MiB` native `.exe`) | **69.00 MB** RSS (`quickshell.exe`) | **7.4× less RAM** |
| **Live Linux GPU Wayland (`wgpu-native v29`, 97-file shell)** | **~304 MiB** PSS / **~325 MiB** RSS (`6` threads; includes `wgpu-native` default 128+64 MiB Vulkan slab) | **~270 MiB** PSS / **~301 MiB** RSS (`31` threads) | **5.2× fewer threads · native HarfBuzz GPU text** |
| **Cold Startup (`reactive.qml` / `topbar.qml`)** | **1.40 ms** CI (`0.34 ms` internal) · **3.12 ms** local | **59.54 ms** (live `/usr/bin/quickshell 0.3.2`) | **19.1× – 42× faster** |
| **IPC Round-Trip (`ipc call`, incl. CLI spawn)** | **1.11 ms** median (`0/100` flakes) | — | Instant kernel wakeup |
| **Binary Size (`--opt z` / `--opt 3` / Linux GPU)** | **1.44 MB** (headless) · **1.70 MiB** (`--opt z` GPU) / **2.33 MiB** (`--opt 3` GPU) | **10.82 MB** (`11,077 KB`) | **4.6× – 7.5× smaller** |
| **Dynamic Shared Libraries (`ldd`, headless / GPU)** | **10** (headless) · **~26** (live GPU via `ui` + `wgpu-native`) | **97** | **3.7× – 9.7× fewer libs** |
| **QML Hot-Reload (`p50`)** | **0.087 ms** (`reactive.qml` CI) · **~28 ms** (full 97-file `shell.qml`) | **4.72 ms** (`reactive.qml` live) | **54× faster micro reload** |
| **Quickshell 0.3.2 Functional & Differential Parity** | **149 Bloodlang unit tests + 12 nested compositor parity suites** | Reference | See [Status](#status-alpha) |
| **AVX2 SIMD 1920×24 Render (Full / Delta)** | **8.21 µs** (`121,773 fps`) / **962 ns** (`1,039,501 fps`) | — | **121k full / 1.04M delta fps** |
| **Platforms Supported** | **Linux, Windows, macOS, Mobile (Android/iOS/ARM64)** | Linux Wayland only | **True Cross-OS** |
| **Rust / C / `unsafe` Code in Repo** | **0 Rust · 0 C · 0 `unsafe`** | C++ / Qt6 | **100% Pure Memory-Safe Bloodlang** |

---

## Cross-OS Support: Linux, Windows & Mobile

Built directly on Bloodlang `0.0.26`'s official `ui` package (`ui.WindowHost` + `ui.WaylandHost`), `osmund-shell` compiles from one **100% Pure Bloodlang** codebase across:

- **Linux (Wayland & `osmund-wm` / Hyprland / Sway / i3):** Native `zwlr_layer_shell_v1` (`ui.Window.open_layer`) with per-monitor `PanelWindow.screen` output targeting, HiDPI `scale > 1` rendering, transparent floating overlays (zero black backdrop), click-through `mask: Region`, `ScreencopyView`, and 1:1 `Quickshell.Hyprland` + `Quickshell.I3` interop.
- **Windows:** Native Win32/D3D11 transparent layered floating panels, taskbar, Start menu, overlays, and modular `osmund-layout-windows` 1:1 layout package support — something upstream Quickshell does not offer at all.
- **Mobile (Android, iOS & ARM64 Linux Phones):** Native `ui.DisplayMetrics.safe_insets` notch/cutout awareness merged with `~/.config/osmund/display-safe-areas.json`, touch input, and clean `aarch64` cross-compilation (`make build BLOOD_TARGET=aarch64-linux-gnu`).

---

## Quickshell 0.3.2 & QML Coverage

The types below exist and load. That does not mean every property of theirs works; see [Status](#status-alpha).

- **Windowing & Multi-Monitor:** `ShellRoot`, `PanelWindow` (multi-monitor `screen` targeting, `WlrLayershell` layer/anchors/margins/exclusiveZone/keyboardFocus, window-local `mask: Region`), fit-anchored `PopupWindow`, `FloatingWindow`, `QsWindow`, `WindowManager`, `ToplevelManager`, `ScreencopyView`, `BackgroundEffect`, `IdleInhibitor`, `IdleMonitor`, `ShortcutInhibitor`, and HiDPI `scale > 1` rendering.
- **QML, ECMAScript & Animations:** QML and JavaScript parser (parses all 94 OSmund `.qml`/`.js` files with 0 errors in `32 ms`), reactive DAG bindings (`@budget(max_heap_allocs: 0)`), `PersistentProperties` (hot-reload state persistence), `ScriptModel`, `ObjectModel`, `ElapsedTimer`, `ColorQuantizer` (pure-Bloodlang PNG palette extractor), `Repeater`, `Variants`, `ListView`, `GridView`, `ListModel`, `TextInput` and `TextEdit` with cursor, selection, word selection, undo/redo, password-safe clipboard copy/cut/paste, and validators (`RegularExpressionValidator`, `IntValidator`, `DoubleValidator`), `Loader`, `LazyLoader`, `State`/`PropertyChanges`/`Transition`, `NumberAnimation`, `ColorAnimation`, `SpringAnimation`, `SmoothedAnimation`, `RotationAnimation`, `SequentialAnimation`, `ParallelAnimation`, `Behavior`, all 41 Qt `Easing` curves, `Item.scale`, and `Item.rotation` around `transformOrigin`.
- **Pure-Bloodlang Graphics:** AVX2 `u32x8` SIMD ARGB8888 renderer, Dual-Kawase `BackdropBlur`, `Gradient`/`LinearGradient`, `clip: true` scissor clipping, `Canvas` (`CanvasRenderingContext2D`), `QtQuick.Shapes` (`PathSvg`, `PathRectangle`, `fillGradient`, `fillRule`), pure-Bloodlang SVG rasterizer, and pure-Bloodlang RFC 1951 DEFLATE/zlib PNG decoder (`src/png.blood`).
- **Compositors & Live Desktop Services:** `Quickshell.Hyprland` (`osmund-wm` + Hyprland `.socket.sock`/`.socket2.sock`, `HyprlandFocusGrab`, `GlobalShortcut`, `HyprlandWindow`), `Quickshell.I3` (i3/Sway binary `i3-ipc`), `DesktopEntries`, `UPower` / `UPowerDeviceState`, `PowerProfiles` / `PowerProfile`, `Pipewire` / `PwObjectTracker` / `PwNodePeakMonitor`, `Bluetooth` / `BluetoothAdapterState` / `BluetoothDeviceState`, `Networking` / `NetworkConnectivity`, `Mpris` / `MprisPlaybackState`, `NotificationServer` / `NotificationUrgency` (the names and properties only: it does not receive notifications yet), `SystemTray` / `SystemTrayItem` / `QsMenuAnchor` / `QsMenuButtonType`, `PolkitAgent`, `PamContext` / `PamResult`, `Greetd` / `GreetdState`, `Process` (`StdioCollector`/`SplitParser`), `FileView` + `JsonAdapter`/`JsonObject`, `Socket`/`SocketServer`, and instant-wakeup Unix-socket `IpcHandler`.
- **Quickshell-compatible CLI (`quickshell` / `qs`):** Supports `-p/--path`, `-c/--config`, `QS_CONFIG_PATH`, `QS_CONFIG_NAME`, `-n/--no-duplicate`, `-d/--daemonize`, `ipc [-p|-c|-i|--pid] show|call|prop`, `msg`, `log [-t N] [-f]`, `list`, and `kill`. Each shell has its own socket (config + display + PID), so nested or overlapping shells never cut each other off. `ipc call` reads arguments by the function's declared types and prints what `qs` prints for a result (`tests/parity/test_ipc.py`); run as `qs`, it hands over to Qt Quickshell when no OSmund Shell runs.
- **Modular 1:1 Layout Packages, `flea_layout` & Display Safe Areas:** Hot-loads `~/.config/osmund/current/layout.json` (and Windows `%APPDATA%\osmund\current\layout.json`) across `osmund`, `windows-11`, `omarchy`, `ubuntu`, `macos`, and `android` presets, propagates `flea_layout` (`OSmundLayout.fleaLayout` / `Quickshell.layout.fleaLayout`) to Flea and Files, loads modular layout packages (`osmund-layout-windows`, `osmund-layout-macos`), and honors per-monitor broken-screen dead-zone `EdgeInsets` from `~/.config/osmund/display-safe-areas.json`.
- **Strictly Opt-In Zero-Vision `osmund-ui` MCP Server (`osmund-shell mcp`):** Disabled by default (`0` overhead until turned on via `--enable-ai-mcp`, `OSMUND_AI_MCP=1`, or `osmund-shell ai enable`, and instantly re-disabled by `ui_stop`). Exposes all 13 canonical `ui_*` tools + `display_safe_area` + model-aware `ui_diagnose` with `0` vision tokens and `<REDACTED_SECRET>` password masking.

---

## Architecture (100% Pure Bloodlang — 34 `.blood` Files)

| Module | Responsibility |
|---|---|
| `src/lexer.blood`, `parser.blood`, `ast.blood`, `regex.blood` | AVX2 QML & ECMAScript lexer, arena AST, parser, backtracking regex |
| `src/reactive.blood`, `value.blood`, `intern.blood` | Arena `SceneNode` graph, `@budget` zero-alloc bindings, JS evaluator |
| `src/animation.blood` | All 41 Qt `Easing` curves, `SpringAnimation`, `SmoothedAnimation`, `Behavior`, groups |
| `src/layout.blood` | Zero-alloc Qt `anchors`, `RowLayout`, `ColumnLayout`, `GridLayout`, `Flow`, Display Safe Areas |
| `src/render.blood`, `canvas.blood`, `font.blood`, `png.blood` | AVX2 SIMD renderer, Dual-Kawase blur, `scale`/`rotation`, Canvas2D, SVG & pure-Bloodlang PNG |
| `src/wl_ffi.blood` | Cross-OS pure-Bloodlang display host on Bloodlang `ui.WindowHost` + `ui.WaylandHost` |
| `src/wake.blood` | Kernel `epoll` + `inotify` + `pidfd` + Netlink + D-Bus zero-polling sleep |
| `src/hyprland.blood`, `i3.blood` | Live `osmund-wm`/Hyprland and i3/Sway IPC clients |
| `src/runtime.blood`, `services.blood`, `services_live.blood` | Hydration, hot-reload, modular layout packages, desktop services, Unix IPC |
| `src/text.blood` | Live text: faces, wrapping, eliding, alignment, clipping |
| `src/wl_shm.blood`, `keyboard.blood`, `opentype.blood` | The `direct` display: Wayland client, keyboard, fonts |
| `src/instance.blood` | Per-instance IPC sockets, finding running shells, `qs` hand-over |
| `src/ai_mcp.blood` | Opt-in zero-vision `osmund-ui` JSON-RPC 2.0 MCP server & model-aware diagnostics |
| `src/main.blood` | Drop-in Quickshell CLI (`-p`, `-c`, `-n`, `ipc`, `ai`, `mcp`, `--headless`, `--scene-snapshot`) |

---

## Build, Test, Benchmark & Install

Requires **Bloodlang `0.0.26`** (`blood` on `PATH` or `~/.local/opt/blood-0.0.26/blood`). **No Cargo, no Rust, no CMake, no Qt.** For live Linux GPU Wayland rendering via Bloodlang's `ui` package, install `wgpu-native` v29 headers/lib in `/usr/local/{include/webgpu,lib}` plus `libfreetype-dev`, `libharfbuzz-dev`, `libfontconfig1-dev`, and `libwayland-dev`.

```bash
make check       # Enforces 0 Rust, 0 C, 0 unsafe + blood check
make test        # Runs all 149 pure-Bloodlang unit, integration & parity tests
make build       # Builds build/osmund-shell (--opt 3, ~2.1 MB)
make build-optz  # Builds build/osmund-shell-optz (--opt z, ~1.5 MB)
make ci-bench    # Full CPU, RAM, startup, IPC & SIMD benchmark suite with budgets
make install     # Installs osmund-shell (or `make install-dropin` for quickshell/qs symlinks)

# Cross-compile for Mobile / ARM64 or Windows:
# make build BLOOD_TARGET=aarch64-linux-gnu
# make build BLOOD_TARGET=x86_64-windows-msvc

# Verify SLSA build provenance of downloaded CI/release binaries:
gh attestation verify osmund-shell --owner osmund-os
```

## CLI Usage

```bash
# Run an existing OSmund / Quickshell config directly
osmund-shell -p /usr/share/osmund/quickshell/shell.qml

# Validate an entire QML config tree
osmund-shell --check-qml -p /usr/share/osmund/quickshell

# Headless deterministic scene & hitbox snapshot (zero compositor required)
osmund-shell --scene-snapshot -p /usr/share/osmund/quickshell/panels/TopBar.qml

# Instant-wakeup Unix-socket IPC
osmund-shell ipc show
osmund-shell ipc call shell ready

# Opt-in zero-vision AI semantic control (0 overhead when off)
osmund-shell ai enable
osmund-shell ai diagnose
osmund-shell mcp
osmund-shell ai stop
```

## License

[MIT](LICENSE). Notices for built binaries: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
