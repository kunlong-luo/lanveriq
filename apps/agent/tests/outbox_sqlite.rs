use lanveriq_agent::store::{OutboxStore, StoreError, SyntheticEvent};
use lanveriq_agent::transport::{EventBatch, Heartbeat};
use serde_json::json;
use std::path::Path;
use uuid::Uuid;

fn fixture(id: Uuid, cursor: u8) -> SyntheticEvent {
    SyntheticEvent {
        event_id: id,
        occurred_at_utc: "2026-10-31T00:00:00Z".to_string(),
        policy_version: 1,
        payload: json!({"synthetic":true,"value":cursor}),
        cursor: vec![cursor],
    }
}

#[tokio::test]
async fn sqlite_wal_full_foreign_keys_and_migration_are_real() {
    let dir = tempfile::tempdir().unwrap();
    let db = dir.path().join("agent.sqlite");
    let store = OutboxStore::open(&db).await.unwrap();
    assert_eq!(store.settings().await.unwrap(), ("wal".to_string(), 2, 1));
    assert!(store.sqlite_version().starts_with("3."));
    assert_eq!(store.next_sequence().await.unwrap(), 1);
    store.close().await;
    assert!(
        OutboxStore::open(Path::new("relative.sqlite"))
            .await
            .is_err()
    );
}

#[tokio::test]
async fn event_cursor_and_sequence_survive_restart_and_ack_is_sparse() {
    let dir = tempfile::tempdir().unwrap();
    let db = dir.path().join("outbox.sqlite");
    let store = OutboxStore::open(&db).await.unwrap();
    let first = Uuid::now_v7();
    let second = Uuid::now_v7();
    assert_eq!(store.append_synthetic(&fixture(first, 1)).await.unwrap(), 1);
    assert_eq!(
        store.append_synthetic(&fixture(second, 2)).await.unwrap(),
        2
    );
    assert_eq!(store.cursor().await.unwrap(), Some((vec![2], 2)));
    assert_eq!(store.next_sequence().await.unwrap(), 3);
    assert!(matches!(
        store.append_synthetic(&fixture(first, 3)).await,
        Err(StoreError::Duplicate)
    ));
    assert_eq!(store.next_sequence().await.unwrap(), 3);
    let batch = store.pending_batch().await.unwrap();
    assert_eq!(batch.len(), 2);
    assert_eq!(batch[0].event_id, first);
    assert_eq!(batch[1].event_id, second);
    assert_eq!(batch[0].sequence, 1);
    assert_eq!(batch[1].sequence, 2);
    assert_eq!(store.acknowledge(&[2]).await.unwrap(), 1);
    assert_eq!(store.pending_batch().await.unwrap()[0].sequence, 1);
    store.close().await;

    // Simulate crash after local commit but before a verified server ACK:
    // the same stable event ID and digest must be replayed.
    let restarted = OutboxStore::open(&db).await.unwrap();
    let pending = restarted.pending_batch().await.unwrap();
    assert_eq!(pending.len(), 1);
    assert_eq!(pending[0].event_id, first);
    assert_eq!(pending[0].content_digest.len(), 64);
    assert_eq!(restarted.next_sequence().await.unwrap(), 3);
    assert_eq!(restarted.acknowledge(&[9999]).await.unwrap(), 0);
    assert_eq!(restarted.pending_batch().await.unwrap().len(), 1);
    assert_eq!(restarted.acknowledge(&[1]).await.unwrap(), 1);
    assert!(restarted.pending_batch().await.unwrap().is_empty());
    assert_eq!(restarted.next_sequence().await.unwrap(), 3);
}

#[tokio::test]
async fn inventory_revision_is_independent_and_old_ack_cannot_drop_newer_state() {
    let dir = tempfile::tempdir().unwrap();
    let db = dir.path().join("inventory.sqlite");
    let store = OutboxStore::open(&db).await.unwrap();
    let old = Uuid::now_v7();
    let new = Uuid::now_v7();
    assert_eq!(
        store
            .stage_synthetic_inventory(old, &json!({"x":1}))
            .await
            .unwrap(),
        1
    );
    assert_eq!(
        store
            .stage_synthetic_inventory(new, &json!({"x":2}))
            .await
            .unwrap(),
        2
    );
    assert!(!store.acknowledge_inventory(1).await.unwrap());
    let pending = store.pending_inventory().await.unwrap().unwrap();
    assert_eq!(pending.revision, 2);
    assert_eq!(pending.snapshot_id, new);
    assert_eq!(store.next_sequence().await.unwrap(), 1);
    store.close().await;
    let reopened = OutboxStore::open(&db).await.unwrap();
    assert_eq!(
        reopened
            .pending_inventory()
            .await
            .unwrap()
            .unwrap()
            .revision,
        2
    );
    assert!(reopened.acknowledge_inventory(2).await.unwrap());
    assert!(reopened.pending_inventory().await.unwrap().is_none());
}

