//! Pure native APT operation planning shared by the product candidate and
//! the isolated preview test. No process launch, source selection, paths,
//! authority grant or production entry point. A simulation is advisory only.
use super::{Action, Installed, Plan, Unverified};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PackageIdentity {
    ProductCandidate,
    IsolatedPreview,
}

impl PackageIdentity {
    pub const fn name(self) -> &'static str {
        match self {
            Self::ProductCandidate => "lanveriq-agent",
            Self::IsolatedPreview => "lanveriq-agent-offline-preview",
        }
    }
}

fn version_valid(version: &str) -> bool {
    !version.is_empty()
        && version.len() <= 180
        && version.as_bytes()[0].is_ascii_digit()
        && version
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b".+:~-".contains(&b))
}

#[derive(Debug)]
pub struct AptPlan {
    identity: PackageIdentity,
    action: Action,
    version: String,
    prior: Option<String>,
}

impl AptPlan {
    pub fn from_plan(identity: PackageIdentity, plan: &Plan) -> Result<Self, Unverified> {
        Self::review(
            identity,
            plan.action(),
            &plan.before().installed,
            &plan.before().release.version,
        )
    }

    fn review(
        identity: PackageIdentity,
        action: Action,
        installed: &Installed,
        target: &str,
    ) -> Result<Self, Unverified> {
        if !version_valid(target) {
            return Err(Unverified);
        }
        // Older is an observed native Debian comparison, never a lexical
        // comparison here. Removing an older package binds its installed version.
        let (version, prior) = match (action, installed) {
            (Action::Install, Installed::Absent) => (target, None),
            (Action::Upgrade, Installed::Older { version, .. })
                if version != target && version_valid(version) =>
            {
                (target, Some(version.clone()))
            }
            (Action::Remove, Installed::Older { version, .. })
                if version != target && version_valid(version) =>
            {
                (version.as_str(), None)
            }
            (Action::Remove, Installed::Current { version, .. }) if version == target => {
                (target, None)
            }
            _ => return Err(Unverified),
        };
        Ok(Self {
            identity,
            action,
            version: version.into(),
            prior,
        })
    }

    /// Fixed package selection only. No executable or repository authority.
    pub fn arguments(&self) -> Vec<String> {
        let mut args = Vec::new();
        if self.action == Action::Upgrade {
            args.push("--only-upgrade".into());
        }
        if self.action == Action::Remove {
            args.extend(["-y".into(), "remove".into(), self.identity.name().into()]);
        } else {
            args.extend([
                "--no-install-recommends".into(),
                "--no-remove".into(),
                "-y".into(),
                "install".into(),
                format!("{}={}", self.identity.name(), self.version),
            ]);
        }
        args
    }

    /// Exact observed APT simulation grammar for this amd64 candidate.
    /// Unknown package/version/architecture or out-of-order operation fails.
    /// The actual executor must still own the native lock and verify post-state.
    pub fn matches_simulation(&self, output: &str) -> bool {
        let mut stage = 0;
        for line in output.lines() {
            let fields: Vec<_> = line.split_ascii_whitespace().collect();
            match fields.first().copied() {
                Some("Inst" | "Conf") => {
                    if self.action == Action::Remove
                        || fields.get(1) != Some(&self.identity.name())
                        || fields.last() != Some(&"[amd64])")
                    {
                        return false;
                    }
                    let position = match (fields[0], stage) {
                        ("Inst", 0) => {
                            if let Some(prior) = &self.prior {
                                if fields
                                    .get(2)
                                    .and_then(|v| v.strip_prefix('['))
                                    .and_then(|v| v.strip_suffix(']'))
                                    != Some(prior.as_str())
                                {
                                    return false;
                                }
                                3
                            } else {
                                2
                            }
                        }
                        ("Conf", 1) => 2,
                        _ => return false,
                    };
                    if fields.get(position).and_then(|v| v.strip_prefix('('))
                        != Some(self.version.as_str())
                    {
                        return false;
                    }
                    stage += 1;
                }
                Some("Remv") => {
                    if self.action != Action::Remove
                        || stage != 0
                        || fields.get(1) != Some(&self.identity.name())
                        || fields
                            .get(2)
                            .and_then(|v| v.strip_prefix('['))
                            .and_then(|v| v.strip_suffix(']'))
                            != Some(self.version.as_str())
                        || fields.len() != 3
                    {
                        return false;
                    }
                    stage = 1;
                }
                Some("Purg") => return false,
                _ => {}
            }
        }
        stage == if self.action == Action::Remove { 1 } else { 2 }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fixed_identity_arguments_and_native_simulation_fail_closed() {
        for identity in [
            PackageIdentity::ProductCandidate,
            PackageIdentity::IsolatedPreview,
        ] {
            let name = identity.name();
            let install =
                AptPlan::review(identity, Action::Install, &Installed::Absent, "2").unwrap();
            assert_eq!(
                install.arguments(),
                [
                    "--no-install-recommends",
                    "--no-remove",
                    "-y",
                    "install",
                    &format!("{name}=2")
                ]
            );
            let good = format!("Inst {name} (2 lab [amd64])\nConf {name} (2 lab [amd64])\n");
            assert!(install.matches_simulation(&good));
            for bad in [
                good.replace("(2 ", "(3 "),
                good.replace("amd64", "arm64"),
                good.replace(name, "other"),
                format!("{good}Inst other (1 lab [amd64])\n"),
                format!("{good}Purg other [1]\n"),
                format!("{good}{good}"),
                format!("Conf {name} (2 lab [amd64])\nInst {name} (2 lab [amd64])\n"),
            ] {
                assert!(!install.matches_simulation(&bad));
            }
            let older = Installed::Older {
                version: "1".into(),
                payload: [1; 32],
            };
            let upgrade = AptPlan::review(identity, Action::Upgrade, &older, "2").unwrap();
            assert!(upgrade.matches_simulation(&format!(
                "Inst {name} [1] (2 lab [amd64])\nConf {name} (2 lab [amd64])\n"
            )));
            assert!(!upgrade.matches_simulation(&good));
            let remove = AptPlan::review(identity, Action::Remove, &older, "2").unwrap();
            assert!(remove.matches_simulation(&format!("Remv {name} [1]\n")));
            assert!(!remove.matches_simulation(&format!("Remv {name} [2]\n")));
            assert_eq!(remove.arguments(), ["-y", "remove", name]);
            for bad in ["", "--allow-unauthenticated", "2/other", "2\n"] {
                assert!(
                    AptPlan::review(identity, Action::Install, &Installed::Absent, bad).is_err()
                );
            }
            assert!(AptPlan::review(identity, Action::Upgrade, &Installed::Absent, "2").is_err());
            assert!(AptPlan::review(identity, Action::Install, &older, "2").is_err());
        }
    }
}
