# OSmund Shell (`osmund-shell`)

**Drop-in Quickshell replacement — written 100% in Bloodlang.**
**Zero Rust. Zero C. Zero `unsafe`. Zero Qt. Runs on Linux, Windows, macOS & Mobile.**

The desktop and mobile shell of [OSmund](https://osmund.uk): top bar, panels, dock, floating menus, notifications, lock screen, and zero-vision AI MCP control — running existing Quickshell `.qml` configs directly on **1 OS thread**, in **`4.93 MB` RAM**, with **`0.00%` idle CPU**.

---

## Performance & Footprint Benchmarks (vs Upstream C++/Qt6 Quickshell `0.3.2`)

> **100% Pure Bloodlang (`23 .blood` files — `0` Rust, `0` C, `0` `unsafe`):** enforced on every commit by `tools/check_safe.py`.
> Every pull request automatically runs `bench/ci_bench.py` against `main` and posts a live **PR Performance & Footprint Benchmark comment**.

| Metric | `osmund-shell` (Pure Bloodlang) | Upstream `quickshell 0.3.2` (C++/Qt6) | Advantage |
|---|---:|---:|---:|
| **Idle RAM (`TopBar` RSS / PSS / PrivDirty)** | **4.58 MB** / **2.66 MB** / **0.61 MB** | **51.57 MB** (minimal) – **303.10 MB** (full shell) | **11.3× – 66× less RAM** |
| **Active RAM (60 Hz animation + IPC burst)** | **5.77 MB** RSS / **3.03 MB** PSS | **51.57 MB – 303.10 MB** | **8.9× – 52× less RAM** |
| **Idle CPU % / Active CPU %** | **0.00%** / **0.00%** (kernel `epoll`/`wake`) | ~0.2% – 15% (Qt timers + EGL) | **0% idle CPU / 0% GPU contention** |
| **Cold Startup (`reactive.qml` / `topbar.qml`)** | **1.38 ms** (0.34 ms internal) / **1.57 ms** (0.47 ms internal) | **29.28 – 48.30 ms** | **18.6× – 35× faster** |
| **IPC Round-Trip (`ipc call`, incl. CLI spawn)** | **1.13 ms** median | — | Instant kernel wakeup |
| **Binary Size (`--opt z` / `--opt 3`)** | **1.40 MB** (`1,430 KB`) / **1.94 MB** (`1,982 KB`) | **10.82 MB** | **5.6× – 7.7× smaller** |
| **Dynamic Shared Libraries (`ldd`)** | **10** | **97** | **9.7× fewer libs** |
| **OS Threads at Runtime** | **1** | **3 – 37** | **3× – 37× fewer threads** |
| **Full QML Hot-Reload (`p50`)** | **0.085 ms** (`85 µs`) | — | Instant deterministic reload |
| **AVX2 SIMD 1920×24 Render (Full / Delta)** | **8.21 µs** (`121,773 fps`) / **962 ns** (`1,039,501 fps`) | — | **121k full / 1.04M delta fps** |
| **Platforms Supported** | **Linux, Windows, macOS, Mobile (Android/iOS/ARM64)** | Linux Wayland only | **True Cross-OS** |
| **Rust / C / `unsafe` Code in Repo** | **0 Rust · 0 C · 0 `unsafe`** | C++ / Qt6 | **100% Pure Memory-Safe Bloodlang** |

---

## Cross-OS Support: Linux, Windows & Mobile

Built directly on Bloodlang `0.0.26`'s official `ui` package (`ui.WindowHost` + `ui.WaylandHost`), `osmund-shell` compiles from one **100% Pure Bloodlang** codebase across:

- **Linux (Wayland & `osmund-wm` / Hyprland / Sway / i3):** Native `zwlr_layer_shell_v1` (`ui.Window.open_layer`) with per-monitor `PanelWindow.screen` output targeting, HiDPI `scale > 1` rendering, transparent floating overlays (zero black backdrop), click-through `mask: Region`, `WlSessionLock`, `ScreencopyView`, and 1:1 `Quickshell.Hyprland` + `Quickshell.I3` interop.
- **Windows:** Native Win32/D3D11 transparent layered floating panels, taskbar, Start menu, overlays, and modular `osmund-layout-windows` 1:1 layout package support — something upstream Quickshell does not offer at all.
- **Mobile (Android, iOS & ARM64 Linux Phones):** Native `ui.DisplayMetrics.safe_insets` notch/cutout awareness merged with `~/.config/osmund/display-safe-areas.json`, touch input, and clean `aarch64` cross-compilation (`make build BLOOD_TARGET=aarch64-linux-gnu`).

---

## 1:1 Quickshell & QML Parity

- **Windowing & Multi-Monitor:** `ShellRoot`, `PanelWindow` (multi-monitor `screen` targeting, `WlrLayershell` layer/anchors/margins/exclusiveZone/keyboardFocus, window-local `mask: Region`), fit-anchored `PopupWindow`, `FloatingWindow`, `WlSessionLock` / `WlSessionLockSurface`, `ScreencopyView`, and HiDPI `scale > 1` rendering.
- **QML, ECMAScript & Animations:** Full QML + Pratt JS parser (parses all 78 OSmund `.qml`/`.js` files with 0 errors), reactive DAG bindings (`@budget(max_heap_allocs: 0)`), `Repeater`, `Variants`, `ListView`, `GridView`, `ListModel`, `Loader`, `LazyLoader`, `State`/`PropertyChanges`/`Transition`, `NumberAnimation`, `ColorAnimation`, `SpringAnimation` (damped harmonic oscillator), `SmoothedAnimation`, `RotationAnimation`, `SequentialAnimation`, `ParallelAnimation`, `Behavior`, all 41 Qt `Easing` curves, `Item.scale`, and `Item.rotation` around `transformOrigin`.
- **Pure-Bloodlang Graphics:** AVX2 `u32x8` SIMD ARGB8888 renderer, Dual-Kawase `BackdropBlur`, `Gradient`/`LinearGradient`, `clip: true` scissor clipping, `Canvas` (`CanvasRenderingContext2D`), `QtQuick.Shapes` (`PathSvg`), pure-Bloodlang SVG rasterizer, and pure-Bloodlang RFC 1951 DEFLATE/zlib PNG decoder (`src/png.blood`).
- **Compositors & Live Desktop Services:** `Quickshell.Hyprland` (`osmund-wm` + Hyprland `.socket.sock`/`.socket2.sock`), `Quickshell.I3` (i3/Sway binary `i3-ipc`), `DesktopEntries`, `UPower`, `Pipewire`, `Bluetooth`, `Networking`, `Mpris`, `Notifications`, `SystemTray`, `PolkitAgent`, `PamContext`, `Greetd`, `Process` (`StdioCollector`/`SplitParser`), `FileView`, `Socket`, and instant-wakeup Unix-socket `IpcHandler`.
- **Modular 1:1 Layout Packages & Display Safe Areas:** Hot-loads `~/.config/osmund/current/layout.json` and modular install-on-switch / uninstall-on-change layout packages (`osmund-layout-windows`, `osmund-layout-macos`), purging previous QML/image caches on switch, and honors per-monitor broken-screen dead-zone `EdgeInsets` from `~/.config/osmund/display-safe-areas.json`.
- **Strictly Opt-In Zero-Vision `osmund-ui` MCP Server (`osmund-shell mcp`):** Disabled by default (`0` overhead until turned on via `--enable-ai-mcp`, `OSMUND_AI_MCP=1`, or `osmund-shell ai enable`, and instantly re-disabled by `ui_stop`). Exposes all 13 canonical `ui_*` tools + `display_safe_area` + model-aware `ui_diagnose` with `0` vision tokens and `<REDACTED_SECRET>` password masking.

---

## Architecture (100% Pure Bloodlang — 23 `.blood` Files)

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
| `src/ai_mcp.blood` | Opt-in zero-vision `osmund-ui` JSON-RPC 2.0 MCP server & model-aware diagnostics |
| `src/main.blood` | Drop-in Quickshell CLI (`-p`, `-c`, `-n`, `ipc`, `ai`, `mcp`, `--headless`, `--scene-snapshot`) |

---

## Build, Test, Benchmark & Install

Requires only **Bloodlang `0.0.26`** (`blood` on `PATH` or `~/.local/opt/blood-0.0.26/blood`). **No Cargo, no Rust, no CMake, no Qt.**

```bash
make check       # Enforces 0 Rust, 0 C, 0 unsafe + blood check
make test        # Runs all 55 pure-Bloodlang unit, integration & parity tests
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

## Drop-In CLI Usage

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
