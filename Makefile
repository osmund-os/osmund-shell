BLOOD ?= $(shell command -v blood 2>/dev/null || echo $(HOME)/.local/opt/blood-0.0.26/blood)
WAYLAND_PROTOCOLS ?= /usr/share/wayland-protocols
XDG_SHELL_XML ?= $(WAYLAND_PROTOCOLS)/stable/xdg-shell/xdg-shell.xml
LAYER_SHELL_XML ?= csrc/protocols/wlr-layer-shell-unstable-v1.xml

GEN_DIR := csrc/gen
BUILD_DIR := build
BIN := $(BUILD_DIR)/osmund-shell
BIN_OPTZ := $(BUILD_DIR)/osmund-shell-optz

PREFIX ?= /usr/local
BINDIR := $(PREFIX)/bin

.PHONY: all proto check lint check-unsafe test build build-optz bench install install-dropin clean

all: build

proto: $(GEN_DIR)/xdg-shell-client-protocol.h $(GEN_DIR)/xdg-shell-protocol.c \
       $(GEN_DIR)/wlr-layer-shell-unstable-v1-client-protocol.h $(GEN_DIR)/wlr-layer-shell-unstable-v1-protocol.c

$(GEN_DIR)/xdg-shell-client-protocol.h: $(XDG_SHELL_XML)
	@mkdir -p $(GEN_DIR)
	wayland-scanner client-header $< $@

$(GEN_DIR)/xdg-shell-protocol.c: $(XDG_SHELL_XML)
	@mkdir -p $(GEN_DIR)
	wayland-scanner private-code $< $@

$(GEN_DIR)/wlr-layer-shell-unstable-v1-client-protocol.h: $(LAYER_SHELL_XML)
	@mkdir -p $(GEN_DIR)
	wayland-scanner client-header $< $@

$(GEN_DIR)/wlr-layer-shell-unstable-v1-protocol.c: $(LAYER_SHELL_XML)
	@mkdir -p $(GEN_DIR)
	wayland-scanner private-code $< $@

check-unsafe:
	@echo "Checking zero-unsafe discipline across src/*.blood..."
	@if grep -rnE '\bunsafe\b|std\.Unsafe' src/; then \
		echo "FAIL: unsafe usage detected in Bloodlang sources!"; \
		exit 1; \
	fi
	@echo "PASS: 0 unsafe blocks / std.Unsafe references in src/"

check: proto check-unsafe
	$(BLOOD) check

lint: proto check-unsafe
	$(BLOOD) lint

test: proto check-unsafe
	$(BLOOD) test

build: proto check-unsafe
	@mkdir -p $(BUILD_DIR)
	$(BLOOD) build --release --opt 3 -o $(BIN)

build-optz: proto check-unsafe
	@mkdir -p $(BUILD_DIR)
	$(BLOOD) build --release --opt z -o $(BIN_OPTZ)

bench: build build-optz
	python3 bench/run_benchmark.py

install: build
	install -Dm755 $(BIN) $(DESTDIR)$(BINDIR)/osmund-shell

install-dropin: install
	ln -sf osmund-shell $(DESTDIR)$(BINDIR)/quickshell
	ln -sf osmund-shell $(DESTDIR)$(BINDIR)/qs

clean:
	rm -rf $(BUILD_DIR) $(GEN_DIR)
