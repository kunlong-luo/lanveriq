//! Explicit disposable GitHub-hosted pairing example; never a service entrypoint.
#[cfg(target_os = "linux")]
#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    use lanveriq_agent::{
        enrollment_linux::{
            activate_reviewed_identity_once, create_offline_p256_csr, import_reviewed_leaf,
            inspect_activation_observation, inspect_reviewed_leaf, reopen_pending_receipt,
            save_pending_receipt,
        },
        enrollment_status::{ReviewedTrust, inspect_enrollment_status},
        transport::SyntheticPairingTransport,
    };
    use std::{
        fs,
        io::{BufRead, Read},
        os::unix::fs::MetadataExt,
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
    if args.next().is_some()
        || mode.as_deref().is_some_and(|v| {
            v != "--inspect"
                && v != "--import-leaf"
                && v != "--inspect-leaf"
                && v != "--activate"
                && v != "--inspect-activation"
                && v != "--status"
        })
        || !parent.is_absolute()
        || fs::canonicalize(&parent)? != parent
        || fs::metadata(&parent)?.mode() & 0o777 != 0o700
        || parent.file_name().and_then(|s| s.to_str()) != Some("lanveriq-pf01-pairing")
    {
        return Err("invalid private pairing parent".into());
    }
    let bundle = parent.join("agent");
    if let Some(mode) = mode {
        if mode == "--inspect" {
            reopen_pending_receipt(&bundle)?;
            println!("PASS: original pending identity reopened without networking");
            return Ok(());
        }
        // CI-only: use the independently provisioned public fixture issuer,
        // not the external TLS root or a CA selected by the input JSON.
        let issuer = parent
            .parent()
            .ok_or("fixture root required")?
            .join("pki/approved-client-ca.crt");
        #[derive(serde::Deserialize)]
        #[serde(deny_unknown_fields)]
        struct LeafInput {
            fingerprint: String,
            pem: Option<String>,
        }
        let mut input = Vec::new();
        std::io::stdin()
            .lock()
            .take(32769)
            .read_to_end(&mut input)?;
        if input.len() > 32768 {
            return Err("oversized public leaf input".into());
        }
        if mode == "--status" {
            #[derive(serde::Deserialize)]
            #[serde(deny_unknown_fields)]
            struct StatusInput {
                fingerprint: Option<String>,
            }
            let status: StatusInput = serde_json::from_slice(&input)?;
            let trust = status
                .fingerprint
                .as_deref()
                .map(|fingerprint| ReviewedTrust {
                    issuer: &issuer,
                    fingerprint,
                });
            println!("{}", inspect_enrollment_status(&bundle, trust).code());
            return Ok(());
        }
        let input: LeafInput = serde_json::from_slice(&input)?;
        if mode == "--import-leaf" {
            import_reviewed_leaf(
                &bundle,
                input.pem.ok_or("public leaf required")?.as_bytes(),
                &issuer,
                &input.fingerprint,
            )?;
        } else {
            if input.pem.is_some() {
                return Err("unexpected inspection material".into());
            }
            if mode == "--activate" {
                activate_reviewed_identity_once(
                    true,
                    &bundle,
                    &issuer,
                    &fs::read(ca)?,
                    &input.fingerprint,
                )
                .await?;
                println!("PASS: Rust exact activation accepted and durably recorded");
                return Ok(());
            }
            if mode == "--inspect-activation" {
                inspect_activation_observation(&bundle, &issuer, &input.fingerprint)?;
                println!("PASS: historical activation observation reopened without networking");
                return Ok(());
            }
            inspect_reviewed_leaf(&bundle, &issuer, &input.fingerprint)?;
        }
        println!("PASS: reviewed public leaf verified without networking");
        return Ok(());
    }
    let mut token = String::new();
    std::io::stdin().lock().read_line(&mut token)?;
    let token = token.trim_end();
    if token.len() != 43 {
        return Err("invalid disposable token".into());
    }
    let csr = create_offline_p256_csr(&bundle)?;
    let client =
        SyntheticPairingTransport::new("https://enroll.lanveriq.internal", &fs::read(ca)?)?;
    let receipt = client.submit(true, token, 1, &csr.public_csr_pem).await?;
    save_pending_receipt(&bundle, &receipt)?;
    println!("PASS: pending receipt saved with owner-private CSR bundle");
    Ok(())
}

#[cfg(not(target_os = "linux"))]
fn main() {
    panic!("Linux-only disposable pairing");
}
