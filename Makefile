BLOOD ?= $(shell command -v blood 2>/dev/null || echo $(HOME)/.local/opt/blood-0.0.26/blood)
# Optional cross-compile target (e.g. aarch64-linux-gnu for Mobile/ARM64, x86_64-windows-msvc for Windows)
BLOOD_TARGET ?=

BUILD_DIR := build
BIN := $(BUILD_DIR)/osmund-shell
BIN_OPTZ := $(BUILD_DIR)/osmund-shell-optz

PREFIX ?= /usr/local
BINDIR := $(PREFIX)/bin

.PHONY: all lock check lint check-unsafe test build build-optz bench ci-bench install install-dropin clean

all: build

lock:
	$(BLOOD) pkg lock

check-unsafe:
	python3 tools/check_safe.py

check: check-unsafe
	$(BLOOD) check

lint: check-unsafe
	$(BLOOD) lint

test: check-unsafe
	$(BLOOD) test

build: check-unsafe
	@mkdir -p $(BUILD_DIR)
	$(BLOOD) build --release --opt 3 $(if $(BLOOD_TARGET),--target $(BLOOD_TARGET)) -o $(BIN)

build-optz: check-unsafe
	@mkdir -p $(BUILD_DIR)
	$(BLOOD) build --release --opt z $(if $(BLOOD_TARGET),--target $(BLOOD_TARGET)) -o $(BIN_OPTZ)

bench: build build-optz
	python3 bench/run_benchmark.py

ci-bench: build build-optz
	python3 bench/ci_bench.py --enforce-budgets

install: build
	install -Dm755 $(BIN) $(DESTDIR)$(BINDIR)/osmund-shell
	install -Dm644 -t $(DESTDIR)$(PREFIX)/share/doc/osmund-shell LICENSE THIRD-PARTY-NOTICES.md

install-dropin: install
	ln -sf osmund-shell $(DESTDIR)$(BINDIR)/quickshell
	ln -sf osmund-shell $(DESTDIR)$(BINDIR)/qs

clean:
	rm -rf $(BUILD_DIR)
