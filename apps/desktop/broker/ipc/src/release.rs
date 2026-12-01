//! Native signed release/witness evidence candidate. NOT a release authority.
//! No approved anchor or trusted clock provider ships. A caller-supplied
//! CandidateAnchor is explicitly untrusted for production authorization.
//! This verifies byte snapshots only; native APT closure, actual ELF and
//! system state verification remain independent requirements.
//! No conversion into transaction::Release, no package mutation.
use crate::transaction::{Digest, Unverified};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

const MAX_META: usize = 1024 * 1024;
const MAX_ARCHIVE: usize = 128 * 1024 * 1024;
const PACKAGE: &str = crate::transaction::apt_plan::PackageIdentity::ProductCandidate.name();
const SCHEMA: &str = "LANVERIQ-AGENT-RELEASE-WITNESS-V1";

// Reuse the exact existing audit implementation, not a second parser.
// Only these build-time source bytes may be executed by the candidate.
// No runtime lookup of the build workspace or mutable checkout.
const AUDIT: &[u8] = include_bytes!("../../../../agent/tools/linux/verify-offline-agent-deb.py");
const UNIT_CHECK: &[u8] = include_bytes!("../../../../agent/tools/linux/verify-systemd-popos24.py");
const UNIT_TEMPLATE: &[u8] = include_bytes!("../../../../agent/deploy/systemd/lanveriq-agent.service");

fn stage_audit(dir: &Path) -> Result<PathBuf, Unverified> {
    // The parent is our existing private tempfile::TempDir, never a GUI path.
    // Preserve the audit's fixed relative source layout without accessing
    // anything outside the private tree.
    let tools = dir.join("apps/agent/tools/linux");
    let deploy = dir.join("apps/agent/deploy/systemd");
    fs::create_dir_all(&tools).map_err(|_| Unverified)?;
    fs::create_dir_all(&deploy).map_err(|_| Unverified)?;
    for (path, bytes) in [
        (tools.join("verify-offline-agent-deb.py"), AUDIT),
        (tools.join("verify-systemd-popos24.py"), UNIT_CHECK),
        (deploy.join("lanveriq-agent.service"), UNIT_TEMPLATE),
    ] {
        fs::write(path, bytes).map_err(|_| Unverified)?;
    }
    Ok(tools.join("verify-offline-agent-deb.py"))
}

/// Candidate inputs must eventually come from independently reviewed custody
/// and trusted time, not from a GUI, the repository or the machine clock.
/// This type cannot itself attest that those providers have been approved.
pub struct CandidateAnchor {
    pub publisher_keyring_sha256: Digest,
    pub witness_keyring_sha256: Digest,
    pub publisher_fingerprint: String,
    pub witness_fingerprint: String,
    pub approved_witness_sha256: Digest,
    pub exact_high_water: u64,
    pub trusted_epoch_candidate: u64,
}

pub struct Bundle<'a> {
    pub publisher_keyring: &'a [u8],
    pub witness_keyring: &'a [u8],
    pub inrelease: &'a [u8],
    pub manifest: &'a [u8],
    pub witness_signature: &'a [u8],
    pub archive: &'a [u8],
}

/// Review evidence only. It deliberately lacks actual installed payload
/// and APT closure facts; it cannot create a transaction authorization.
#[derive(Debug, PartialEq, Eq)]
pub struct CandidateEvidence {
    pub version: String,
    pub archive_sha256: Digest,
    pub expected_payload_sha256: Digest,
    pub inrelease_sha256: Digest,
    pub witness_sha256: Digest,
    pub sequence: u64,
}

fn digest_text(value: &str) -> Result<Digest, Unverified> {
    if value.len() != 64
        || !value.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(Unverified);
    }
    let mut digest = [0; 32];
    hex::decode_to_slice(value, &mut digest).map_err(|_| Unverified)?;
    if digest == [0; 32] {
        return Err(Unverified);
    }
    Ok(digest)
}

fn fingerprint(value: &str) -> bool {
    matches!(value.len(), 40 | 64)
        && value.bytes().all(|b| b.is_ascii_digit() || (b'A'..=b'F').contains(&b))
}

fn bounded(value: &[u8], max: usize) -> bool {
    !value.is_empty() && value.len() <= max
}

