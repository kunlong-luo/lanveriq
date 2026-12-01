#!/usr/bin/env python3
"""Prepare existing signed APT fixture and launch a disposable CI-only OCI."""
import hashlib
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("apt_fixture", ROOT / "verify_desktop_agent_signed_apt_oci_lab.py")
apt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apt)


def verify_product_repository(repo, anchor, homes, public):
    """One actual signed APT repo; both manifests bind those same bytes."""
    witness_dir = repo / 'witness'
    witness_dir.mkdir()
    apt.private_signer(homes['witness'], public / 'witness.gpg', 'witness')
    (repo / 'keyrings/witness.gpg').write_bytes((public / 'witness.gpg').read_bytes())
    now = int(time.time())
    (anchor / 'epoch').write_text(f'{now}\n', encoding='ascii')

    def digest(label):
        return (anchor / f'{label}.sha256').read_text(encoding='ascii').strip()

    def seal(label, file):
        (anchor / f'{label}.sha256').write_text(
            hashlib.sha256(file.read_bytes()).hexdigest() + '\n', encoding='ascii')

    for role, label in (('publisher', 'publisher'), ('witness', 'witness-key')):
        seal(label, repo / f'keyrings/{role}.gpg')
        listing = apt.run(('gpg', '--batch', '--homedir', str(homes[role]),
                           '--with-colons', '--fingerprint', '--list-keys')).stdout.decode('ascii')
        fingerprints = [row.split(':')[9] for row in listing.splitlines()
                        if row.startswith('fpr:')]
        apt.check(len(fingerprints) == 1, 'exact fixture signing fingerprint required')
        (anchor / f'{role}.fingerprint').write_text(fingerprints[0] + '\n', encoding='ascii')
    seal('packages', repo / 'repo/dists/lab/main/binary-amd64/Packages')
    for role, version, sequence, archive, elf, witness, signature in (
        ('current', apt.VERSION, 2, 'deb', 'elf', 'witness', 'signature'),
        ('prior', apt.PRIOR_VERSION, 1, 'prior-deb', 'prior-elf', 'prior-witness', 'prior-signature'),
    ):
        manifest = witness_dir / f'{role}.manifest'
        sig = witness_dir / f'{role}.sig'
        manifest.write_text(
            'LANVERIQ-AGENT-RELEASE-WITNESS-V1\npackage=lanveriq-agent\n'
            f'version={version}\nsequence={sequence}\nnot_before={now - 60}\n'
            f'not_after={now + 3600}\ninrelease_sha256={digest("release")}\n'
            f'archive_sha256={digest(archive)}\npayload_sha256={digest(elf)}\n',
            encoding='ascii')
        apt.detached_witness_signature(homes['witness'], manifest, sig)
        seal(witness, manifest)
        seal(signature, sig)
    # Use the native Rust verifier with its committed locked dependencies.
    # No private key enters the container; separate anchor and repo are RO.
    result = subprocess.run(
        ('cargo', '+1.100.0', 'test', '--locked', '--manifest-path',
         str(apt.ROOT / 'apps/desktop/broker/ipc/Cargo.toml'), '--lib',
         'release::tests::verify_exact_product_lifecycle_repository',
         '--', '--ignored', '--exact', '--nocapture'),
        env={**os.environ, 'LANVERIQ_CI_PRODUCT_REPO': str(repo),
             'LANVERIQ_CI_PRODUCT_ANCHOR': str(anchor)},
        capture_output=True, timeout=300, check=False)
    print(result.stdout.decode('utf-8', 'replace'), flush=True)
    if result.returncode:
        print(result.stderr.decode('utf-8', 'replace'), file=sys.stderr, flush=True)
    apt.check(result.returncode == 0 and b'1 passed' in result.stdout and
              b'PASS: exact product APT repository and both archives verified' in result.stdout,
              'actual product repository native verification required')


