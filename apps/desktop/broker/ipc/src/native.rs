//! Same-connection native D-Bus identity and typed logind observation.
//! Session/private bus credentials are not system session authorization.
//! Only the fixed system-socket binding can request a logind observation.
use crate::transaction::{Peer, Unverified, os_peer::verify_kernel};
use zbus::{Connection, Proxy, zvariant::OwnedObjectPath};

const DBUS: &str = "org.freedesktop.DBus";
const DBUS_PATH: &str = "/org/freedesktop/DBus";
const LOGIN: &str = "org.freedesktop.login1";
const LOGIN_PATH: &str = "/org/freedesktop/login1";
const MANAGER: &str = "org.freedesktop.login1.Manager";
const SESSION: &str = "org.freedesktop.login1.Session";

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct TransportPeer {
    pub uid: u32,
    pub pid: u32,
    pub start: u64,
}

pub(crate) async fn transport(
    connection: &Connection,
    sender: &str,
) -> Result<TransportPeer, Unverified> {
    // Query the daemon on the SAME connection that received the header.
    // No user-provided bus address, no system lookup of a session-bus name.
    let bus = Proxy::new(connection, DBUS, DBUS_PATH, DBUS)
        .await
        .map_err(|_| Unverified)?;
    let uid: u32 = bus
        .call("GetConnectionUnixUser", &(sender,))
        .await
        .map_err(|_| Unverified)?;
    let pid: u32 = bus
        .call("GetConnectionUnixProcessID", &(sender,))
        .await
        .map_err(|_| Unverified)?;
    let start = verify_kernel(pid, uid)?;
    let uid_again: u32 = bus
        .call("GetConnectionUnixUser", &(sender,))
        .await
        .map_err(|_| Unverified)?;
    let pid_again: u32 = bus
        .call("GetConnectionUnixProcessID", &(sender,))
        .await
        .map_err(|_| Unverified)?;
    if uid_again != uid || pid_again != pid || verify_kernel(pid, uid)? != start {
        return Err(Unverified);
    }
    Ok(TransportPeer { uid, pid, start })
}

async fn active_session(
    connection: &Connection,
    peer: &TransportPeer,
) -> Result<String, Unverified> {
    let manager = Proxy::new(connection, LOGIN, LOGIN_PATH, MANAGER)
        .await
        .map_err(|_| Unverified)?;
    let path: OwnedObjectPath = manager
        .call("GetSessionByPID", &(peer.pid,))
        .await
        .map_err(|_| Unverified)?;
    if path.as_str().len() > 255 || !path.as_str().strip_prefix("/org/freedesktop/login1/session/")
        .is_some_and(|id| !id.is_empty() && id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')) {
        return Err(Unverified);
    }
    // No property cache: subsequent reads must be fresh.
    let session = zbus::proxy::Builder::<Proxy<'_>>::new(connection)
        .destination(LOGIN)
        .map_err(|_| Unverified)?
        .path(path.as_str())
        .map_err(|_| Unverified)?
        .interface(SESSION)
        .map_err(|_| Unverified)?
        .cache_properties(zbus::proxy::CacheProperties::No)
        .build()
        .await
        .map_err(|_| Unverified)?;
    let active: bool = session.get_property("Active").await.map_err(|_| Unverified)?;
    let remote: bool = session.get_property("Remote").await.map_err(|_| Unverified)?;
    let state: String = session.get_property("State").await.map_err(|_| Unverified)?;
    let class: String = session.get_property("Class").await.map_err(|_| Unverified)?;
    let kind: String = session.get_property("Type").await.map_err(|_| Unverified)?;
    let (uid, user): (u32, OwnedObjectPath) =
        session.get_property("User").await.map_err(|_| Unverified)?;
    let id: String = session.get_property("Id").await.map_err(|_| Unverified)?;
    if !active
        || remote
        || state != "active"
        || class != "user"
        || !matches!(kind.as_str(), "x11" | "wayland")
        || uid != peer.uid
        || user.as_str() != format!("/org/freedesktop/login1/user/_{uid}")
        || id.is_empty()
        || id.len() > 128
        || !id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
    {
        return Err(Unverified);
    }
    Ok(id)
}

// Only called by the fixed system-socket review registration. Never trust
// a fake logind service on a private bus as production session authority.
pub(crate) async fn system_peer(
    connection: &Connection,
    sender: &str,
) -> Result<Peer, Unverified> {
    let peer = transport(connection, sender).await?;
    let session = active_session(connection, &peer).await?;
    if transport(connection, sender).await? != peer
        || active_session(connection, &peer).await? != session
        || transport(connection, sender).await? != peer
    {
        return Err(Unverified);
    }
    Ok(Peer {
        unique_bus_name: sender.into(),
        uid: peer.uid,
        pid: peer.pid,
        start_ticks: peer.start,
        active_local_session: session,
    })
}