fn native(program: &str, args: &[&Path]) -> Result<Output, Unverified> {
    // Only fixed internal programs and private snapshot paths are used.
    // No shell, inherited PATH, GNUPGHOME, or user-supplied options.
    let output = Command::new("/usr/bin/timeout")
        .args(["--kill-after=1s", "15s", program])
        .args(args)
        .env_clear()
        .env("LC_ALL", "C")
        .env("PATH", "/usr/bin:/bin")
        .current_dir("/")
        .stdin(Stdio::null())
        .output()
        .map_err(|_| Unverified)?;
    if !output.status.success() || output.stdout.len() > MAX_META || output.stderr.len() > MAX_META {
        return Err(Unverified);
    }
    Ok(output)
}

pub(crate) fn sha256(path: &Path) -> Result<Digest, Unverified> {
    let output = native("/usr/bin/sha256sum", &[path])?;
    let text = std::str::from_utf8(&output.stdout).map_err(|_| Unverified)?;
    let (hash, name) = text.strip_suffix('\n').ok_or(Unverified)?
        .split_once("  ").ok_or(Unverified)?;
    if Path::new(name) != path {
        return Err(Unverified);
    }
    digest_text(hash)
}

fn verify_signature(
    home: &Path,
    keyring: &Path,
    signed: &Path,
    detached: Option<&Path>,
    expected: &str,
    plaintext: Option<&Path>,
) -> Result<(), Unverified> {
    let mut args = vec![
        Path::new("--homedir"), home,
        Path::new("--status-fd=1"),
        Path::new("--keyring"), keyring,
    ];
    if let Some(path) = plaintext {
        args.extend([Path::new("--output"), path]);
    }
    if let Some(signature) = detached {
        args.push(signature);
    }
    args.push(signed);
    let output = native("/usr/bin/gpgv", &args)?;
    let status = std::str::from_utf8(&output.stdout).map_err(|_| Unverified)?;
    let mut good = 0;
    let mut valid = 0;
    for line in status.lines() {
        let row = line.strip_prefix("[GNUPG:] ").ok_or(Unverified)?;
        let mut fields = row.split_ascii_whitespace();
        match fields.next().ok_or(Unverified)? {
            "GOODSIG" => good += 1,
            "VALIDSIG" => {
                // Pin the exact signing fingerprint; a later approved
                // signer rotation requires a new independent anchor.
                if fields.next() != Some(expected) {
                    return Err(Unverified);
                }
                valid += 1;
            }
            "BADSIG" | "ERRSIG" | "EXPSIG" | "EXPKEYSIG" | "REVKEYSIG"
            | "KEYEXPIRED" | "SIGEXPIRED" | "KEYREVOKED" | "NO_PUBKEY"
            | "NODATA" | "FAILURE" | "ERROR" => return Err(Unverified),
            _ => {}
        }
    }
    if good != 1 || valid != 1 {
        return Err(Unverified);
    }
    Ok(())
}

fn numeric(value: &str) -> Result<u64, Unverified> {
    if value.is_empty() || value.starts_with('0') || !value.bytes().all(|b| b.is_ascii_digit()) {
        return Err(Unverified);
    }
    value.parse().map_err(|_| Unverified)
}

fn parse_manifest(
    bytes: &[u8],
    anchor: &CandidateAnchor,
    release: Digest,
    archive: Digest,
    witness: Digest,
) -> Result<CandidateEvidence, Unverified> {
    let text = std::str::from_utf8(bytes).map_err(|_| Unverified)?;
    let rows: Vec<_> = text.strip_suffix('\n').ok_or(Unverified)?.split('\n').collect();
    if rows.len() != 9 || rows[0] != SCHEMA || rows[1] != format!("package={PACKAGE}") {
        return Err(Unverified);
    }
    let field = |i: usize, prefix: &str| rows[i].strip_prefix(prefix).ok_or(Unverified);
    let version = field(2, "version=")?;
    if version.is_empty() || version.len() > 180
        || !version.bytes().all(|b| b.is_ascii_alphanumeric() || b".+:~-".contains(&b))
    {
        return Err(Unverified);
    }
    let sequence = numeric(field(3, "sequence=")?)?;
    let start = numeric(field(4, "not_before=")?)?;
    let end = numeric(field(5, "not_after=")?)?;
    if sequence != anchor.exact_high_water
        || start >= end
        || anchor.trusted_epoch_candidate < start
        || anchor.trusted_epoch_candidate >= end
        || digest_text(field(6, "inrelease_sha256=")?)? != release
        || digest_text(field(7, "archive_sha256=")?)? != archive
    {
        return Err(Unverified);
    }
    Ok(CandidateEvidence {
        version: version.into(),
        archive_sha256: archive,
        expected_payload_sha256: digest_text(field(8, "payload_sha256=")?)?,
        inrelease_sha256: release,
        witness_sha256: witness,
        sequence,
    })
}

