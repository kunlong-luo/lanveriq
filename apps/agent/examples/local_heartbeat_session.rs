//! Compatibility entry for the existing MVP-15 owner-local operation.
//! The Agent CLI and this example share one implementation.
#[cfg(target_os = "linux")]
mod linux {
    use clap::Parser;
    use std::path::PathBuf;

    #[derive(Parser)]
    struct Args {
        /// Consent to one local session and confirm all other writers stopped.
        #[arg(long)]
        approve_local_session: bool,
        /// Existing owner-private Plan A TOML from approved local records.
        #[arg(long)]
        profile: PathBuf,
    }

    pub async fn run() -> Result<(), &'static str> {
        let args = Args::parse();
        lanveriq_agent::runtime::run_local_heartbeat_session(
            &args.profile,
            args.approve_local_session,
        )
        .await
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn compatibility_arguments_require_profile_and_do_not_default_to_consent() {
            assert!(Args::try_parse_from(["session"]).is_err());
            let args = Args::try_parse_from(["session", "--profile", "/tmp/profile"]).unwrap();
            assert!(!args.approve_local_session);
        }
    }
}

#[cfg(target_os = "linux")]
#[tokio::main]
async fn main() -> std::process::ExitCode {
    match linux::run().await {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(code) => {
            eprintln!("STOP: {code}");
            std::process::ExitCode::from(2)
        }
    }
}

#[cfg(not(target_os = "linux"))]
fn main() -> std::process::ExitCode {
    eprintln!("STOP: Linux local development only");
    std::process::ExitCode::from(2)
}