def product_lifecycle(base, homes, public, rust_test, product, historical_elf):
    """Same audited current artifact, distinct pinned prior ELF, direct OCI only."""
    apt.check(product.name == 'lanveriq-agent_0.1.0~dev1_amd64.deb'
              and product.is_file() and not product.is_symlink(), 'exact product candidate required')
    apt.run((sys.executable, str(apt.AUDIT), '--broker-candidate', str(product), apt.VERSION))
    historical_elf = apt.verify_historical_agent_checkout(historical_elf)
    prior = apt.create_prior_version_archive(
        product, base / 'lanveriq-agent_0.1.0~dev0_amd64.deb',
        historical_elf, package='lanveriq-agent')
    apt.run((sys.executable, str(apt.AUDIT), '--broker-candidate', str(prior), apt.PRIOR_VERSION))
    current_payload, prior_payload = base / 'product-current', base / 'product-prior'
    for artifact, payload in ((product, current_payload), (prior, prior_payload)):
        apt.run(('dpkg-deb', '--extract', str(artifact), str(payload)))
    current_elf = current_payload / 'usr/bin/lanveriq-agent'
    prior_elf = prior_payload / 'usr/bin/lanveriq-agent'
    digests = apt.require_distinct_elf_bytes(current_elf.read_bytes(), prior_elf.read_bytes())
    apt.check(prior_elf.read_bytes() == historical_elf.read_bytes(), 'historical ELF mismatch')
    repo = base / 'product-repo'
    repo.mkdir()
    apt.prepare_case(repo, product, apt.SOURCE_DISTINCT_CASES[0], homes, public,
                     distinct_historical=prior, elf_digests=digests, package='lanveriq-agent')
    anchor = base / 'product-anchor'
    anchor.mkdir()
    for label, file in (
        ('deb', product), ('prior-deb', prior),
        ('release', repo / 'repo/dists/lab/InRelease'),
        ('elf', current_elf), ('prior-elf', prior_elf),
        ('unit', current_payload / 'usr/lib/systemd/system/lanveriq-agent.service'),
    ):
        (anchor / (label + '.sha256')).write_text(
            hashlib.sha256(file.read_bytes()).hexdigest() + '\n', encoding='ascii')
    homes['witness'] = base / 'product-witness-gnupg'
    verify_product_repository(repo, anchor, homes, public)
    print('CI product lifecycle target archive:', hashlib.sha256(product.read_bytes()).hexdigest(), flush=True)
    print('CI product lifecycle distinct ELF:', *digests, flush=True)
    binary = pathlib.Path(rust_test).resolve(strict=True)
    apt.check(binary.is_file() and os.access(binary, os.X_OK), 'Rust test executable required')
    cmd = ['docker', 'run', '--rm', '--interactive', '--network', 'none',
           '--pids-limit', '128', '--memory', '512m', '--cpus', '1',
           '--mount', f'type=bind,src={ROOT},dst=/mnt/lanveriq-broker-source,readonly',
           '--mount', f'type=bind,src={repo},dst=/mnt/lanveriq-lab,readonly',
           '--mount', f'type=bind,src={anchor},dst=/mnt/lanveriq-anchor,readonly',
           '--mount', f'type=bind,src={binary},dst=/mnt/rust-broker-test,readonly',
           '--env', 'LANVERIQ_CI_PACKAGE_TRANSACTION_L2=disposable-oci-only',
           '--env', 'LANVERIQ_CI_PACKAGE_CASE=upgrade',
           '--env', 'LANVERIQ_LIFECYCLE_AUTH_L2=disposable-oci-only',
           '--env', 'LANVERIQ_RUST_BROKER_OCI=disposable-only',
           '--env', 'LANVERIQ_RUST_DIRECT_APT=disposable-only',
           '--env', 'LANVERIQ_RUST_PRODUCT_APT=disposable-only',
           '--entrypoint', '/bin/bash', 'lanveriq-polkit-runtime-ci-only:local',
           '-seuo', 'pipefail']
    subprocess.run(cmd, input=(ROOT / 'test_polkit_ci_lifecycle_oci.sh').read_bytes(),
                   timeout=240, check=True)


