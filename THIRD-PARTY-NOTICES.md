# Third-party notices

OSmund Shell is released under the [MIT License](LICENSE). Its source files contain no code, fonts, icons or data
taken from Quickshell, Qt or anyone else. It reads Quickshell's QML format and follows its documented behaviour.

A **built** `osmund-shell` for Linux also contains the parts of Blood's standard library and `ui` package it uses.
Ship this file and LICENSE with a binary. Blood is Copyright (c) 2026 Anomaly, MIT License; its full list is
`THIRD-PARTY-NOTICES.md` in the Blood release. The Wayland parts that end up in the binary are:

## wayland-protocols — MIT License

The generated Wayland protocol client stubs in Blood's `pkg/ui/linux/third_party/`
(`xdg-shell-client-protocol.h`, `xdg-shell-protocol.c`,
`xdg-decoration-unstable-v1-client-protocol.h`, `xdg-decoration-unstable-v1-protocol.c`,
`cursor-shape-v1-client-protocol.h`, and `cursor-shape-v1-protocol.c`) are produced from
upstream `wayland-protocols` XML definitions and retain their upstream MIT headers.

- `xdg-shell`: Copyright © 2008-2013 Kristian Høgsberg; Copyright © 2013 Rafael Antognolli;
  Copyright © 2013 Jasper St. Pierre; Copyright © 2010-2013 Intel Corporation;
  Copyright © 2015-2017 Samsung Electronics Co., Ltd; Copyright © 2015-2017 Red Hat Inc.
- `xdg-decoration-unstable-v1`: Copyright © 2018 Simon Ser
- `cursor-shape-v1`: Copyright 2018 The Chromium Authors; Copyright 2023 Simon Ser
- Licensed under the MIT License (same terms as [LICENSE](LICENSE))
- Source: <https://gitlab.freedesktop.org/wayland/wayland-protocols>

## wlr-protocols (wlr-layer-shell) — HPND-sell-variant

The generated Wayland protocol client stubs in Blood's `pkg/ui/linux/protocols/`
(`wlr-layer-shell-unstable-v1-client-protocol.h` and `wlr-layer-shell-unstable-v1-protocol.c`),
included by Blood's `pkg/ui/linux/wayland_linux.c`, are produced with `wayland-scanner` 1.23.1 from
upstream `wlr-protocols` (`unstable/wlr-layer-shell-unstable-v1.xml`) and retain their upstream
header.

- Copyright © 2017 Drew DeVault
- Licensed under the permissive notice below (HPND-sell-variant)
- Source: <https://github.com/swaywm/wlr-protocols/blob/b010a03648b88d143236de193bddbfea0c08bc84/unstable/wlr-layer-shell-unstable-v1.xml>

```text
Copyright © 2017 Drew DeVault

Permission to use, copy, modify, distribute, and sell this
software and its documentation for any purpose is hereby granted
without fee, provided that the above copyright notice appear in
all copies and that both that copyright notice and this permission
notice appear in supporting documentation, and that the name of
the copyright holders not be used in advertising or publicity
pertaining to distribution of the software without specific,
written prior permission.  The copyright holders make no
representations about the suitability of this software for any
purpose.  It is provided "as is" without express or implied
warranty.

THE COPYRIGHT HOLDERS DISCLAIM ALL WARRANTIES WITH REGARD TO THIS
SOFTWARE, INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS, IN NO EVENT SHALL THE COPYRIGHT HOLDERS BE LIABLE FOR ANY
SPECIAL, INDIRECT OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN
AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
THIS SOFTWARE.
```

## Loaded at run time, not included

`wgpu-native`, HarfBuzz, FreeType, Fontconfig, libwayland, libxkbcommon and libxcb are separate system libraries
under their own licences.

## Git history

Revisions before the move to pure Bloodlang contain `csrc/protocols/wlr-layer-shell-unstable-v1.xml`
(Copyright © 2017 Drew DeVault), with its notice in the file.
