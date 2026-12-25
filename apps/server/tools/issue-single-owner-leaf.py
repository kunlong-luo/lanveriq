#!/usr/bin/env python3
"""Issue the reviewed public device leaf on the Owner's offline Linux computer."""

import argparse
from datetime import datetime, timedelta, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import uuid

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID, SignatureAlgorithmOID


def read_file(path, limit, private=False):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
        info = os.fstat(file.fileno())
        if (not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit
                or (private and (info.st_uid != os.geteuid() or info.st_nlink != 1
                                 or stat.S_IMODE(info.st_mode) not in (0o400, 0o600)))):
            raise ValueError("Invalid input file")
        data = file.read(limit + 1)
        if len(data) != info.st_size:
            raise ValueError("Input changed")
        return data


def one_pem(data, label):
    pattern = rb"-----BEGIN " + label + rb"-----\r?\n(?:[A-Za-z0-9+/=]+\r?\n)+-----END " + label + rb"-----\s*"
    if not re.fullmatch(pattern, data):
        raise ValueError("Expected a single PEM object")
    return data


def spki(key):
    return key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def canonical_uuid(value, version=None):
    parsed = uuid.UUID(value)
    if str(parsed) != value or not parsed.int or (version is not None and parsed.version != version):
        raise ValueError("Invalid identifier")
    return parsed


def read_review(path, device):
    def no_duplicate_keys(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("Duplicate review field")
        return result

    review = json.loads(read_file(path, 32768), object_pairs_hook=no_duplicate_keys)
    if (not isinstance(review, dict) or set(review) != {
            "deviceId", "groupId", "publicPem", "csrSha256", "spkiSha256"}
            or canonical_uuid(review["deviceId"], 7) != device):
        raise ValueError("Review binding mismatch")
    canonical_uuid(review["groupId"])
    csr = x509.load_pem_x509_csr(one_pem(review["publicPem"].encode("ascii"), b"CERTIFICATE REQUEST"))
    public_key = csr.public_key()
    if (not isinstance(public_key, ec.EllipticCurvePublicKey) or not isinstance(public_key.curve, ec.SECP256R1)
            or csr.signature_algorithm_oid != SignatureAlgorithmOID.ECDSA_WITH_SHA256 or not csr.is_signature_valid
            or sha256(csr.public_bytes(serialization.Encoding.DER)) != review["csrSha256"]
            or sha256(spki(public_key)) != review["spkiSha256"]):
        raise ValueError("Invalid CSR")
    return public_key, review["csrSha256"]


def checked_issuer(args):
    ca = x509.load_pem_x509_certificate(one_pem(read_file(args.ca_cert, 16384), b"CERTIFICATE"))
    issuer_digest = ca.fingerprint(hashes.SHA256()).hex()
    if issuer_digest != args.issuer_sha256:
        raise ValueError("Issuer pin mismatch")
    ca.verify_directly_issued_by(ca)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    expires = now + timedelta(days=1)
    if (not ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
            or not ca.extensions.get_extension_for_class(x509.KeyUsage).value.key_cert_sign
            or ca.not_valid_before.replace(tzinfo=timezone.utc) > now
            or ca.not_valid_after.replace(tzinfo=timezone.utc) < expires):
        raise ValueError("Issuer cannot issue this leaf")

    return ca, issuer_digest, now, expires


def issue(args, device, public_key, csr_digest, issuer):
    if not args.approve_issuance or args.check_only or args.ca_key is None:
        raise ValueError("Explicit issuance approval required")
    directory = args.ca_key.parent
    info = directory.lstat()
    if (not args.ca_key.is_absolute() or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("Private CA directory required")
    ca, issuer_digest, now, expires = issuer
    # Keep one output per issuer and CSR even across concurrent invocations.
    # Never copy CSR-provided subject, SAN or other extensions.
    output = directory / f"issued-{issuer_digest}-{csr_digest}.pem"
    if output.exists() or output.is_symlink():
        raise FileExistsError
    encrypted = args.encrypted_key
    if encrypted and not sys.stdin.isatty():
        raise ValueError("An interactive terminal is required for an encrypted key")
    password = getpass.getpass("Offline CA key passphrase: ").encode() if encrypted else None
    key = serialization.load_pem_private_key(read_file(args.ca_key, 32768, private=True), password)
    if spki(key.public_key()) != spki(ca.public_key()):
        raise ValueError("Issuer key mismatch")
    leaf = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, str(device))]))
            .issuer_name(ca.subject).public_key(public_key).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(expires)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
            .add_extension(x509.SubjectAlternativeName([x509.UniformResourceIdentifier(f"urn:uuid:{device}")]),
                           critical=False)
            .sign(key, hashes.SHA256()))
    leaf.verify_directly_issued_by(ca)
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".issuance-") as temporary:
        temporary.write(leaf.public_bytes(serialization.Encoding.PEM))
        temporary.flush()
        os.fsync(temporary.fileno())
        os.link(temporary.name, output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--review", type=Path, required=True, help="Public console CSR review JSON")
    parser.add_argument("--device", required=True, help="Independently confirmed device UUID")
    parser.add_argument("--ca-cert", type=Path, required=True)
    parser.add_argument("--ca-key", type=Path, help="Private key for approved issuance only")
    parser.add_argument("--issuer-sha256", required=True, help="Independently verified CA certificate DER digest")
    parser.add_argument("--encrypted-key", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--approve-issuance", action="store_true")
    mode.add_argument("--check-only", action="store_true", help="Verify public inputs only. No signing or key access.")
    args = parser.parse_args()
    if args.check_only and (args.ca_key is not None or args.encrypted_key):
        parser.error("Public review does not accept private key options")
    if args.approve_issuance and args.ca_key is None:
        parser.error("Approved issuance requires --ca-key")
    reason = "DEVICE_ID_INVALID"
    try:
        device = canonical_uuid(args.device, 7)
        reason = "CSR_REVIEW_INVALID"
        public_key, csr_digest = read_review(args.review, device)
        reason = "ISSUER_CHECK_FAILED"
        issuer = checked_issuer(args)
        if args.check_only:
            print("PUBLIC_REVIEW_VALID_NO_ISSUANCE")
            return
        reason = "KEY_CUSTODY_OR_OUTPUT_REFUSED"
        print(issue(args, device, public_key, csr_digest, issuer))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, InvalidSignature,
            UnsupportedAlgorithm, x509.ExtensionNotFound, x509.DuplicateExtension, RecursionError):
        sys.exit("Issuance refused. " + reason)


if __name__ == "__main__":
    main()
