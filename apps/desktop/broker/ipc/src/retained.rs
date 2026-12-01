//! Bounded read-only retained tree evidence, Linux amd64 candidate only.
//! No data export, deletion, backup, recovery, or authority grant.
//! Open each child relative to a pinned directory descriptor; never follow
//! a link inside the tree. The DynamicUser state alias is checked separately.
//! Not an atomic filesystem snapshot or protection from a hostile root.
use crate::transaction::{Digest, Unverified};
use std::fs::{self, File, Metadata, OpenOptions};
use std::io::{Seek, SeekFrom, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Component, Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const CONFIG: &str = "/etc/lanveriq-agent";
const STATE: &str = "/var/lib/private/lanveriq-agent";
const ALIAS: &str = "/var/lib/lanveriq-agent";
const MAX_ENTRIES: usize = 512;
const MAX_BYTES: u64 = 256 * 1024 * 1024;
// Linux amd64 open flags; no unsafe or new dependency.
const NOFOLLOW_NONBLOCK: i32 = 0o400000 | 0o4000;
const DIRECTORY: i32 = 0o200000;

fn fd_path(file: &File) -> PathBuf {
    PathBuf::from(format!("/proc/self/fd/{}", file.as_raw_fd()))
}

fn open(path: &Path, directory: bool) -> std::io::Result<File> {
    OpenOptions::new()
        .read(true)
        .custom_flags(NOFOLLOW_NONBLOCK | if directory { DIRECTORY } else { 0 })
        .open(path)
}

fn same(a: &Metadata, b: &Metadata) -> bool {
    a.dev() == b.dev()
        && a.ino() == b.ino()
        && a.mode() == b.mode()
        && a.uid() == b.uid()
        && a.gid() == b.gid()
        && a.nlink() == b.nlink()
        && a.len() == b.len()
        && a.mtime() == b.mtime()
        && a.mtime_nsec() == b.mtime_nsec()
        && a.ctime() == b.ctime()
        && a.ctime_nsec() == b.ctime_nsec()
}

// Walk root-owned non-writable ancestor directories using pinned fds.
fn parent(path: &Path) -> Result<Option<File>, Unverified> {
    let path = path.parent().ok_or(Unverified)?;
    let mut current = open(Path::new("/"), true).map_err(|_| Unverified)?;
    for part in path.components() {
        match part {
            Component::RootDir => {}
            Component::Normal(name) => {
                let child = fd_path(&current).join(name);
                current = match open(&child, true) {
                    Ok(file) => file,
                    Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
                    Err(_) => return Err(Unverified),
                };
                let m = current.metadata().map_err(|_| Unverified)?;
                if m.uid() != 0 || m.gid() != 0 || m.mode() & 0o022 != 0 {
                    return Err(Unverified);
                }
            }
            _ => return Err(Unverified),
        }
    }
    Ok(Some(current))
}

fn digest_file(file: &File) -> Result<Digest, Unverified> {
    let output = Command::new("/usr/bin/timeout")
        .args(["--kill-after=1s", "5s", "/usr/bin/sha256sum"])
        .env_clear()
        .env("LC_ALL", "C")
        .stdin(Stdio::from(file.try_clone().map_err(|_| Unverified)?))
        .stderr(Stdio::null())
        .output()
        .map_err(|_| Unverified)?;
    if !output.status.success() || output.stdout.len() != 68 {
        return Err(Unverified);
    }
    let raw = std::str::from_utf8(&output.stdout).map_err(|_| Unverified)?;
    let mut digest = [0; 32];
    hex::decode_to_slice(raw.strip_suffix("  -\n").ok_or(Unverified)?, &mut digest)
        .map_err(|_| Unverified)?;
    Ok(digest)
}

struct Scan {
    manifest: File,
    entries: usize,
    bytes: u64,
    deadline: Instant,
}

impl Scan {
    fn new() -> Result<Self, Unverified> {
        Ok(Self {
            manifest: tempfile::tempfile().map_err(|_| Unverified)?,
            entries: 0,
            bytes: 0,
            deadline: Instant::now() + Duration::from_secs(20),
        })
    }

    fn record(&mut self, text: &str) -> Result<(), Unverified> {
        if Instant::now() >= self.deadline {
            return Err(Unverified);
        }
        self.manifest
            .write_all(text.as_bytes())
            .map_err(|_| Unverified)
    }

    fn entry(
        &mut self,
        path: &Path,
        label: &str,
        depth: usize,
        device: Option<u64>,
    ) -> Result<(), Unverified> {
        self.entries += 1;
        if self.entries > MAX_ENTRIES || depth > 12 || Instant::now() >= self.deadline {
            return Err(Unverified);
        }
        let before = fs::symlink_metadata(path).map_err(|_| Unverified)?;
        if before.mode() & 0o7022 != 0 || device.is_some_and(|dev| dev != before.dev()) {
            return Err(Unverified);
        }
        let directory = before.is_dir();
        if !directory && (!before.is_file() || before.nlink() != 1) {
            return Err(Unverified);
        }
        let file = open(path, directory).map_err(|_| Unverified)?;
        if !same(&before, &file.metadata().map_err(|_| Unverified)?) {
            return Err(Unverified);
        }
        self.record(&format!(
            "{label}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}\n",
            before.dev(),
            before.ino(),
            before.mode(),
            before.uid(),
            before.gid(),
            before.nlink(),
            before.mtime(),
            before.mtime_nsec(),
            before.ctime(),
            before.ctime_nsec()
        ))?;
        if directory {
            let mut names = Vec::new();
            for entry in fs::read_dir(fd_path(&file)).map_err(|_| Unverified)? {
                if names.len() >= MAX_ENTRIES || Instant::now() >= self.deadline {
                    return Err(Unverified);
                }
                let name = entry.map_err(|_| Unverified)?.file_name();
                let name = name.to_str().ok_or(Unverified)?;
                if name.is_empty()
                    || name.len() > 128
                    || !name
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
                {
                    return Err(Unverified);
                }
                names.push(name.to_owned());
            }
            names.sort_unstable();
            for name in names {
                self.entry(
                    &fd_path(&file).join(&name),
                    &format!("{label}/{name}"),
                    depth + 1,
                    Some(before.dev()),
                )?;
            }
        } else {
            self.bytes = self.bytes.checked_add(before.len()).ok_or(Unverified)?;
            if self.bytes > MAX_BYTES {
                return Err(Unverified);
            }
            let digest = digest_file(&file)?;
            self.record(&format!("bytes|{}|{}\n", before.len(), hex::encode(digest)))?;
        }
        if !same(&before, &file.metadata().map_err(|_| Unverified)?)
            || !same(
                &before,
                &fs::symlink_metadata(path).map_err(|_| Unverified)?,
            )
        {
            return Err(Unverified);
        }
        Ok(())
    }

    fn tree(&mut self, path: &Path, label: &str) -> Result<(), Unverified> {
        match fs::symlink_metadata(path) {
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
                self.record(&format!("{label}|absent\n"))
            }
            Ok(m) if m.is_dir() => self.entry(path, label, 0, None),
            _ => Err(Unverified),
        }
    }

    fn fixed_tree(&mut self, path: &str, label: &str) -> Result<(), Unverified> {
        let path = Path::new(path);
        match parent(path)? {
            Some(dir) => self.tree(
                &fd_path(&dir).join(path.file_name().ok_or(Unverified)?),
                label,
            ),
            None => self.record(&format!("{label}|absent\n")),
        }
    }

    fn finish(mut self) -> Result<Digest, Unverified> {
        self.manifest
            .seek(SeekFrom::Start(0))
            .map_err(|_| Unverified)?;
        digest_file(&self.manifest)
    }
}