/// Verify exact byte snapshots using native gpgv and sha256sum.
/// This is deliberately not the product trust provider: no input here
/// confers release approval or permits a root package operation.
pub fn verify_candidate(
    anchor: &CandidateAnchor,
    bundle: Bundle<'_>,
) -> Result<CandidateEvidence, Unverified> {
    verify_bundle(anchor, bundle, None).map(|(evidence, _)| evidence)
}

#[derive(Debug, PartialEq, Eq)]
pub struct ArchiveEvidence {
    pub(crate) release: CandidateEvidence,
    pub(crate) packages_sha256: Digest,
    pub(crate) elf_sha256: Digest,
    pub(crate) unit_sha256: Digest,
}

impl ArchiveEvidence {
    pub fn release(&self) -> &CandidateEvidence { &self.release }
    pub fn packages_sha256(&self) -> Digest { self.packages_sha256 }
    pub fn elf_sha256(&self) -> Digest { self.elf_sha256 }
    pub fn unit_sha256(&self) -> Digest { self.unit_sha256 }
}

/// Read-only candidate verification for the exact uncompressed amd64 index.
/// No host APT update, installation, dependency closure or authority grant.
pub fn verify_package_candidate(
    anchor: &CandidateAnchor,
    bundle: Bundle<'_>,
    packages: &[u8],
) -> Result<ArchiveEvidence, Unverified> {
    let (_, archive) = verify_bundle(anchor, bundle, Some(packages))?;
    archive.ok_or(Unverified)
}

