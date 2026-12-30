#!/usr/bin/env python3
"""Fails when the shell contains anything the compilers can't vouch for: C, `unsafe`, or a stand-in."""
import pathlib
import re
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parent.parent
files = subprocess.run(
    ["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=root, capture_output=True, text=True, check=True
).stdout.split("\n")
bad = []
count = {".blood": 0, ".rs": 0}
for name in filter(None, files):
    path = root / name
    if not path.is_file():
        continue
    if path.suffix in {".c", ".h", ".cc", ".cpp", ".hpp", ".s", ".S", ".asm", ".m"}:
        bad.append(f"{name}: C or assembly")
    if path.suffix not in count:
        continue
    count[path.suffix] += 1
    for n, line in enumerate(path.read_text().split("\n"), 1):
        code = re.sub(r"//.*", "", line).replace("forbid(unsafe_code)", "")
        if re.search(r"\bunsafe\b|\bstd\.Unsafe\b|\bno_mangle\b", code):
            bad.append(f"{name}:{n}: unsafe")
        if re.search(r"\b(todo|unimplemented)!|\b(stub|dummy|placeholder)\b", line, re.I) and "placeholderText" not in line:
            bad.append(f"{name}:{n}: stand-in: {line.strip()[:80]}")
if "#![forbid(unsafe_code)]" not in (root / "native/src/lib.rs").read_text():
    bad.append("native/src/lib.rs: must forbid unsafe code")
if "c_sources" in (root / "package.blood").read_text():
    bad.append("package.blood: builds C")
print("\n".join(bad) or f"PASS: {count['.blood']} Bloodlang and {count['.rs']} Rust files: no C, no unsafe, no stand-ins")
sys.exit(bool(bad))