def main():
    apt.check(os.getenv("GITHUB_ACTIONS") == "true"
              and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
              and os.getenv("LANVERIQ_CI_PACKAGE_TRANSACTION_L2") == "1"
              and os.geteuid() != 0 and len(sys.argv) == 2,
              "authorized disposable GitHub-hosted CI only")
    archive = pathlib.Path(sys.argv[1])
    apt.check(archive.name == apt.NAME and archive.is_file() and not archive.is_symlink(),
              "exact audited preview archive required")
    archive = archive.resolve(strict=True)
    apt.run((sys.executable, str(apt.AUDIT), str(archive)))
    with tempfile.TemporaryDirectory(prefix="lanveriq-ci-package-") as temp:
        base = pathlib.Path(temp)
        public = base / "public"
        public.mkdir()
        homes = {}
        for role in ("publisher", "attacker"):
            homes[role] = base / (role + "-gnupg")
            apt.private_signer(homes[role], public / (role + ".gpg"), role)
        prior = apt.create_prior_version_archive(archive, base / apt.PRIOR_NAME)
        for case in ("approved", "tampered-deb", "wrong-signer", "upgrade"):
            repo = base / (case + "-repo")
            repo.mkdir()
            repository_case = ("wrong-signer" if case == "wrong-signer" else
                               apt.VERSION_CASES[0] if case == "upgrade" else
                               "signed-install-reinstall-remove")
            apt.prepare_case(repo, archive, repository_case, homes, public,
                             historical=prior if case == "upgrade" else None)
            anchor = base / (case + "-anchor")
            anchor.mkdir()
            payload = base / (case + "-payload")
            apt.run(("dpkg-deb", "--extract", str(archive), str(payload)))
            for label, file in (
                ("deb", archive), ("release", repo / "repo/dists/lab/InRelease"),
                ("elf", payload / "usr/bin/lanveriq-agent"),
                ("unit", payload / "usr/lib/systemd/system/lanveriq-agent.service"),
            ):
                (anchor / (label + ".sha256")).write_text(
                    hashlib.sha256(file.read_bytes()).hexdigest() + "\n", encoding="ascii")
            if case == "upgrade":
                (anchor / "prior-deb.sha256").write_text(
                    hashlib.sha256(prior.read_bytes()).hexdigest() + "\n", encoding="ascii")
            if case == "tampered-deb":
                target = repo / "repo/pool/main/l/lanveriq-agent-offline-preview" / apt.NAME
                with target.open("ab") as file:
                    file.write(b"CI tamper after signing and anchor creation")
            # No secret mount or host socket. The signing homes remain outside OCI.
            cmd = ["docker", "run", "--rm", "--interactive", "--network", "none",
                   "--pids-limit", "128", "--memory", "512m", "--cpus", "1",
                   "--mount", f"type=bind,src={ROOT},dst=/mnt/lanveriq-broker-source,readonly",
                   "--mount", f"type=bind,src={repo},dst=/mnt/lanveriq-lab,readonly",
                   "--mount", f"type=bind,src={anchor},dst=/mnt/lanveriq-anchor,readonly",
                   "--env", "LANVERIQ_CI_PACKAGE_TRANSACTION_L2=disposable-oci-only",
                   "--env", f"LANVERIQ_CI_PACKAGE_CASE={case}",
                   "--env", "LANVERIQ_LIFECYCLE_AUTH_L2=disposable-oci-only",
                   "--entrypoint", "/bin/bash", "lanveriq-polkit-runtime-ci-only:local",
                   "-seuo", "pipefail"]
            subprocess.run(cmd, input=(ROOT / "test_polkit_ci_lifecycle_oci.sh").read_bytes(),
                           timeout=240, check=True)
            # Separate clean container, reusing the identical signed fixture.
            # Optional binary is a compiled Rust test, never a host executable
            # installed by this driver. Existing four cases remain mandatory.
            rust_test = os.getenv("LANVERIQ_RUST_BROKER_TEST")
            if case == "upgrade" and rust_test:
                binary = pathlib.Path(rust_test).resolve(strict=True)
                apt.check(binary.is_file() and os.access(binary, os.X_OK),
                          "Rust broker test executable required")
                extra = ["--mount", f"type=bind,src={binary},dst=/mnt/rust-broker-test,readonly",
                         "--env", "LANVERIQ_RUST_BROKER_OCI=disposable-only"]
                pos = cmd.index("--entrypoint")
                subprocess.run(cmd[:pos] + extra + cmd[pos:],
                               input=(ROOT / "test_polkit_ci_lifecycle_oci.sh").read_bytes(),
                               timeout=240, check=True)
                subprocess.run(cmd[:pos] + extra +
                               ["--env", "LANVERIQ_RUST_DIRECT_APT=disposable-only"] + cmd[pos:],
                               input=(ROOT / "test_polkit_ci_lifecycle_oci.sh").read_bytes(),
                               timeout=240, check=True)
        product = os.getenv('LANVERIQ_CI_REAL_BROKER_ARCHIVE')
        if product:
            historical = os.getenv('LANVERIQ_CI_HISTORICAL_AGENT_ELF')
            apt.check(rust_test and historical, 'product mode requires existing Rust test and pinned historical ELF')
            product_lifecycle(base, homes, public, rust_test, pathlib.Path(product),
                              pathlib.Path(historical))


if __name__ == "__main__":
    main()
