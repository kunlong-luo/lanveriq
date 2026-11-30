#!/usr/bin/env python3
"""Require candidate resolution to reuse only exact reviewed desktop lock entries."""
import pathlib
import sys
import tomllib

def entries(path):
    with pathlib.Path(path).open("rb") as file:
        return tomllib.load(file)["package"]

def key(pkg):
    return tuple(pkg.get(field) for field in ("name", "version", "source", "checksum"))

def main():
    if len(sys.argv) != 3:
        raise SystemExit("expected desktop seed and candidate lock")
    known = {key(pkg) for pkg in entries(sys.argv[1])}
    candidate = entries(sys.argv[2])
    local = [p for p in candidate if "source" not in p]
    if len(local) != 1 or local[0]["name"] != "lanveriq-desktop-broker-ipc":
        raise SystemExit("unexpected local package")
    unknown = [key(p) for p in candidate if "source" in p and key(p) not in known]
    if unknown:
        raise SystemExit("unreviewed graph entries: " + repr(unknown))
    if not any(p["name"] == "zbus" and p["version"] == "5.19.0" for p in candidate):
        raise SystemExit("exact zbus version missing")
    print("PASS: candidate registry identities and checksums are a subset of reviewed desktop lock")
    print("Candidate lock follows (source evidence only):")
    print(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"), end="")

if __name__ == "__main__":
    main()
