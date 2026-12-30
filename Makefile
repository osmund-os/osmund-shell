BLOOD ?= $(shell command -v blood 2>/dev/null || echo $(HOME)/.local/opt/blood-0.0.26/blood)
CARGO ?= cargo
# Set for another processor, for example aarch64-unknown-linux-gnu
RUST_TARGET ?=

BUILD_DIR := build
BIN := $(BUILD_DIR)/osmund-shell
BIN_OPTZ := $(BUILD_DIR)/osmund-shell-optz

PREFIX ?= /usr/local
BINDIR := $(PREFIX)/bin

.PHONY: all native check lint check-unsafe test build build-optz bench ci-bench install install-dropin clean

all: build

# Wayland, keyboard maps, fonts and images, in Rust that isn't allowed any `unsafe`
NATIVE_LIB := native/lib/libosmund_shell_native.a

native: $(NATIVE_LIB)

$(NATIVE_LIB): native/Cargo.toml native/Cargo.lock $(wildcard native/src/*.rs)
	$(CARGO) build --release --locked --manifest-path native/Cargo.toml $(if $(RUST_TARGET),--target $(RUST_TARGET))
	@mkdir -p native/lib
	cp native/target/$(if $(RUST_TARGET),$(RUST_TARGET)/)release/libosmund_shell_native.a $@

check-unsafe:
	python3 tools/check_safe.py

check: native check-unsafe
	$(BLOOD) check

lint: native check-unsafe
	$(BLOOD) lint

test: native check-unsafe
	$(BLOOD) test
	$(CARGO) test --locked --manifest-path native/Cargo.toml

build: native check-unsafe
	@mkdir -p $(BUILD_DIR)
	$(BLOOD) build --release --opt 3 -o $(BIN)

build-optz: native check-unsafe
	@mkdir -p $(BUILD_DIR)
	$(BLOOD) build --release --opt z -o $(BIN_OPTZ)

bench: build build-optz
	python3 bench/run_benchmark.py

ci-bench: build build-optz
	python3 bench/ci_bench.py --enforce-budgets

install: build
	install -Dm755 $(BIN) $(DESTDIR)$(BINDIR)/osmund-shell

install-dropin: install
	ln -sf osmund-shell $(DESTDIR)$(BINDIR)/quickshell
	ln -sf osmund-shell $(DESTDIR)$(BINDIR)/qs

clean:
	rm -rf $(BUILD_DIR) native/lib native/target