/// Fixed roots only; do not traverse the public DynamicUser symlink.
pub(crate) fn observe() -> Result<Digest, Unverified> {
    let mut scan = Scan::new()?;
    let alias = Path::new(ALIAS);
    let parent = parent(alias)?.ok_or(Unverified)?;
    let alias = fd_path(&parent).join(alias.file_name().ok_or(Unverified)?);
    match fs::symlink_metadata(&alias) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => scan.record("alias|absent\n")?,
        Ok(m) if m.file_type().is_symlink() && m.uid() == 0 && m.gid() == 0 => {
            let target = fs::read_link(&alias).map_err(|_| Unverified)?;
            if target != Path::new(STATE) && target != Path::new("private/lanveriq-agent") {
                return Err(Unverified);
            }
            scan.record(&format!(
                "alias|{}|{}|{}\n",
                m.dev(),
                m.ino(),
                target.display()
            ))?;
            if !same(&m, &fs::symlink_metadata(&alias).map_err(|_| Unverified)?) {
                return Err(Unverified);
            }
        }
        _ => return Err(Unverified),
    }
    scan.fixed_tree(CONFIG, "config")?;
    scan.fixed_tree(STATE, "state")?;
    scan.finish()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::{PermissionsExt, symlink};

    fn fixture(path: &Path) -> Result<Digest, Unverified> {
        let mut scan = Scan::new()?;
        scan.tree(path, "fixture")?;
        scan.finish()
    }

    #[test]
    fn retained_digest_binds_contents_metadata_presence_and_rejects_links() {
        let temp = tempfile::tempdir().unwrap();
        let tree = temp.path().join("state");
        let missing = fixture(&tree).unwrap();
        fs::create_dir(&tree).unwrap();
        let empty = fixture(&tree).unwrap();
        assert_ne!(missing, empty);
        let path = tree.join("db.sqlite");
        fs::write(&path, b"fixture only").unwrap();
        let before = fixture(&tree).unwrap();
        assert_eq!(before, fixture(&tree).unwrap());
        fs::write(&path, b"changed data").unwrap();
        assert_ne!(before, fixture(&tree).unwrap());
        fs::set_permissions(&path, fs::Permissions::from_mode(0o666)).unwrap();
        assert!(fixture(&tree).is_err());
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        let link = tree.join("link");
        symlink("/etc/passwd", &link).unwrap();
        assert!(fixture(&tree).is_err());
        fs::remove_file(&link).unwrap();
        fs::hard_link(&path, &link).unwrap();
        assert!(fixture(&tree).is_err());
        fs::remove_file(&link).unwrap();
        assert!(fixture(&tree).is_ok());
    }
}