#[tokio::test]
async fn invalid_fixtures_leave_cursor_and_sequence_unchanged() {
    let dir = tempfile::tempdir().unwrap();
    let store = OutboxStore::open(&dir.path().join("invalid.sqlite"))
        .await
        .unwrap();
    let mut sample = fixture(Uuid::now_v7(), 1);
    sample.cursor.clear();
    assert!(matches!(
        store.append_synthetic(&sample).await,
        Err(StoreError::InvalidFixture)
    ));
    sample.cursor.push(1);
    sample.policy_version = 0;
    assert!(matches!(
        store.append_synthetic(&sample).await,
        Err(StoreError::InvalidFixture)
    ));
    assert_eq!(store.next_sequence().await.unwrap(), 1);
    assert!(store.cursor().await.unwrap().is_none());
}

#[tokio::test]
async fn prepared_batch_identity_and_membership_survive_retry_and_restart() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("prepared.sqlite");
    let first = Uuid::now_v7();
    let second = Uuid::now_v7();
    let store = OutboxStore::open(&file).await.unwrap();
    assert!(store.prepare_synthetic_batch().await.unwrap().is_none());
    store.append_synthetic(&fixture(first, 1)).await.unwrap();
    let prepared = store.prepare_synthetic_batch().await.unwrap().unwrap();
    assert_eq!(prepared.events.len(), 1);
    assert_eq!(prepared.events[0].event_id, first);
    let batch_id = prepared.batch_id;
    // An incoming event must NOT expand an outstanding ambiguous-timeout batch.
    store.append_synthetic(&fixture(second, 2)).await.unwrap();
    let retry = store.prepare_synthetic_batch().await.unwrap().unwrap();
    assert_eq!(retry.batch_id, batch_id);
    assert_eq!(retry.events.len(), 1);
    store.close().await;

    let recovered = OutboxStore::open(&file).await.unwrap();
    let retry = recovered.prepare_synthetic_batch().await.unwrap().unwrap();
    assert_eq!(retry.batch_id, batch_id);
    assert_eq!(retry.events[0].event_id, first);
    // Only an externally validated ACK would invoke this low-level method.
    assert_eq!(recovered.acknowledge(&[1]).await.unwrap(), 1);
    let next = recovered.prepare_synthetic_batch().await.unwrap().unwrap();
    assert_ne!(next.batch_id, batch_id);
    assert_eq!(next.events.len(), 1);
    assert_eq!(next.events[0].event_id, second);
    assert_eq!(next.events[0].sequence, 2);
    assert_eq!(recovered.acknowledge(&[2]).await.unwrap(), 1);
    assert!(recovered.prepare_synthetic_batch().await.unwrap().is_none());
}

#[tokio::test]
async fn prepared_selection_leaves_room_for_serialized_event_envelopes() {
    let dir = tempfile::tempdir().unwrap();
    let store = OutboxStore::open(&dir.path().join("wire-cap.sqlite"))
        .await
        .unwrap();
    for i in 0..100 {
        let mut event = fixture(Uuid::now_v7(), i as u8);
        event.payload = serde_json::json!({"synthetic": true, "text": "x".repeat(5100)});
        store.append_synthetic(&event).await.unwrap();
    }
    let planned = store.prepare_synthetic_batch().await.unwrap().unwrap();
    let batch =
        EventBatch::from_pending(Uuid::now_v7(), planned.batch_id, &planned.events).unwrap();
    assert!(planned.events.len() < 100);
    assert!(serde_json::to_vec(&batch).unwrap().len() <= 512 * 1024);
}

