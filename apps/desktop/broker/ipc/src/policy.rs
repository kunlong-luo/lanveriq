//! Native Polkit protocol on the receiving system-bus connection.
//! An OS result is not a release grant. No package operation or policy
//! installation exists in this module. Interactive review is only reached
//! after a fresh, owned prepared plan from the system-review backend.
use crate::{native, transaction::{Action, Authorization, Plan, Unverified}};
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

// No product or VM execution authority is available in this build.
// OS YES is deliberately non-authoritative; an unresolved challenge
// must not be interpreted as an explicit denial.
pub(crate) fn coordinator_result(observation: Observation) -> Result<Authorization, Unverified> {
    match observation {
        Observation::Denied | Observation::OsYesNotApproved => Ok(Authorization::Denied),
        Observation::Dismissed => Ok(Authorization::Cancelled),
        Observation::Challenge => Err(Unverified),
    }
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

// Pin both queries and cancellation to the same PolicyKit bus owner.
// A restart or name takeover is an uncertain observation, never consent.
async fn authority_owner(connection: &Connection) -> Result<String, Unverified> {
    let bus = Proxy::new(
        connection,
        "org.freedesktop.DBus",
        "/org/freedesktop/DBus",
        "org.freedesktop.DBus",
    )
    .await
    .map_err(|_| Unverified)?;
    let owner: String = bus
        .call("GetNameOwner", &(AUTHORITY,))
        .await
        .map_err(|_| Unverified)?;
    if !owner.starts_with(':') || owner.len() > 255 {
        return Err(Unverified);
    }
    Ok(owner)
}

// An already-authorized subject has not demonstrated fresh interaction.
// A challenge is the only observation that permits asking for a prompt.
fn requires_prompt(observation: &Observation) -> Result<bool, Unverified> {
    match observation {
        Observation::Challenge => Ok(true),
        Observation::Denied => Ok(false),
        _ => Err(Unverified),
    }
}

async fn check(
    connection: &Connection,
    owner: &str,
    sender: &str,
    action: Action,
    allow_interaction: bool,
    cancellation_id: &str,
) -> Result<Observation, Unverified> {
    if authority_owner(connection).await? != owner {
        return Err(Unverified);
    }
    let before = native::transport(connection, sender).await?;
    let authority = Proxy::new(connection, owner, AUTHORITY_PATH, AUTHORITY_INTERFACE)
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
    if native::transport(connection, sender).await? != before
        || authority_owner(connection).await? != owner
    {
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
    let owner = authority_owner(connection).await?;
    let preliminary = check(
        connection, &owner, &peer.unique_bus_name, plan.action(), false, "",
    ).await?;
    if native::system_peer(connection, &peer.unique_bus_name).await? != *peer {
        return Err(Unverified);
    }
    if !requires_prompt(&preliminary)? {
        return Ok(Observation::Denied);
    }
    let result = check(
        connection, &owner, &peer.unique_bus_name, plan.action(), true, cancellation_id,
    ).await?;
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
    let owner = authority_owner(connection).await?;
    check(connection, &owner, sender, Action::Install, false, "").await
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn native_review_cannot_grant_coordinator_execution() {
        assert_eq!(coordinator_result(Observation::Denied), Ok(Authorization::Denied));
        assert_eq!(coordinator_result(Observation::OsYesNotApproved), Ok(Authorization::Denied));
        assert_eq!(coordinator_result(Observation::Dismissed), Ok(Authorization::Cancelled));
        assert_eq!(coordinator_result(Observation::Challenge), Err(Unverified));
    }

    #[test]
    fn only_a_fresh_challenge_can_request_interaction() {
        assert_eq!(requires_prompt(&Observation::Challenge), Ok(true));
        assert_eq!(requires_prompt(&Observation::Denied), Ok(false));
        assert_eq!(requires_prompt(&Observation::OsYesNotApproved), Err(Unverified));
        assert_eq!(requires_prompt(&Observation::Dismissed), Err(Unverified));
    }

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