fn verify_bundle(
    anchor: &CandidateAnchor,
    bundle: Bundle<'_>,
    packages: Option<&[u8]>,
) -> Result<(CandidateEvidence, Option<ArchiveEvidence>), Unverified> {
    if !fingerprint(&anchor.publisher_fingerprint)
        || !fingerprint(&anchor.witness_fingerprint)
        || anchor.publisher_fingerprint == anchor.witness_fingerprint
        || anchor.publisher_keyring_sha256 == anchor.witness_keyring_sha256
        || anchor.exact_high_water == 0
        || anchor.trusted_epoch_candidate == 0
        || ![
            bundle.publisher_keyring, bundle.witness_keyring, bundle.inrelease,
            bundle.manifest, bundle.witness_signature,
        ].into_iter().all(|b| bounded(b, MAX_META))
        || !bounded(bundle.archive, MAX_ARCHIVE)
    {
        return Err(Unverified);
    }
    // Native verifiers only read private immutable copies of the exact
    // bytes passed in. This does not establish original source custody,
    // trusted-clock approval, or protection against a hostile local root.
    let dir = tempfile::tempdir_in("/tmp").map_err(|_| Unverified)?;
    let write = |name: &str, bytes: &[u8]| {
        let path = dir.path().join(name);
        fs::write(&path, bytes).map_err(|_| Unverified)?;
        Ok::<_, Unverified>(path)
    };
    let publisher = write("publisher.gpg", bundle.publisher_keyring)?;
    let witness_key = write("witness.gpg", bundle.witness_keyring)?;
    let release = write("InRelease", bundle.inrelease)?;
    let witness = write("witness.manifest", bundle.manifest)?;
    let signature = write("witness.sig", bundle.witness_signature)?;
    let archive = write("candidate.deb", bundle.archive)?;
    if sha256(&publisher)? != anchor.publisher_keyring_sha256
        || sha256(&witness_key)? != anchor.witness_keyring_sha256
        || sha256(&witness)? != anchor.approved_witness_sha256
    {
        return Err(Unverified);
    }
    let plaintext = dir.path().join("Release");
    verify_signature(dir.path(), &publisher, &release, None, &anchor.publisher_fingerprint,
        packages.map(|_| plaintext.as_path()))?;
    verify_signature(dir.path(), &witness_key, &witness, Some(&signature), &anchor.witness_fingerprint, None)?;
    let evidence = parse_manifest(bundle.manifest, anchor, sha256(&release)?, sha256(&archive)?, sha256(&witness)?)?;
    let Some(index) = packages else { return Ok((evidence, None)); };
    if !bounded(index, MAX_META) { return Err(Unverified); }
    let index_path = write("Packages", index)?;
    let index_hash = sha256(&index_path)?;
    let signed = fs::read_to_string(&plaintext).map_err(|_| Unverified)?;
    if signed.len() > MAX_META { return Err(Unverified); }
    verify_index(&signed, index, index_hash, &evidence, bundle.archive.len())?;
    // Same native dpkg archive/unit audit, staged from compiled-in bytes.
    // Isolated Python ignores user site and PYTHON* environment options;
    // the nested unit verifier is also run in isolated mode.
    let audit = stage_audit(dir.path())?;
    let output = native("/usr/bin/python3", &[
        Path::new("-I"), Path::new("-B"), &audit,
        Path::new("--broker-candidate"), &archive, Path::new(&evidence.version)
    ])?;
    let receipt = std::str::from_utf8(&output.stdout).map_err(|_| Unverified)?;
    let rows: Vec<_> = receipt.strip_suffix('\n').ok_or(Unverified)?.split('\n').collect();
    if rows.len() != 3 || rows[0] != "BROKER_ARCHIVE_V1" { return Err(Unverified); }
    let elf = digest_text(rows[1].strip_prefix("elf_sha256=").ok_or(Unverified)?)?;
    let unit = digest_text(rows[2].strip_prefix("unit_sha256=").ok_or(Unverified)?)?;
    if elf != evidence.expected_payload_sha256 { return Err(Unverified); }
    // Keep this evidence separate from the approved Release transaction type.
    let receipt = ArchiveEvidence {
        release: CandidateEvidence {
            version: evidence.version.clone(),
            archive_sha256: evidence.archive_sha256,
            expected_payload_sha256: evidence.expected_payload_sha256,
            inrelease_sha256: evidence.inrelease_sha256,
            witness_sha256: evidence.witness_sha256,
            sequence: evidence.sequence,
        },
        packages_sha256: index_hash, elf_sha256: elf, unit_sha256: unit,
    };
    Ok((evidence, Some(receipt)))
}

