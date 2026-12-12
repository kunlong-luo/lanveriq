-- PF-08: latest-only operational host summary, separate from inventory and
-- heartbeat frequency. No backfill, seeded sample, host identifier or history.
CREATE TABLE device_host_metrics_latest (
    device_id UUID PRIMARY KEY REFERENCES devices(id),
    sampled_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cpu_usage_percent SMALLINT CHECK (cpu_usage_percent BETWEEN 0 AND 100),
    memory_used_bytes BIGINT CHECK (memory_used_bytes >= 0),
    uptime_seconds BIGINT CHECK (uptime_seconds >= 0),
    system_volume_free_bytes BIGINT CHECK (system_volume_free_bytes >= 0),
    CHECK (num_nonnulls(cpu_usage_percent, memory_used_bytes,
        uptime_seconds, system_volume_free_bytes) > 0)
);
