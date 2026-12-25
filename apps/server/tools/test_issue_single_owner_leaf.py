import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


DEVICE = "00000000-0000-7000-8000-000000000001"
GROUP = "00000000-0000-7000-8000-000000000002"


class OwnerSignerTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.key = self.root / "issuer.key"
        self.cert = self.root / "issuer.pem"
        self.review = self.root / "review.json"
        self.make_issuer()
        self.make_review()

    def make_issuer(self, expired=False):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Disposable Owner CA")])
        now = datetime.now(timezone.utc)
        self.issuer = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                       .public_key(key.public_key()).serial_number(x509.random_serial_number())
                       .not_valid_before(now - timedelta(days=2))
                       .not_valid_after(now + timedelta(days=-1 if expired else 2))
                       .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                       .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False),
                                      critical=True)
                       .sign(key, hashes.SHA256()))
        self.cert.write_bytes(self.issuer.public_bytes(serialization.Encoding.PEM))
        self.key.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                               serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self.key.chmod(0o600)

    def make_review(self, curve=None, corrupt=False):
        key = ec.generate_private_key(curve or ec.SECP256R1())
        csr = (x509.CertificateSigningRequestBuilder()
               .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Untrusted CSR subject")]))
               .add_extension(x509.SubjectAlternativeName([x509.DNSName("untrusted.invalid")]), critical=False)
               .sign(key, hashes.SHA256()))
        der = csr.public_bytes(serialization.Encoding.DER)
        if corrupt:
            der = der[:-1] + bytes([der[-1] ^ 1])
        pem = b"-----BEGIN CERTIFICATE REQUEST-----\n" + base64.encodebytes(der) + b"-----END CERTIFICATE REQUEST-----\n"
        self.review.write_text(json.dumps({
            "deviceId": DEVICE, "groupId": GROUP, "publicPem": pem.decode(),
            "csrSha256": hashlib.sha256(der).hexdigest(),
            "spkiSha256": hashlib.sha256(key.public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest(),
        }))

    def sign(self, *extra):
        return subprocess.run([sys.executable, str(Path(__file__).with_name("issue-single-owner-leaf.py")),
                               "--review", str(self.review), "--device", DEVICE,
                               "--ca-key", str(self.key), "--ca-cert", str(self.cert),
                               "--issuer-sha256", self.issuer.fingerprint(hashes.SHA256()).hex(), *extra],
                              capture_output=True, text=True, timeout=10)

    def check_public(self, *extra):
        return subprocess.run([sys.executable, str(Path(__file__).with_name("issue-single-owner-leaf.py")),
                               "--check-only", "--review", str(self.review), "--device", DEVICE,
                               "--ca-cert", str(self.cert),
                               "--issuer-sha256", self.issuer.fingerprint(hashes.SHA256()).hex(), *extra],
                              capture_output=True, text=True, timeout=10)

    def test_public_preflight_needs_no_private_key_and_cannot_sign(self):
        self.key.unlink()
        before = set(self.root.iterdir())
        result = self.check_public()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("PUBLIC_REVIEW_VALID_NO_ISSUANCE\n", result.stdout)
        for args in [("--approve-issuance",), ("--encrypted-key",), ("--ca-key", str(self.key))]:
            result = self.check_public(*args)
            self.assertNotEqual(0, result.returncode)
            self.assertEqual("", result.stdout)
            self.assertNotIn(str(self.root), result.stderr)
        self.assertEqual(before, set(self.root.iterdir()))

    def test_public_preflight_rejects_bad_inputs_without_echoing_them(self):
        for args, reason in [
                (("--device", ""), "DEVICE_ID_INVALID"),
                (("--issuer-sha256", "0" * 64), "ISSUER_CHECK_FAILED"),
                (("--review", str(self.root / "missing")), "CSR_REVIEW_INVALID")]:
            result = self.check_public(*args)
            self.assertNotEqual(0, result.returncode)
            self.assertEqual("", result.stdout)
            self.assertIn(reason, result.stderr)
            self.assertNotIn(str(self.root), result.stderr)
        self.make_review(corrupt=True)
        self.assertIn("CSR_REVIEW_INVALID", self.check_public().stderr)
        self.make_review()
        self.make_issuer(expired=True)
        self.assertIn("ISSUER_CHECK_FAILED", self.check_public().stderr)
        self.assertEqual([], list(self.root.glob("issued-*.pem")))

    def assert_refused(self, *extra):
        result = self.sign(*extra)
        self.assertNotEqual(0, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertEqual([], list(self.root.glob("issued-*.pem")))

    def test_issues_client_only_leaf_without_csr_extensions_and_refuses_duplicate(self):
        result = self.sign("--approve-issuance")
        self.assertEqual(0, result.returncode, result.stderr)
        target = Path(result.stdout.strip())
        before = target.read_bytes()
        leaf = x509.load_pem_x509_certificate(before)
        leaf.verify_directly_issued_by(self.issuer)
        self.assertEqual([x509.UniformResourceIdentifier(f"urn:uuid:{DEVICE}")],
                         list(leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value))
        self.assertEqual([ExtendedKeyUsageOID.CLIENT_AUTH],
                         list(leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value))
        self.assertFalse(leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
        self.assertNotEqual(0, self.sign("--approve-issuance").returncode)
        self.assertEqual(before, target.read_bytes())
        self.assertEqual([], list(self.root.glob(".issuance-*")))

    def test_refuses_missing_approval_wrong_device_pin_and_public_private_key(self):
        self.assert_refused()
        self.assert_refused("--approve-issuance", "--device", GROUP)
        self.assert_refused("--approve-issuance", "--issuer-sha256", "0" * 64)
        self.key.chmod(0o644)
        self.assert_refused("--approve-issuance")

    def test_refuses_wrong_curve_bad_signature_and_expired_issuer(self):
        self.make_review(curve=ec.SECP384R1())
        self.assert_refused("--approve-issuance")
        self.make_review(corrupt=True)
        self.assert_refused("--approve-issuance")
        self.make_review()
        self.make_issuer(expired=True)
        self.assert_refused("--approve-issuance")
