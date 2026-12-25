//! AGT-01 idle lifecycle and AGT-02 isolated synthetic SQLite state.
//! Explicit opt-in Linux enrollment components and offline status inspection.
//! The default service does not invoke enrollment or activation.
pub mod config;
#[cfg(target_os = "linux")]
pub mod enrollment_execution;
#[cfg(target_os = "linux")]
pub mod enrollment_input;
#[cfg(target_os = "linux")]
pub mod enrollment_linux;
#[cfg(target_os = "linux")]
pub mod enrollment_local_activate;
#[cfg(target_os = "linux")]
pub mod enrollment_local_heartbeat;
#[cfg(target_os = "linux")]
pub mod enrollment_local_pair;
#[cfg(target_os = "linux")]
pub mod enrollment_local_review;
#[cfg(target_os = "linux")]
pub mod enrollment_status;
pub mod first_pin_review;
pub mod heartbeat_credential_pin;
pub mod heartbeat_reconciliation;
pub mod heartbeat_runtime;
pub mod heartbeat_schedule;
pub mod inventory;
pub mod inventory_platform;
pub mod inventory_schedule;
pub mod runtime;
pub mod store;
pub mod transport;

#[cfg(windows)]
pub mod windows_service;
