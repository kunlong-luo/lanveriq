import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("renewal", Path(__file__).with_name("local-owner-renewal.py"))
renewal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renewal)
DEVICE = "00000000-0000-7000-8000-000000000001"
EPOCH = "00000000-0000-7000-8000-000000000002"


class RenewalTests(unittest.TestCase):
    def test_real_openssl_stage_preserves_key_and_requires_exact_commit_for_install(self):
        import os
        old_umask = os.umask(0o077)
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                config = root / "config"
                agent = config / "agent"
                agent.mkdir(parents=True, mode=0o700)
                data = root / "data"
                stage = agent / "renewal-pending"
                ca = root / "ca.crt"
                key = root / "ca.key"
                agent_key = root / "agent.key"
                identity = agent / "device-identity.pem"
                renewal.crypto("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                    "-noenc", "-keyout", str(key), "-out", str(ca), "-days", "5", "-subj", "/CN=Disposable CA",
                    "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
                renewal.crypto("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                               "-out", str(agent_key))
                csr = root / "old.csr"
                renewal.crypto("req", "-new", "-key", str(agent_key), "-subj", "/CN=Disposable device",
                               "-out", str(csr))
                ext = root / "ext.cnf"
                ext.write_text("[leaf]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                               "extendedKeyUsage=clientAuth\nsubjectAltName=URI:urn:uuid:" + DEVICE + "\n")
                leaf = renewal.crypto("x509", "-req", "-in", str(csr), "-CA", str(ca), "-CAkey", str(key),
                    "-set_serial", "5", "-days", "1", "-extfile", str(ext), "-extensions", "leaf")
                identity.write_bytes(leaf + agent_key.read_bytes())
                old = identity.read_bytes()
                spki = renewal.digest(renewal.public_key(identity))
                issuer = renewal.fingerprint(ca)
                renewal.validate_ca(ca, key, identity, issuer, spki)
                with self.assertRaises(RuntimeError):
                    renewal.validate_ca(ca, agent_key, identity, issuer, spki)
                with self.assertRaises(RuntimeError):
                    renewal.validate_ca(ca, key, identity, "0" * 64, spki)
                rec = renewal.stage_leaf(stage, identity, ca, key, DEVICE, EPOCH, renewal.fingerprint(identity))
                self.assertEqual(renewal.load_stage(stage, data, config), rec)
                self.assertEqual(identity.read_bytes(), old)
                self.assertEqual(renewal.public_key(stage / "new-leaf.crt"), renewal.public_key(identity))
                for state in ("NOT_COMMITTED", "CONFLICT"):
                    with self.assertRaisesRegex(RuntimeError, "COMMIT_NOT_PROVEN"):
                        renewal.install_committed(stage, rec, lambda: state)
                    self.assertEqual(identity.read_bytes(), old)
                # A failure after atomic rename leaves a resumable journal.
                with patch.object(renewal, "sync_dir", side_effect=[None, OSError("simulated interruption")]):
                    with self.assertRaises(OSError):
                        renewal.install_committed(stage, rec, lambda: "COMMITTED")
                self.assertTrue(stage.exists())
                self.assertEqual(renewal.digest(identity.read_bytes()), rec["new_digest"])
                renewal.install_committed(stage, rec, lambda: "COMMITTED")
                self.assertFalse(stage.exists())
                self.assertEqual(renewal.fingerprint(identity), rec["new_fingerprint"])
                archived = list(agent.glob("renewal-completed-*"))
                self.assertEqual(len(archived), 1)
                self.assertFalse((archived[0] / "new-identity.pem").exists())
                self.assertTrue((archived[0] / "old-leaf.crt").exists())
        finally:
            os.umask(old_umask)

    def test_shared_owner_operation_lock_rejects_parallel_mutator(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with renewal.hb.operation_lock(root):
                with self.assertRaisesRegex(RuntimeError, "LOCAL_OPERATION_ALREADY_RUNNING"):
                    with renewal.hb.operation_lock(root):
                        self.fail("parallel mutation allowed")
            with renewal.hb.operation_lock(root):
                pass

    def test_conflicting_target_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            identity = root / "identity.pem"
            identity.write_bytes(b"unexpected")
            identity.chmod(0o600)
            record = {"identity": str(identity), "old_digest": renewal.digest(b"old"),
                      "new_digest": renewal.digest(b"new")}
            with self.assertRaisesRegex(RuntimeError, "IDENTITY_CHANGED"):
                renewal.install_committed(root / "stage", record, lambda: "COMMITTED")
            self.assertEqual(identity.read_bytes(), b"unexpected")


if __name__ == "__main__":
    unittest.main()
