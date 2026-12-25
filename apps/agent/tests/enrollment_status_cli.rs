//! Actual Agent entry point: explicit offline status, no service or networking.
#![cfg(target_os = "linux")]

use lanveriq_agent::{
    enrollment_linux::{create_offline_p256_csr, save_pending_receipt},
    transport::PendingPairingReceipt,
};
use std::{
    fs,
    os::unix::fs::{MetadataExt, PermissionsExt, symlink},
    path::Path,
    process::{Command, Output},
};

fn cli(root: &Path, args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_lanveriq-agent"))
        .env_clear()
        .env("XDG_DATA_HOME", root)
        .args(args)
        .output()
        .unwrap()
}

#[test]
fn diagnosis_is_metadata_only_preserves_existing_identity_and_never_approves() {
    let tmp = tempfile::tempdir().unwrap();
    let base = tmp.path();
    let root = base.join("lanveriq");
    let parent = root.join("enrollment");
    let check = |expected: &str| {
        let result = cli(base, &["enrollment-status", "--diagnose"]);
        assert_eq!(result.stdout, format!("{expected}\n").as_bytes());
        assert_eq!(result.status.success(), expected == "EMPTY_PRIVATE_LAYOUT");
        assert!(result.stderr.is_empty());
    };
    if fs::metadata("/proc/self").unwrap().uid() == 0 {
        check("ORDINARY_USER_REQUIRED");
        return;
    }
    check("ENROLLMENT_PARENT_MISSING");
    assert!(!root.exists());
    fs::create_dir(&root).unwrap();
    fs::set_permissions(&root, fs::Permissions::from_mode(0o700)).unwrap();
    for existing in ["agent", "pki"] {
        let path = root.join(existing);
        symlink("unavailable", &path).unwrap();
        check("EXISTING_RUNTIME_PROTECTED");
        assert!(path.is_symlink());
        fs::remove_file(path).unwrap();
    }
    symlink(base, &parent).unwrap();
    check("UNSAFE_ENROLLMENT_LAYOUT");
    fs::remove_file(&parent).unwrap();
    fs::create_dir(&parent).unwrap();
    fs::set_permissions(&parent, fs::Permissions::from_mode(0o755)).unwrap();
    check("UNSAFE_ENROLLMENT_LAYOUT");
    fs::set_permissions(&parent, fs::Permissions::from_mode(0o700)).unwrap();
    check("EMPTY_PRIVATE_LAYOUT");
    assert!(!parent.join("agent").exists());
    fs::create_dir(parent.join("agent")).unwrap();
    check("ENROLLMENT_MATERIAL_PROTECTED");
    fs::create_dir(root.join("agent")).unwrap();
    check("EXISTING_RUNTIME_PROTECTED");
    assert_eq!(fs::read_dir(parent.join("agent")).unwrap().count(), 0);
    for args in [
        &["enrollment-status", "--diagnose", "--bundle", "/tmp/other"][..],
        &["enrollment-heartbeat-loopback"][..],
        &["enrollment-heartbeat-loopback", "--confirm"][..],
    ] {
        let out = cli(base, args);
        assert!(!out.status.success() && out.stdout.is_empty());
    }
    assert_eq!(fs::read_dir(root.join("agent")).unwrap().count(), 0);
}

fn status(root: &Path, expected: &[u8]) {
    let out = cli(root, &["enrollment-status"]);
    assert!(out.status.success());
    assert_eq!(out.stdout, expected);
    assert!(out.stderr.is_empty());
}