fn verify_index(
    signed: &str, index: &[u8], index_hash: Digest,
    evidence: &CandidateEvidence, archive_size: usize,
) -> Result<(), Unverified> {
    // Strict source candidate profile: one exact SHA256 entry for the
    // uncompressed Packages file; no fallback to unsigned metadata.
    let mut in_sha = false;
    let mut sections = 0;
    let mut matches = 0;
    for line in signed.lines() {
        if !line.starts_with([' ', '\t']) {
            in_sha = line == "SHA256:";
            if in_sha { sections += 1; }
            continue;
        }
        if !in_sha { continue; }
        let fields: Vec<_> = line.split_ascii_whitespace().collect();
        if fields.len() != 3 { return Err(Unverified); }
        if fields[2] == "main/binary-amd64/Packages" {
            matches += 1;
            if digest_text(fields[0])? != index_hash
                || numeric(fields[1])? != index.len() as u64 { return Err(Unverified); }
        }
    }
    if sections != 1 || matches != 1 { return Err(Unverified); }
    let text = std::str::from_utf8(index).map_err(|_| Unverified)?;
    let mut target = 0;
    for paragraph in text.trim_end_matches('\n').split("\n\n") {
        let mut fields = std::collections::BTreeMap::new();
        for line in paragraph.lines() {
            if line.starts_with([' ', '\t']) { continue; }
            let (key, value) = line.split_once(": ").ok_or(Unverified)?;
            if fields.insert(key, value).is_some() { return Err(Unverified); }
        }
        if fields.get("Package") != Some(&PACKAGE)
            || fields.get("Version") != Some(&evidence.version.as_str()) { continue; }
        target += 1;
        if fields.get("Architecture") != Some(&"amd64")
            || fields.get("SHA256").and_then(|v| digest_text(v).ok()) != Some(evidence.archive_sha256)
            || fields.get("Size").and_then(|v| numeric(v).ok()) != Some(archive_size as u64)
        { return Err(Unverified); }
    }
    if target != 1 { return Err(Unverified); }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn staged_audit_is_self_contained_and_exact() {
        let dir = tempfile::tempdir().unwrap();
        let audit = stage_audit(dir.path()).unwrap();
        assert_eq!(fs::read(&audit).unwrap(), AUDIT);
        assert_eq!(
            fs::read(audit.with_file_name("verify-systemd-popos24.py")).unwrap(),
            UNIT_CHECK
        );
        let unit = dir.path().join("apps/agent/deploy/systemd/lanveriq-agent.service");
        assert_eq!(fs::read(&unit).unwrap(), UNIT_TEMPLATE);
        let output = native("/usr/bin/python3", &[
            Path::new("-I"), Path::new("-B"),
            &audit.with_file_name("verify-systemd-popos24.py"), &unit,
        ]).unwrap();
        assert!(output.stdout.starts_with(b"PASS: static idle-only"));
    }

    fn gpg(home: &Path, args: &[&str]) -> Vec<u8> {
        let output = Command::new("/usr/bin/gpg")
            .arg("--homedir").arg(home)
            .args(["--batch", "--yes", "--pinentry-mode", "loopback", "--passphrase", ""])
            .args(args).output().unwrap();
        assert!(output.status.success(), "{}", String::from_utf8_lossy(&output.stderr));
        output.stdout
    }

    fn key(home: &Path, name: &str) -> (Vec<u8>, String) {
        fs::create_dir(home).unwrap();
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(home, fs::Permissions::from_mode(0o700)).unwrap();
        gpg(home, &["--quick-generate-key", name, "ed25519", "sign", "1d"]);
        let rows = String::from_utf8(gpg(home, &["--with-colons", "--fingerprint", "--list-keys"])).unwrap();
        let fp = rows.lines().find(|l| l.starts_with("fpr:")).unwrap()
            .split(':').nth(9).unwrap().to_owned();
        (gpg(home, &["--export"]), fp)
    }

    // Called by the existing CI-only product lifecycle driver BEFORE its
    // networkless OCI run. Verify the exact repository bytes, not a re-signed
    // duplicate archive. No conversion to an approved release or OS grant.
    #[test]
    #[ignore = "GitHub-hosted disposable product repository only"]
    fn verify_exact_product_lifecycle_repository() {
        assert_eq!(std::env::var("GITHUB_ACTIONS").as_deref(), Ok("true"));
        assert_eq!(std::env::var("RUNNER_ENVIRONMENT").as_deref(), Ok("github-hosted"));
        assert_eq!(std::env::var("LANVERIQ_CI_PACKAGE_TRANSACTION_L2").as_deref(), Ok("1"));
        let repo = std::path::PathBuf::from(std::env::var_os("LANVERIQ_CI_PRODUCT_REPO").unwrap());
        let anchors = std::path::PathBuf::from(std::env::var_os("LANVERIQ_CI_PRODUCT_ANCHOR").unwrap());
        assert!(repo.is_absolute() && anchors.is_absolute());
        let read = |name: &str| fs::read(repo.join(name)).unwrap();
        let text = |name: &str| fs::read_to_string(anchors.join(name)).unwrap()
            .strip_suffix('\n').unwrap().to_owned();
        let digest = |label: &str| digest_text(&text(&format!("{label}.sha256"))).unwrap();
        let publisher = read("keyrings/publisher.gpg");
        let witness = read("keyrings/witness.gpg");
        let signed = read("repo/dists/lab/InRelease");
        let index = read("repo/dists/lab/main/binary-amd64/Packages");
        let make_anchor = |label: &str, sequence| CandidateAnchor {
            publisher_keyring_sha256: digest("publisher"),
            witness_keyring_sha256: digest("witness-key"),
            publisher_fingerprint: text("publisher.fingerprint"),
            witness_fingerprint: text("witness.fingerprint"),
            approved_witness_sha256: digest(label),
            exact_high_water: sequence,
            trusted_epoch_candidate: numeric(&text("epoch")).unwrap(),
        };
        let current_anchor = make_anchor("witness", 2);
        let prior_anchor = make_anchor("prior-witness", 1);
        let current = read("repo/pool/main/l/lanveriq-agent/lanveriq-agent_0.1.0~dev1_amd64.deb");
        let prior = read("repo/pool/main/l/lanveriq-agent/lanveriq-agent_0.1.0~dev0_amd64.deb");
        let current_manifest = read("witness/current.manifest");
        let prior_manifest = read("witness/prior.manifest");
        let current_sig = read("witness/current.sig");
        let prior_sig = read("witness/prior.sig");
        assert_eq!(sha256(&repo.join("witness/current.sig")).unwrap(), digest("signature"));
        assert_eq!(sha256(&repo.join("witness/prior.sig")).unwrap(), digest("prior-signature"));
        let (target, historical) = crate::review::verify_set(
            crate::review::ReviewInput {
                anchor: &current_anchor,
                bundle: Bundle {
                    publisher_keyring: &publisher, witness_keyring: &witness,
                    inrelease: &signed, manifest: &current_manifest,
                    witness_signature: &current_sig, archive: &current,
                },
                packages: &index,
            },
            Some(crate::review::ReviewInput {
                anchor: &prior_anchor,
                bundle: Bundle {
                    publisher_keyring: &publisher, witness_keyring: &witness,
                    inrelease: &signed, manifest: &prior_manifest,
                    witness_signature: &prior_sig, archive: &prior,
                },
                packages: &index,
            }),
        ).unwrap();
        let historical = historical.unwrap();
        for (receipt, archive, elf, witness_label, version) in [
            (&target, "deb", "elf", "witness", "0.1.0~dev1"),
            (&historical, "prior-deb", "prior-elf", "prior-witness", "0.1.0~dev0"),
        ] {
            assert_eq!(receipt.release.version, version);
            assert_eq!(receipt.release.archive_sha256, digest(archive));
            assert_eq!(receipt.release.inrelease_sha256, digest("release"));
            assert_eq!(receipt.release.witness_sha256, digest(witness_label));
            assert_eq!(receipt.packages_sha256, digest("packages"));
            assert_eq!(receipt.elf_sha256, digest(elf));
            assert_eq!(receipt.unit_sha256, digest("unit"));
        }
        assert_ne!(target.elf_sha256, historical.elf_sha256);
        assert!(verify_package_candidate(&current_anchor, Bundle {
            publisher_keyring: &publisher, witness_keyring: &witness,
            inrelease: &signed, manifest: &current_manifest,
            witness_signature: &prior_sig, archive: &current,
        }, &index).is_err());
        println!("PASS: exact product APT repository and both archives verified by native dual signatures; CI ONLY");
    }

    #[test]
    fn real_native_signatures_and_independent_exact_anchor_reject_replay() {
        let dir = tempfile::tempdir_in("/tmp").unwrap();
        let publisher_home = dir.path().join("publisher");
        let witness_home = dir.path().join("witness");
        let (pubkey, publisher_fingerprint) = key(&publisher_home, "Lanveriq CI Publisher");
        let (witkey, witness_fingerprint) = key(&witness_home, "Lanveriq CI Witness");
        let write = |name: &str, bytes: &[u8]| {
            let p = dir.path().join(name);
            fs::write(&p, bytes).unwrap();
            p
        };
        // Genuine native .deb with a harmless ELF fixture and the exact
        // checked-in idle unit. This does not install or execute the ELF.
        let root = dir.path().join("pkg");
        let bin = root.join("usr/bin/lanveriq-agent");
        let unit = root.join("usr/lib/systemd/system/lanveriq-agent.service");
        fs::create_dir_all(bin.parent().unwrap()).unwrap();
        fs::create_dir_all(unit.parent().unwrap()).unwrap();
        fs::create_dir(root.join("DEBIAN")).unwrap();
        fs::copy("/usr/bin/true", &bin).unwrap();
        fs::write(&unit, include_bytes!("../../../../agent/deploy/systemd/lanveriq-agent.service")).unwrap();
        use std::os::unix::fs::PermissionsExt;
        for path in ["", "DEBIAN", "usr", "usr/bin", "usr/lib", "usr/lib/systemd", "usr/lib/systemd/system"] {
            fs::set_permissions(root.join(path), fs::Permissions::from_mode(0o755)).unwrap();
        }
        fs::set_permissions(&bin, fs::Permissions::from_mode(0o755)).unwrap();
        fs::set_permissions(&unit, fs::Permissions::from_mode(0o644)).unwrap();
        fs::write(root.join("DEBIAN/control"), "Package: lanveriq-agent\nVersion: 0.1.0~dev1\nArchitecture: amd64\nMaintainer: CI fixture\nDescription: Unapproved fixture\n").unwrap();
        fs::set_permissions(root.join("DEBIAN/control"), fs::Permissions::from_mode(0o644)).unwrap();
        let deb = dir.path().join("fixture.deb");
        let output = Command::new("/usr/bin/dpkg-deb").arg("--build").arg("--root-owner-group")
            .arg(&root).arg(&deb).output().unwrap();
        assert!(output.status.success());
        // The existing native signature regression also accepts the exact
        // product-identity artifact from the real Agent release build, but
        // ONLY in the explicit GitHub-hosted nonrelease CI step. This
        // replaces the harmless fixture archive, not its verification.
        let (bin, unit) = if let Some(candidate) = std::env::var_os("LANVERIQ_CI_REAL_BROKER_ARCHIVE") {
            assert_eq!(std::env::var("GITHUB_ACTIONS").as_deref(), Ok("true"));
            assert_eq!(std::env::var("RUNNER_ENVIRONMENT").as_deref(), Ok("github-hosted"));
            let candidate = std::path::PathBuf::from(candidate);
            assert_eq!(candidate.file_name().unwrap(), "lanveriq-agent_0.1.0~dev1_amd64.deb");
            assert!(fs::symlink_metadata(&candidate).unwrap().is_file());
            let before = sha256(&candidate).unwrap();
            fs::copy(&candidate, &deb).unwrap();
            assert_eq!(sha256(&deb).unwrap(), before);
            let extracted = dir.path().join("real-agent-extracted");
            let output = Command::new("/usr/bin/dpkg-deb")
                .arg("--extract").arg(&deb).arg(&extracted).output().unwrap();
            assert!(output.status.success());
            println!("CI real product-identity Agent archive: {}", hex::encode(before));
            (extracted.join("usr/bin/lanveriq-agent"),
             extracted.join("usr/lib/systemd/system/lanveriq-agent.service"))
        } else {
            (bin, unit)
        };
        let archive_bytes = fs::read(&deb).unwrap();
        let archive = archive_bytes.as_slice();
        let archive_hash = sha256(&deb).unwrap();
        let payload_hash = sha256(&bin).unwrap();
        let packages = format!("Package: lanveriq-agent\nVersion: 0.1.0~dev1\nArchitecture: amd64\nFilename: pool/fixture.deb\nSize: {}\nSHA256: {}\n\n",
            archive.len(), hex::encode(archive_hash));
        let packages_hash = sha256(&write("Packages", packages.as_bytes())).unwrap();
        let release_text = format!("Origin: Lanveriq CI only\nSHA256:\n {} {} main/binary-amd64/Packages\n",
            hex::encode(packages_hash), packages.len());
        let release = write("Release", release_text.as_bytes());
        let signed = dir.path().join("InRelease");
        gpg(&publisher_home, &["--output", signed.to_str().unwrap(), "--clearsign", release.to_str().unwrap()]);
        let inrelease = fs::read(&signed).unwrap();
        let release_hash = sha256(&signed).unwrap();
        let make = |version: &str, seq: u64| format!(
            "{SCHEMA}\npackage={PACKAGE}\nversion={version}\nsequence={seq}\nnot_before=1000\nnot_after=2000\ninrelease_sha256={}\narchive_sha256={}\npayload_sha256={}\n",
            hex::encode(release_hash), hex::encode(archive_hash), hex::encode(payload_hash)
        );
        let sign = |name: &str, manifest: &str, home: &Path| {
            let input = write(name, manifest.as_bytes());
            let sig = input.with_extension("sig");
            gpg(home, &["--output", sig.to_str().unwrap(), "--detach-sign", input.to_str().unwrap()]);
            fs::read(sig).unwrap()
        };
        let good = make("0.1.0~dev1", 2);
        let good_sig = sign("good.manifest", &good, &witness_home);
        let mut anchor = CandidateAnchor {
            publisher_keyring_sha256: sha256(&write("pub.gpg", &pubkey)).unwrap(),
            witness_keyring_sha256: sha256(&write("wit.gpg", &witkey)).unwrap(),
            publisher_fingerprint,
            witness_fingerprint,
            approved_witness_sha256: sha256(&write("anchor", good.as_bytes())).unwrap(),
            exact_high_water: 2,
            trusted_epoch_candidate: 1500,
        };
        let verify = |a: &CandidateAnchor, manifest: &str, sig: &[u8], art: &[u8]| {
            verify_candidate(a, Bundle {
                publisher_keyring: &pubkey, witness_keyring: &witkey,
                inrelease: &inrelease, manifest: manifest.as_bytes(),
                witness_signature: sig, archive: art,
            })
        };
        let result = verify(&anchor, &good, &good_sig, archive).unwrap();
        assert_eq!(result.sequence, 2);
        assert_eq!(result.archive_sha256, archive_hash);
        let verify_chain = |index: &[u8]| verify_package_candidate(&anchor, Bundle {
            publisher_keyring: &pubkey, witness_keyring: &witkey,
            inrelease: &inrelease, manifest: good.as_bytes(),
            witness_signature: &good_sig, archive,
        }, index);
        macro_rules! input {
            ($index:expr) => { crate::review::ReviewInput {
                anchor: &anchor,
                bundle: Bundle {
                    publisher_keyring: &pubkey, witness_keyring: &witkey,
                    inrelease: &inrelease, manifest: good.as_bytes(),
                    witness_signature: &good_sig, archive,
                },
                packages: $index,
            } };
        }
        let (chain, historical) = crate::review::verify_set(input!(packages.as_bytes()), None).unwrap();
        assert!(historical.is_none());
        assert_eq!(chain, verify_chain(packages.as_bytes()).unwrap());
        assert!(crate::review::verify_set(input!(b"changed index"), None).is_err());
        assert!(crate::review::verify_set(input!(packages.as_bytes()), Some(input!(packages.as_bytes()))).is_err());
        assert_eq!(chain.elf_sha256, payload_hash);
        assert_eq!(chain.unit_sha256, sha256(&unit).unwrap());
        assert_eq!(chain.packages_sha256, packages_hash);
        if std::env::var_os("LANVERIQ_CI_REAL_BROKER_ARCHIVE").is_some() {
            println!("PASS: exact real Agent product candidate archive verified by native publisher/witness, signed index and strict package audit; NOT RELEASE APPROVED");
        }
        assert!(verify_chain(b"changed index").is_err());
        assert!(verify_index(&release_text, packages.as_bytes(), packages_hash, &result, archive.len()+1).is_err());
        assert!(verify(&anchor, &good, &good_sig, b"changed").is_err());
        let forged = sign("forged.manifest", &good, &publisher_home);
        assert!(verify(&anchor, &good, &forged, archive).is_err());
        let replay = make("0.1.0~dev0", 2);
        let replay_sig = sign("replay.manifest", &replay, &witness_home);
        assert!(verify(&anchor, &replay, &replay_sig, archive).is_err());
        let old = make("0.1.0~dev0", 1);
        let old_sig = sign("old.manifest", &old, &witness_home);
        anchor.approved_witness_sha256 = sha256(&write("old-anchor", old.as_bytes())).unwrap();
        assert!(verify(&anchor, &old, &old_sig, archive).is_err());
        anchor.approved_witness_sha256 = sha256(&write("good-anchor", good.as_bytes())).unwrap();
        anchor.trusted_epoch_candidate = 2000;
        assert!(verify(&anchor, &good, &good_sig, archive).is_err());
        anchor.trusted_epoch_candidate = 999;
        assert!(verify(&anchor, &good, &good_sig, archive).is_err());
        anchor.trusted_epoch_candidate = 1500;
        anchor.witness_keyring_sha256 = anchor.publisher_keyring_sha256;
        assert!(verify(&anchor, &good, &good_sig, archive).is_err());
        for home in [&publisher_home, &witness_home] {
            let _ = Command::new("/usr/bin/gpgconf").arg("--homedir").arg(home)
                .args(["--kill", "gpg-agent"]).status();
        }
    }
}
