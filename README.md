# OSmund Shell (`osmund-shell`)

Zero-`unsafe` pure-Bloodlang drop-in rewrite of **Quickshell** with native **QML** compatibility, built for [OSmund](https://osmund.uk).

## Goals
- **Direct Quickshell drop-in compatibility** — runs existing OSmund/Obuntu `.qml` shell files unmodified (`wlr-layer-shell`, Wayland, IPC, hot-reload, theming, `ComputerOverlay.qml`, top bar, launcher, notifications, lock/OSD).
- **Zero `unsafe`** — pure safe Bloodlang core with strict memory safety and no unchecked pointer blocks.
- **Faster & lighter than upstream C++/Qt6 Quickshell** — benchmarked on cold startup latency, idle/active RSS memory, 60/120fps frame pacing, and QML hot-reload speed before adoption.