#[test]
fn explicit_status_is_redacted_read_only_and_does_not_accept_path_or_config() {
    let root = tempfile::tempdir().unwrap();
    let base = root.path();
    let parent = base.join("lanveriq/enrollment");
    status(base, b"RECONCILIATION_REQUIRED\n");
    assert!(!parent.exists());
    fs::create_dir_all(&parent).unwrap();
    fs::set_permissions(&parent, fs::Permissions::from_mode(0o700)).unwrap();
    if fs::metadata("/proc/self").unwrap().uid() == 0 {
        status(base, b"RECONCILIATION_REQUIRED\n");
        assert!(!parent.join("agent").exists());
        return;
    }
    status(base, b"NOT_PREPARED\n");
    for args in [
        &["enrollment-prepared-handoff"][..],
        &["enrollment-prepared-handoff", "--bundle", "/tmp/other"][..],
        &["--config", "/tmp/other", "enrollment-prepared-handoff"][..],
    ] {
        let out = cli(base, args);
        assert!(!out.status.success() && out.stdout.is_empty());
        assert!(!parent.join("agent").exists());
    }
    for args in [
        &["enrollment-prepare"][..],
        &["enrollment-prepare", "--confirm"][..],
        &["enrollment-prepare", "--confirm", "--bundle", "/tmp/other"][..],
    ] {
        let out = cli(base, args);
        assert!(!out.status.success() && out.stdout.is_empty());
        assert!(!parent.join("agent").exists());
    }
    for args in [
        &["enrollment-import-reviewed-leaf"][..],
        &["enrollment-import-reviewed-leaf", "--confirm"][..],
        &[
            "enrollment-import-reviewed-leaf",
            "--confirm",
            "--issuer",
            "/tmp/ca",
        ][..],
    ] {
        let out = cli(base, args);
        assert!(!out.status.success());
        assert!(out.stdout.is_empty());
        assert!(!parent.join("agent").exists());
    }
    for args in [
        &["enrollment-pair-loopback"][..],
        &["enrollment-pair-loopback", "--confirm"][..],
        &[
            "enrollment-pair-loopback",
            "--confirm",
            "--origin",
            "https://other.example",
        ][..],
    ] {
        let out = cli(base, args);
        assert!(!out.status.success());
        assert!(out.stdout.is_empty());
        assert!(!parent.join("agent").exists());
    }
    for args in [
        &["enrollment-activate-loopback"][..],
        &["enrollment-activate-loopback", "--confirm"][..],
        &[
            "enrollment-activate-loopback",
            "--confirm",
            "--origin",
            "https://other.example",
        ][..],
    ] {
        let out = cli(base, args);
        assert!(!out.status.success());
        assert!(out.stdout.is_empty());
        assert!(!parent.join("agent").exists());
    }
    let bundle = parent.join("agent");
    assert!(!bundle.exists());
    create_offline_p256_csr(&bundle).unwrap();
    let key = bundle.join("device-p256-private.pem");
    let original = fs::read(&key).unwrap();
    let out = cli(base, &["enrollment-prepared-handoff"]);
    assert!(!out.status.success() && out.stdout.is_empty());
    assert_eq!(fs::read(&key).unwrap(), original);
    status(base, b"RECONCILIATION_REQUIRED\n");
    let wire = serde_json::json!({
        "schema_version": 1,
        "device_id": uuid::Uuid::now_v7(),
        "request_id": uuid::Uuid::now_v7(),
        "enrollment_state": "pending_certificate",
        "server_time": "2026-12-02T03:00:00Z"
    });
    // The external integration test constructs only disposable wire data.
    // The real public custody API revalidates the typed receipt itself;
    // keep the internal HTTP parser private.
    let mut invalid_wire = wire.clone();
    invalid_wire["schema_version"] = serde_json::json!(2);
    let invalid: PendingPairingReceipt = serde_json::from_value(invalid_wire).unwrap();
    assert!(save_pending_receipt(&bundle, &invalid).is_err());
    assert!(!bundle.join("pending-device.json").exists());
    status(base, b"RECONCILIATION_REQUIRED\n");
    let receipt: PendingPairingReceipt = serde_json::from_value(wire).unwrap();
    save_pending_receipt(&bundle, &receipt).unwrap();
    let pending = bundle.join("pending-device.json");
    let original_pending = fs::read(&pending).unwrap();
    status(base, b"AWAITING_REVIEW\n");
    let stage = bundle.join(".activation-intent.staging");
    fs::write(&stage, b"interrupted").unwrap();
    status(base, b"RECONCILIATION_REQUIRED\n");
    assert_eq!(fs::read(&stage).unwrap(), b"interrupted");
    fs::remove_file(stage).unwrap();
    status(base, b"AWAITING_REVIEW\n");
    let leaf = bundle.join("client-leaf.pem");
    fs::write(&leaf, b"unreviewed").unwrap();
    status(base, b"RECONCILIATION_REQUIRED\n");
    assert_eq!(fs::read(&key).unwrap(), original);
    assert_eq!(fs::read(&pending).unwrap(), original_pending);
    assert_eq!(fs::read(&leaf).unwrap(), b"unreviewed");

    for args in [
        &["enrollment-status", "--bundle", "/tmp/arbitrary"][..],
        &["--config", "/tmp/arbitrary", "enrollment-status"][..],
    ] {
        let out = cli(base, args);
        assert!(!out.status.success());
        assert!(out.stdout.is_empty());
    }
    let alias = base.join("alias");
    symlink(base, &alias).unwrap();
    status(&alias, b"RECONCILIATION_REQUIRED\n");
    fs::set_permissions(&parent, fs::Permissions::from_mode(0o755)).unwrap();
    status(base, b"RECONCILIATION_REQUIRED\n");
    assert_eq!(fs::read(&key).unwrap(), original);
    assert_eq!(fs::read(&pending).unwrap(), original_pending);
}

#[test]
fn home_fallback_and_explicit_invalid_xdg_do_not_create_directories() {
    let home = tempfile::tempdir().unwrap();
    let parent = home.path().join(".local/share/lanveriq/enrollment");
    fs::create_dir_all(&parent).unwrap();
    fs::set_permissions(&parent, fs::Permissions::from_mode(0o700)).unwrap();
    let expected = if fs::metadata("/proc/self").unwrap().uid() == 0 {
        &b"RECONCILIATION_REQUIRED\n"[..]
    } else {
        &b"NOT_PREPARED\n"[..]
    };
    for xdg in [None, Some(""), Some("relative")] {
        let mut command = Command::new(env!("CARGO_BIN_EXE_lanveriq-agent"));
        command
            .env_clear()
            .env("HOME", home.path())
            .arg("enrollment-status");
        if let Some(value) = xdg {
            command.env("XDG_DATA_HOME", value);
        }
        let out = command.output().unwrap();
        assert!(out.status.success());
        assert!(out.stderr.is_empty());
        assert_eq!(
            out.stdout,
            if xdg == Some("relative") {
                &b"RECONCILIATION_REQUIRED\n"[..]
            } else {
                expected
            }
        );
        assert!(!parent.join("agent").exists());
    }
}
