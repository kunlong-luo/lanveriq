//! Actual Agent entry point: explicit offline status, no service or networking.
#![cfg(target_os = "linux")]

use lanveriq_agent::{
    enrollment_linux::{create_offline_p256_csr, save_pending_receipt},
    transport::parse_pairing_receipt,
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
    let bundle = parent.join("agent");
    assert!(!bundle.exists());
    create_offline_p256_csr(&bundle).unwrap();
    let key = bundle.join("device-p256-private.pem");
    let original = fs::read(&key).unwrap();
    status(base, b"RECONCILIATION_REQUIRED\n");
    let wire = serde_json::json!({
        "schema_version": 1,
        "device_id": uuid::Uuid::now_v7(),
        "request_id": uuid::Uuid::now_v7(),
        "enrollment_state": "pending_certificate",
        "server_time": "2026-12-02T03:00:00Z"
    });
    let receipt = parse_pairing_receipt(202, &serde_json::to_vec(&wire).unwrap()).unwrap();
    save_pending_receipt(&bundle, &receipt).unwrap();
    let pending = bundle.join("pending-device.json");
    let original_pending = fs::read(&pending).unwrap();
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
}
