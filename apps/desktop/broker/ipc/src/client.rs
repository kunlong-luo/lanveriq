//! Reuse the same read-only client implementation as the desktop.
#[path = "../../../src/broker_client.rs"]
mod shared;
pub use shared::{CapabilityStatus, ReviewAction, ReviewStatus, inspect_bounded, review_bounded};
#[cfg(test)]
mod tests {
    use super::*;
    use shared::{classify, read};
    use zbus::blocking::{Connection, connection::Builder};
    #[test]
    fn private_transport_and_all_capability_combinations_remain_denied() {
        let name = "org.lanveriq.Agent.Package1.ClientTest";
        let server = Builder::session().unwrap().name(name).unwrap()
            .serve_at(crate::OBJECT_PATH, crate::PackageApi::default()).unwrap().build().unwrap();
        let connection = Connection::session().unwrap();
        let owner = server.unique_name().unwrap();
        assert_eq!(read(&connection, owner.as_str()).unwrap(), CapabilityStatus::ReleaseNotApproved);
        for action in [ReviewAction::Install, ReviewAction::Upgrade, ReviewAction::Remove] {
            assert_eq!(shared::review_on(&connection, owner.as_str(), action), ReviewStatus::Denied);
        }
        for mask in 0..8 {
            for version in [0, 1, 2] {
                let expected = if version == 1 && mask == 0 {
                    CapabilityStatus::ReleaseNotApproved
                } else {
                    CapabilityStatus::Incompatible
                };
                assert_eq!(classify((version, mask & 1 != 0, mask & 2 != 0,
                    mask & 4 != 0, "RELEASE_NOT_APPROVED".into())), expected);
            }
        }
        assert_eq!(classify((1, false, false, false, "other".into())), CapabilityStatus::Incompatible);
    }
}
