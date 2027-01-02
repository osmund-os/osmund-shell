#!/usr/bin/env python3
"""Enforces 100% pure Bloodlang discipline: ZERO Rust, ZERO C/assembly, ZERO unsafe, ZERO stand-ins."""
import pathlib
import re
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parent.parent
files = subprocess.run(
    ["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=root, capture_output=True, text=True, check=True
).stdout.split("\n")
bad = []
blood_count = 0
for name in filter(None, files):
    path = root / name
    if not path.is_file():
        continue
    if path.suffix in {".rs"} or path.name in {"Cargo.toml", "Cargo.lock"}:
        bad.append(f"{name}: Rust code forbidden (100% pure Bloodlang)")
        continue
    if path.suffix in {".c", ".h", ".cc", ".cpp", ".hpp", ".s", ".S", ".asm", ".m"}:
        bad.append(f"{name}: C or assembly forbidden (100% pure Bloodlang)")
        continue
    if path.suffix != ".blood":
        continue
    blood_count += 1
    for n, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        code = re.sub(r"//.*", "", line)
        if re.search(r"\bunsafe\b|\bstd\.Unsafe\b|\bno_mangle\b", code):
            bad.append(f"{name}:{n}: unsafe")
        if re.search(r"\b(todo|unimplemented)!|\b(stub|dummy|placeholder)\b", line, re.I) and "placeholderText" not in line:
            bad.append(f"{name}:{n}: stand-in: {line.strip()[:80]}")
if "c_sources" in (root / "package.blood").read_text(encoding="utf-8"):
    bad.append("package.blood: builds C")
licence = root / "LICENSE"
if not licence.is_file() or not licence.read_text(encoding="utf-8").startswith("MIT License\n"):
    bad.append("LICENSE: missing, or not MIT")
print("\n".join(bad) or f"PASS: 100% Pure Bloodlang ({blood_count} .blood files): 0 Rust, 0 C, 0 unsafe, 0 stand-ins")
sys.exit(bool(bad))