#[tokio::test]
async fn unrelated_sparse_ack_preserves_prepared_batch_identity() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("sparse-ack.sqlite");
    let store = OutboxStore::open(&file).await.unwrap();
    let first = Uuid::now_v7();
    store.append_synthetic(&fixture(first, 1)).await.unwrap();
    let prepared = store.prepare_synthetic_batch().await.unwrap().unwrap();
    store
        .append_synthetic(&fixture(Uuid::now_v7(), 2))
        .await
        .unwrap();
    // Low-level sparse ACK API: deleting a later row must not retire the
    // unrelated ambiguous batch. Network ACK validation remains all-or-none.
    assert_eq!(store.acknowledge(&[2]).await.unwrap(), 1);
    store.close().await;

    let reopened = OutboxStore::open(&file).await.unwrap();
    let retry = reopened.prepare_synthetic_batch().await.unwrap().unwrap();
    assert_eq!(retry.batch_id, prepared.batch_id);
    assert_eq!(retry.events, prepared.events);
    assert_eq!(reopened.acknowledge(&[1]).await.unwrap(), 1);
    assert!(reopened.prepare_synthetic_batch().await.unwrap().is_none());
}

#[tokio::test]
async fn byte_backpressure_and_saturated_gap_history_survive_restart() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("quota.sqlite");
    let store = OutboxStore::open(&path).await.unwrap();
    let mut event = fixture(Uuid::now_v7(), 1);
    // Fill by bytes before the 2,048-event limit, without OS disk pressure.
    event.payload = json!({"synthetic":true,"text":"x".repeat(16000)});
    let bytes = serde_json::to_vec(&event.payload).unwrap().len();
    let capacity = (16 * 1024 * 1024) / bytes;
    for _ in 0..capacity {
        event.event_id = Uuid::now_v7();
        store.append_synthetic(&event).await.unwrap();
    }
    let full = store.synthetic_queue_status().await.unwrap();
    assert_eq!(full.event_count, capacity as i64);
    assert_eq!(full.payload_bytes, (capacity * bytes) as i64);
    assert!(!full.can_admit(bytes));
    assert_eq!(full.recorded_quota_rejections, 0);
    assert!(!full.gap_details_saturated);
    assert!(full.oldest_pending_at.is_some());
    event.event_id = Uuid::now_v7();
    event.cursor = vec![2];
    for _ in 0..257 {
        assert!(matches!(
            store.append_synthetic(&event).await,
            Err(StoreError::QueueFull)
        ));
    }
    let before = store.synthetic_queue_status().await.unwrap();
    assert_eq!(before.recorded_quota_rejections, 256);
    assert!(before.gap_details_saturated);
    let mut heartbeat = Heartbeat::synthetic(Uuid::now_v7(), "2026-12-07T00:00:00Z".into());
    before.apply_to_synthetic_heartbeat(&mut heartbeat);
    assert_eq!(heartbeat.queue_count, before.event_count);
    assert_eq!(heartbeat.queue_bytes, before.payload_bytes);
    assert_eq!(heartbeat.oldest_pending_at, before.oldest_pending_at);
    assert!(heartbeat.integrity_degraded);
    assert_eq!(heartbeat.dropped_count, 0);
    assert_eq!(
        heartbeat.collection_errors,
        vec!["queue_full", "gap_details_saturated"]
    );
    assert!(before.first_recorded_gap_at.is_some());
    assert!(before.last_recorded_gap_at.is_some());
    assert_eq!(
        store.cursor().await.unwrap(),
        Some((vec![1], capacity as i64))
    );
    assert_eq!(store.next_sequence().await.unwrap(), capacity as i64 + 1);
    store.close().await;

    let reopened = OutboxStore::open(&path).await.unwrap();
    assert_eq!(reopened.synthetic_queue_status().await.unwrap(), before);
    // An exact explicit ACK frees quota without erasing historical uncertainty.
    assert_eq!(reopened.acknowledge(&[1]).await.unwrap(), 1);
    let available = reopened.synthetic_queue_status().await.unwrap();
    assert!(available.can_admit(bytes));
    assert!(available.gap_details_saturated);
    assert_eq!(available.recorded_quota_rejections, 256);
    assert_eq!(
        reopened.append_synthetic(&event).await.unwrap(),
        capacity as i64 + 1
    );
    assert_eq!(
        reopened.cursor().await.unwrap(),
        Some((vec![2], capacity as i64 + 1))
    );
    assert!(
        reopened
            .synthetic_queue_status()
            .await
            .unwrap()
            .gap_details_saturated
    );
}
