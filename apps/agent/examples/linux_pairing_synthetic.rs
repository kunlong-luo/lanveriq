//! Explicit disposable GitHub-hosted pairing example; never a service entrypoint.
#[cfg(target_os = "linux")]
#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    use lanveriq_agent::enrollment_execution::{
        EnrollmentOperation, EnrollmentOutcome, EnrollmentSession,
    };
    use std::{
        fs,
        io::Read,
        os::unix::fs::{FileTypeExt, MetadataExt},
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
    let mode = args.next();
    let heartbeat = mode.as_deref() == Some(std::ffi::OsStr::new("--heartbeat"));
    let owner = fs::metadata("/proc/self")?.uid();
    if args.next().is_some()
        || owner == 0
        || !parent.is_absolute()
        || fs::canonicalize(&parent)? != parent
        || !fs::metadata(&parent)?.is_dir()
        || fs::metadata(&parent)?.uid() != owner
        || fs::metadata(&parent)?.mode() & 0o777 != 0o700
        || parent.file_name().and_then(|s| s.to_str()) != Some("lanveriq-pf01-pairing")
    {
        return Err("invalid private pairing parent".into());
    }
    let root = parent.parent().ok_or("fixture root required")?;
    let root_meta = fs::metadata(root)?;
    if root_meta.uid() != owner || root_meta.mode() & 0o777 != 0o700 {
        return Err("invalid private fixture root".into());
    }
    // Restrict the disposable adapter to anonymous inherited pipes. This
    // checks the channel shape, not the identity of its same-UID writer.
    let pipe = |fd: &str| -> Result<PathBuf, Box<dyn std::error::Error>> {
        let target = fs::read_link(fd)?;
        if !fs::metadata(fd)?.file_type().is_fifo()
            || !target.to_string_lossy().starts_with("pipe:[")
        {
            return Err("anonymous fixture pipe required".into());
        }
        Ok(target)
    };
    let output = pipe("/proc/self/fd/1")?;
    if mode.as_deref() != Some(std::ffi::OsStr::new("--inspect"))
        && pipe("/proc/self/fd/0")? == output
    {
        return Err("distinct fixture pipes required".into());
    }
    // Public server trust is provisioned by the fixture, never by an input
    // frame. Reject alternative paths, symlinks and non-regular files.
    if ca != root.join("public-caddy-root.crt")
        || fs::canonicalize(&ca)? != ca
        || !fs::symlink_metadata(&ca)?.is_file()
    {
        return Err("invalid fixture server trust path".into());
    }
    let bundle = parent.join("agent");
    if heartbeat {
        use lanveriq_agent::{
            heartbeat_runtime::{HeartbeatAttemptOutcome, run_explicit_heartbeat_once},
            store::OutboxStore,
            transport::{AgentTlsTransport, Heartbeat},
        };
        use std::time::{SystemTime, UNIX_EPOCH};

        let accepted: serde_json::Value =
            serde_json::from_slice(&fs::read(bundle.join("activation-accepted.json"))?)?;
        let device: uuid::Uuid = serde_json::from_value(accepted["device_id"].clone())?;
        let mut sent_at = String::new();
        std::io::stdin().take(32).read_to_string(&mut sent_at)?;
        if sent_at.len() != 20 || !sent_at.ends_with('Z') {
            return Err("bounded synthetic UTC time required".into());
        }
        let mut identity = fs::read(bundle.join("client-leaf.pem"))?;
        identity.push(b'\n');
        identity.extend_from_slice(&fs::read(bundle.join("device-p256-private.pem"))?);
        let transport =
            AgentTlsTransport::new("https://agent.lanveriq.internal", &fs::read(ca)?, &identity)
                .map_err(|_| "SO01 heartbeat transport setup")?;
        let store = OutboxStore::open(&root.join("so01-heartbeat.sqlite"))
            .await
            .map_err(|_| "SO01 heartbeat SQLite setup")?;
        let now = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
        let outcome = run_explicit_heartbeat_once(&store, device, true, now, 30, |id| {
            let mut body = Heartbeat::synthetic(device, sent_at);
            body.request_id = id;
            async move { transport.send_heartbeat(&body).await }
        })
        .await
        .map_err(|_| "SO01 heartbeat transport or durable checkpoint failure")?;
        if outcome != HeartbeatAttemptOutcome::Accepted {
            return Err("SO01 heartbeat exact ACK refused".into());
        }
        println!("PASS: exact mTLS heartbeat acknowledged and recorded in SQLite");
        return Ok(());
    }
    let operation = EnrollmentOperation::from_mode(mode.as_deref())?;
    let issuer = root.join("pki/approved-client-ca.crt");
    let session = EnrollmentSession::new(&bundle, operation, &issuer, &ca);
    match session.run(true, 1, std::io::stdin().lock()).await? {
        EnrollmentOutcome::Pending => {
            println!("PASS: pending receipt saved with owner-private CSR bundle");
        }
        EnrollmentOutcome::PendingInspected => {
            println!("PASS: original pending identity reopened without networking");
        }
        EnrollmentOutcome::LeafVerified => {
            println!("PASS: reviewed public leaf verified without networking");
        }
        EnrollmentOutcome::Accepted => {
            println!("PASS: Rust exact activation accepted and durably recorded");
        }
        EnrollmentOutcome::AcceptanceInspected => {
            println!("PASS: historical activation observation reopened without networking");
        }
        EnrollmentOutcome::Recovered(status) => println!("{}", status.code()),
    }
    Ok(())
}

#[cfg(not(target_os = "linux"))]
fn main() {
    panic!("Linux-only disposable pairing");
}
