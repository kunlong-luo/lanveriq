//! Synthetic-only development rehearsal. No real identity, network, CA or storage.
#[cfg(target_os = "linux")]
mod linux {
    use lanveriq_agent::enrollment_linux::create_offline_p256_csr;
    use std::fs::{self, Permissions};
    use std::io::{BufRead, BufReader, Read, Write};
    use std::os::unix::fs::{MetadataExt, PermissionsExt};
    use std::path::Path;
    use std::process::{Command, Stdio};

    const REQUEST: &[u8] = b"LANVERIQ_SYNTHETIC_CSR_V1\n";

    fn requested(reader: impl Read) -> bool {
        let mut message = Vec::new();
        BufReader::new(reader)
            .take(32)
            .read_until(b'\n', &mut message)
            .is_ok()
            && message == REQUEST
    }

    fn rehearse(parent: &Path) -> bool {
        let Ok(temp) = tempfile::Builder::new()
            .prefix("lanveriq-synthetic-enrollment.")
            .permissions(Permissions::from_mode(0o700))
            .tempdir_in(parent)
        else {
            return false;
        };
        let generated = create_offline_p256_csr(&temp.path().join("synthetic-only")).is_ok();
        // A success response requires explicit deletion, not just Drop.
        let cleaned = temp.close().is_ok();
        generated && cleaned
    }

    pub fn run() -> bool {
        let mut args = std::env::args_os().skip(1);
        if args.next().as_deref() != Some(std::ffi::OsStr::new("--approve-synthetic-rehearsal"))
            || args.next().is_some()
        {
            return false;
        }
        let Ok(meta) = fs::metadata("/proc/self") else {
            return false;
        };
        let uid = meta.uid();
        if uid == 0 {
            return false;
        }
        let executable = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../desktop/target/debug/lanveriq-desktop-gpui-candidate");
        let Ok(meta) = fs::symlink_metadata(&executable) else {
            return false;
        };
        if !meta.is_file() || meta.uid() != uid || meta.mode() & 0o022 != 0 {
            return false;
        }
        let Ok(mut child) = Command::new(executable)
            .arg("--local-enrollment-rehearsal")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
        else {
            return false;
        };
        // Only after the explicit fixed request, create disposable material.
        let prepared = child.stdout.take().is_some_and(requested) && rehearse(Path::new("/tmp"));
        if let Some(mut input) = child.stdin.take() {
            let reply: &[u8] = if prepared {
                b"PREPARED\n"
            } else {
                b"REJECTED\n"
            };
            let _ = input.write_all(reply);
        }
        child.wait().is_ok_and(|status| status.success()) && prepared
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn real_synthetic_csr_is_generated_and_removed() {
            let root = tempfile::tempdir().unwrap();
            assert!(rehearse(root.path()));
            assert_eq!(fs::read_dir(root.path()).unwrap().count(), 0);
        }

        #[test]
        fn no_request_or_wrong_mode_does_not_create_material() {
            let root = tempfile::tempdir().unwrap();
            for request in [
                &b""[..],
                &b"LANVERIQ_LOCAL_PROBE_V1\n"[..],
                &b"LANVERIQ_SYNTHETIC_CSR_V1 extra\n"[..],
                &b"LANVERIQ_SYNTHETIC_CSR_V1"[..],
            ] {
                assert!(!(requested(request) && rehearse(root.path())));
                assert_eq!(fs::read_dir(root.path()).unwrap().count(), 0);
            }
            assert!(requested(REQUEST));
        }
    }
}

#[cfg(target_os = "linux")]
fn main() {
    if linux::run() {
        println!("PASS: synthetic CSR rehearsal cleaned up; no registration");
    } else {
        eprintln!("STOP: rehearsal not completed");
        std::process::exit(2);
    }
}

#[cfg(not(target_os = "linux"))]
fn main() {
    std::process::exit(2);
}
