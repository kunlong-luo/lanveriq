//! Explicit disposable GitHub-hosted pairing example; never a service entrypoint.
#[cfg(target_os = "linux")]
#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    use lanveriq_agent::{
        enrollment_linux::create_offline_p256_csr, transport::SyntheticPairingTransport,
    };
    use std::{
        fs::{self, OpenOptions},
        io::{BufRead, Write},
        os::unix::fs::{MetadataExt, OpenOptionsExt},
        path::PathBuf,
    };

    if std::env::var("GITHUB_ACTIONS").as_deref() != Ok("true")
        || std::env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted")
        || std::env::var("LANVERIQ_SYNTHETIC_PF01_PAIRING").as_deref() != Ok("1")
    {
        return Err("disposable pairing gate required".into());
    }
    let mut args = std::env::args_os().skip(1);
    let parent = PathBuf::from(args.next().ok_or("private parent required")?);
    let ca = PathBuf::from(args.next().ok_or("public trust root required")?);
    if args.next().is_some()
        || !parent.is_absolute()
        || fs::canonicalize(&parent)? != parent
        || fs::metadata(&parent)?.mode() & 0o777 != 0o700
        || parent.file_name().and_then(|s| s.to_str()) != Some("lanveriq-pf01-pairing")
    {
        return Err("invalid private pairing parent".into());
    }
    let mut token = String::new();
    std::io::stdin().lock().read_line(&mut token)?;
    let token = token.trim_end();
    if token.len() != 43 {
        return Err("invalid disposable token".into());
    }
    let bundle = parent.join("agent");
    let csr = create_offline_p256_csr(&bundle)?;
    let client =
        SyntheticPairingTransport::new("https://enroll.lanveriq.internal", &fs::read(ca)?)?;
    let receipt = client.submit(true, token, 1, &csr.public_csr_pem).await?;
    // A create-new file cannot overwrite an existing identity or receipt.
    // On uncertainty the original key bundle is retained for reconciliation.
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(bundle.join("pending-device.json"))?;
    serde_json::to_writer(
        &mut file,
        &serde_json::json!({
            "schema_version": 1,
            "device_id": receipt.device_id,
            "request_id": receipt.request_id,
            "enrollment_state": "pending_certificate",
            "server_time": receipt.server_time,
        }),
    )?;
    file.write_all(b"\n")?;
    file.sync_all()?;
    println!("PASS: pending receipt saved with owner-private CSR bundle");
    Ok(())
}

#[cfg(not(target_os = "linux"))]
fn main() {
    panic!("Linux-only disposable pairing");
}
