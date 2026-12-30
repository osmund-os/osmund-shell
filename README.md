# OSmund Shell (`osmund-shell`)

The shell of [OSmund](https://osmund.uk): the top bar, panels, dock, notifications and lock screen. It runs the same QML as Quickshell, on one thread and without Qt.

It is written in Bloodlang, plus a small Rust library in `native/` for what Bloodlang can't do safely by itself: Wayland, keyboard maps, fonts and images. There is no C, and `unsafe` is refused by the compiler in both languages (`#![forbid(unsafe_code)]` in Rust). `make check-unsafe` fails if either turns up. The Rust libraries we depend on contain some `unsafe` of their own, behind safe interfaces.

## Where it stands

It loads every QML file of the OSmund desktop, and its panels are compared with Quickshell's picture by picture.

Not there yet:

- **Administrator prompts** (`PolkitAgent`), signing in (`PamContext`, `Greetd`) and notifications as a service.
- **Window previews** (`ScreencopyView`).
- `Rotation`, `SpringAnimation`, `SmoothedAnimation` and `Transition`.
- **Screens with a scale** above 1 are drawn at 1 and enlarged by the compositor.
- More than one screen: a panel goes where the compositor puts it, not to the `screen` it asks for.
- **Windows**: there is no Windows version yet.

## How it is built

| Part | What it does |
|---|---|
| `src/lexer.blood`, `parser.blood`, `ast.blood`, `regex.blood` | Read QML and JavaScript |
| `src/reactive.blood`, `value.blood`, `intern.blood` | Items, bindings and running the JavaScript |
| `src/animation.blood` | Easing curves and what is moving; played by `reactive.blood` |
| `src/layout.blood` | Where everything goes, by Qt's rules |
| `src/render.blood`, `canvas.blood`, `font.blood` | Draw it, and only what changed |
| `src/wake.blood` | Sleeps until something happens: files, programs, network, sound, Bluetooth, battery |
| `src/runtime.blood`, `services.blood`, `services_live.blood` | Files, programs, live reload and the desktop's services |
| `src/hyprland.blood` | Talks to `osmund-wm` or Hyprland |
| `src/ai_mcp.blood` | Lets an assistant read and use the screen, off unless turned on |
| `src/wl_ffi.blood` | The Bloodlang side of `native/` |
| `native/src/wl.rs` | Wayland: panels, windows, lock screen, pointer, touch, keyboard, screens |
| `native/src/gfx.rs` | Places and draws letters, reads PNG and SVG |

## Build, test, install

You need Bloodlang 0.0.26 (`blood` on the `PATH` or in `~/.local/opt/blood-0.0.26`), Rust 1.95 or newer, and Fontconfig's `fc-match` when it runs.

```bash
make check       # no C, no unsafe, and everything type-checks
make test        # both languages; Wayland is tested against a small compositor
make build       # build/osmund-shell
make ci-bench    # CPU, memory, start-up and drawing times, with limits
make install
```

For a phone or another arm64 machine: `make build RUST_TARGET=aarch64-unknown-linux-gnu`, on arm64 or with a linker for it.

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
