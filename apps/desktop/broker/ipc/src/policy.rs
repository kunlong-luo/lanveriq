//! Native Polkit protocol on the receiving system-bus connection.
//! An OS result is not a release grant. No package operation or policy
//! installation exists in this module. Interactive review is only reached
//! after a fresh, owned prepared plan from the system-review backend.
use crate::{native, transaction::{Action, Plan, Unverified}};
use std::collections::HashMap;
use zbus::{Connection, Proxy, zvariant::Value};

const AUTHORITY: &str = "org.freedesktop.PolicyKit1";
const AUTHORITY_PATH: &str = "/org/freedesktop/PolicyKit1/Authority";
const AUTHORITY_INTERFACE: &str = "org.freedesktop.PolicyKit1.Authority";

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Observation {
    Denied,
    Challenge,
    Dismissed,
    OsYesNotApproved,
}

fn action_id(action: Action) -> &'static str {
    match action {
        Action::Install => "org.lanveriq.agent.package.install",
        Action::Upgrade => "org.lanveriq.agent.package.upgrade",
        Action::Remove => "org.lanveriq.agent.package.remove",
    }
}

fn interpret(
    authorized: bool,
    challenge: bool,
    details: &HashMap<String, String>,
) -> Result<Observation, Unverified> {
    // Cached or retained authorizations cannot prove consent for this plan.
    if details.contains_key("polkit.temporary_authorization_id")
        || details.contains_key("polkit.retains_authorization")
        || (authorized && challenge)
    {
        return Err(Unverified);
    }
    if details.get("polkit.dismissed").is_some_and(|v| v == "true") {
        return if authorized || challenge {
            Err(Unverified)
        } else {
            Ok(Observation::Dismissed)
        };
    }
    Ok(if authorized {
        Observation::OsYesNotApproved
    } else if challenge {
        Observation::Challenge
    } else {
        Observation::Denied
    })
}

async fn check(
    connection: &Connection,
    sender: &str,
    action: Action,
    allow_interaction: bool,
    cancellation_id: &str,
) -> Result<Observation, Unverified> {
    let before = native::transport(connection, sender).await?;
    let authority = Proxy::new(connection, AUTHORITY, AUTHORITY_PATH, AUTHORITY_INTERFACE)
        .await
        .map_err(|_| Unverified)?;
    let mut subject = HashMap::new();
    subject.insert("name", Value::from(sender));
    let details: HashMap<&str, &str> = HashMap::new();
    // CheckAuthorization signature: (sa{sv})sa{ss}us -> (bba{ss}).
    // The flags and fixed action originate here, not from GUI arguments.
    let flags = u32::from(allow_interaction);
    let result: Result<(bool, bool, HashMap<String, String>), zbus::Error> = authority
        .call(
            "CheckAuthorization",
            &(("system-bus-name", subject), action_id(action), details, flags, cancellation_id),
        )
        .await;
    let result = match result {
        Ok(value) => value,
        Err(_) => {
            // A timed out/failed call is not proof the prompt is gone.
            // Attempt native cancellation using only the server-generated
            // ID on the same connection. Never interpret this as approval;
            // the caller must keep its review slot unresolved.
            if allow_interaction && !cancellation_id.is_empty() {
                let _: Result<(), _> = authority
                    .call("CancelCheckAuthorization", &(cancellation_id,))
                    .await;
            }
            return Err(Unverified);
        }
    };
    if native::transport(connection, sender).await? != before {
        return Err(Unverified);
    }
    interpret(result.0, result.1, &result.2)
}

pub(crate) async fn review_plan(
    connection: &Connection,
    plan: &Plan,
    cancellation_id: &str,
) -> Result<Observation, Unverified> {
    let peer = &plan.before().peer;
    if native::system_peer(connection, &peer.unique_bus_name).await? != *peer {
        return Err(Unverified);
    }
    let result = check(connection, &peer.unique_bus_name, plan.action(), true, cancellation_id).await?;
    if native::system_peer(connection, &peer.unique_bus_name).await? != *peer {
        return Err(Unverified);
    }
    Ok(result)
}

#[cfg(test)]
pub(crate) async fn test_native_denial(
    connection: &Connection,
    sender: &str,
) -> Result<Observation, Unverified> {
    // Only the disposable OCI test calls this without a graphical session.
    // The installed inert policy must produce a native explicit denial.
    check(connection, sender, Action::Install, false, "").await
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn os_yes_is_not_a_grant_and_cached_or_conflicting_results_are_rejected() {
        let mut details = HashMap::new();
        assert_eq!(interpret(false, false, &details), Ok(Observation::Denied));
        assert_eq!(interpret(false, true, &details), Ok(Observation::Challenge));
        assert_eq!(interpret(true, false, &details), Ok(Observation::OsYesNotApproved));
        assert!(interpret(true, true, &details).is_err());
        details.insert("polkit.temporary_authorization_id".into(), "id".into());
        assert!(interpret(true, false, &details).is_err());
        details.clear();
        details.insert("polkit.retains_authorization".into(), "true".into());
        assert!(interpret(true, false, &details).is_err());
        details.clear();
        details.insert("polkit.dismissed".into(), "true".into());
        assert_eq!(interpret(false, false, &details), Ok(Observation::Dismissed));
        assert!(interpret(true, false, &details).is_err());
    }
}
