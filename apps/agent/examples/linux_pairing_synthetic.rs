//! Explicit disposable GitHub-hosted pairing example; never a service entrypoint.
#[cfg(target_os = "linux")]
#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    use lanveriq_agent::{
        enrollment_execution::EnrollmentExecution, enrollment_status::ReviewedTrust,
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
    let execution = EnrollmentExecution::new(&bundle);
    if let Some(mode) = mode {
        if mode == "--inspect" {
            execution.inspect_pending()?;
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
            println!("{}", execution.status(trust).code());
            return Ok(());
        }
        let input: LeafInput = serde_json::from_slice(&input)?;
        let trust = ReviewedTrust {
            issuer: &issuer,
            fingerprint: &input.fingerprint,
        };
        if mode == "--import-leaf" {
            execution.import_leaf(
                true,
                input.pem.ok_or("public leaf required")?.as_bytes(),
                trust,
            )?;
        } else {
            if input.pem.is_some() {
                return Err("unexpected inspection material".into());
            }
            if mode == "--activate" {
                execution
                    .activate_synthetic_once(true, trust, &fs::read(ca)?)
                    .await?;
                println!("PASS: Rust exact activation accepted and durably recorded");
                return Ok(());
            }
            if mode == "--inspect-activation" {
                execution.inspect_acceptance(trust)?;
                println!("PASS: historical activation observation reopened without networking");
                return Ok(());
            }
            execution.inspect_leaf(trust)?;
        }
        println!("PASS: reviewed public leaf verified without networking");
        return Ok(());
    }
    let mut token = String::new();
    std::io::stdin().lock().take(46).read_line(&mut token)?;
    let token = token.trim_end_matches(['\r', '\n']);
    execution
        .pair_synthetic_once(true, token, 1, &fs::read(ca)?)
        .await?;
    println!("PASS: pending receipt saved with owner-private CSR bundle");
    Ok(())
}

#[cfg(not(target_os = "linux"))]
fn main() {
    panic!("Linux-only disposable pairing");
}
