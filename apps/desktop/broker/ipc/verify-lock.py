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
    if len(sys.argv) not in (3, 4):
        raise SystemExit("expected desktop seed and candidate lock, optionally Agent seed for integration review")
    known = {key(pkg) for pkg in entries(sys.argv[1])}
    expected = {"lanveriq-desktop-broker-ipc"}
    integration = len(sys.argv) == 4
    if integration:
        known.update(key(pkg) for pkg in entries(sys.argv[3]))
        expected.add("lanveriq-broker-integration-review")
    candidate = entries(sys.argv[2])
    local = [p for p in candidate if "source" not in p]
    if len(local) != len(expected) or {p["name"] for p in local} != expected:
        raise SystemExit("unexpected local package")
    unknown = [key(p) for p in candidate if "source" in p and key(p) not in known]
    if unknown:
        raise SystemExit("unreviewed graph entries: " + repr(unknown))
    if not any(p["name"] == "zbus" and p["version"] == "5.19.0" for p in candidate):
        raise SystemExit("exact zbus version missing")
    if integration:
        for name, version in (("sqlx", "0.9.0"), ("libsqlite3-sys", "0.37.0"),
                              ("tokio", "1.54.1"), ("serde_json", "1.0.157")):
            if [p["version"] for p in candidate if p["name"] == name] != [version]:
                raise SystemExit("unexpected integration dependency: " + name)
        print("PASS: integration registry identities/checksums are a subset of reviewed desktop and Agent locks")
    else:
        print("PASS: candidate registry identities and checksums are a subset of reviewed desktop lock")
    print("Candidate lock follows (source evidence only):")
    print(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"), end="")

if __name__ == "__main__":
    main()
