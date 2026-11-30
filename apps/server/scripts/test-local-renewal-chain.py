#!/usr/bin/env python3
"""Testcontainers-only bridge for the renewal integration test.

No owner entry point, signing authority or real database credentials. The
production local terminal runner remains forbidden in CI. Only the synthetic
database's read-only proof transport is adapted; real staging and installation
functions are imported unchanged.
"""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

helper = Path(__file__).resolve().parents[2] / "web/scripts/local-owner-renewal.py"
spec = importlib.util.spec_from_file_location("renewal", helper)
renewal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renewal)


def main():
    action, root, container, device, epoch, old_fp, issuer, spki = sys.argv[1:]
    root = Path(root)
    assert root.is_absolute() and root.resolve() == root and root.name.startswith("junit-")
    assert re.fullmatch("[a-f0-9]{64}", container)
    assert action in ("stage", "install")
    # This test adapter cannot use the owner DB or its role.
    def test_query(_password, statement):
        result = subprocess.run(
            ["docker", "exec", "-i", container, "psql", "-X", "-w", "-qAt",
             "-U", "lanveriq_test", "-d", "lanveriq_certificate_synthetic", "-v", "ON_ERROR_STOP=1", "-f", "-"],
            input=("BEGIN READ ONLY;\n"
                   "SELECT current_database() || ':' || current_user || ':' || "
                   "current_setting('transaction_read_only');\n" + statement + "\nCOMMIT;\n").encode(),
            capture_output=True, timeout=15)
        assert result.returncode == 0, "synthetic proof query failed"
        rows = result.stdout.decode().splitlines()
        assert len(rows) == 2 and rows[0] == "lanveriq_certificate_synthetic:lanveriq_test:on"
        return rows[1]
    renewal.query = test_query
    config = root / "config"
    data = root / "data"
    identity = config / "agent/device-identity.pem"
    stage = identity.parent / "renewal-pending"
    ca, key = root / "ca.crt", root / "ca.key"
    if action == "stage":
        renewal.validate_ca(ca, key, identity, issuer, spki)
        original = identity.read_bytes()
        record = renewal.stage_leaf(stage, identity, ca, key, device, epoch, old_fp)
        assert renewal.load_stage(stage, data, config) == record
        assert renewal.proof(None, record) == "NOT_COMMITTED"
        try:
            renewal.install_committed(stage, record, lambda: renewal.proof(None, record))
        except RuntimeError as exc:
            assert str(exc) == "RENEWAL_COMMIT_NOT_PROVEN"
        else:
            raise AssertionError("installation without a committed transaction")
        assert identity.read_bytes() == original
        print("SYNTHETIC_STAGE_AND_PRECOMMIT_DENIAL=PASS")
    else:
        record = renewal.load_stage(stage, data, config)
        assert renewal.proof(None, record) == "COMMITTED"
        renewal.install_committed(stage, record, lambda: renewal.proof(None, record))
        assert not stage.exists()
        assert renewal.fingerprint(identity) == record["new_fingerprint"]
        assert renewal.digest(renewal.public_key(identity)) == spki
        assert renewal.public_key(identity) == renewal.private_public_key(identity)
        archived = list(identity.parent.glob("renewal-completed-*"))
        assert len(archived) == 1 and not (archived[0] / "new-identity.pem").exists()
        assert renewal.fingerprint(archived[0] / "old-leaf.crt") == old_fp
        print("SYNTHETIC_EXACT_COMMIT_AND_INSTALL=PASS")


if __name__ == "__main__":
    main()
