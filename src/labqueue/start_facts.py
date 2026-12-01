"""Read matching durable simulated start evidence independently of claim retention."""

import sqlite3
from typing import Literal

StartFact = Literal["started", "not_started", "unknown"]
HEARTBEAT_TIMEOUT = 10
LEASE_TIMEOUT = 20


def initialize_start_facts(db: sqlite3.Connection) -> None:
    legacy = not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND "
                            "name='simulated_claim_observations'").fetchone()
    db.execute("""
        CREATE TABLE IF NOT EXISTS simulated_claim_observations (
            claim_id TEXT PRIMARY KEY REFERENCES gpu_leases(claim_id),
            acquired_at INTEGER NOT NULL,
            evidence_visible INTEGER NOT NULL DEFAULT 1 CHECK (evidence_visible IN (0, 1)),
            last_heartbeat_at INTEGER
        )
    """)
    if legacy:
        db.execute("""
            INSERT INTO simulated_claim_observations (claim_id, acquired_at)
            SELECT claim_id, 0 FROM gpu_leases
        """)
        if db.execute("SELECT 1 FROM gpu_leases LEFT JOIN simulated_claim_observations "
                      "USING (claim_id) WHERE acquired_at IS NULL LIMIT 1").fetchone():
            raise sqlite3.IntegrityError("旧领取观测迁移不完整")
    elif "last_heartbeat_at" not in {
        row[1] for row in db.execute("PRAGMA table_info(simulated_claim_observations)")
    }:
        db.execute("ALTER TABLE simulated_claim_observations ADD COLUMN last_heartbeat_at INTEGER")
    db.execute("CREATE INDEX IF NOT EXISTS simulated_starts_by_claim "
               "ON simulated_start_events(claim_id)")
    db.execute("DROP VIEW IF EXISTS lease_start_facts")
    db.execute("""
        CREATE VIEW lease_start_facts AS
        SELECT l.claim_id, l.task_id, l.reconciliation_pending, l.released_version,
            CASE
            WHEN coalesce(o.evidence_visible, 0) = 0 THEN 'unknown'
            WHEN t.status IN ('running','completed','failed') AND l.start_confirmed=1
              AND (t.status<>'running' OR l.released_version IS NULL)
              AND l.execution_evidence != 'not_started' AND e.claim_id=l.claim_id
              AND e.gpu_uuid=l.gpu_uuid AND e.execution_owner_id=t.owner_id
              AND NOT EXISTS (SELECT 1 FROM simulated_start_events other WHERE
                  other.claim_id=l.claim_id AND other.task_id<>l.task_id) THEN 'started'
            WHEN t.status='admitted' AND l.released_version IS NULL AND l.start_confirmed=0
              AND l.execution_evidence='not_started' AND e.task_id IS NULL
              AND NOT EXISTS (SELECT 1 FROM simulated_start_events other
                              WHERE other.claim_id=l.claim_id) THEN 'not_started'
            ELSE 'unknown' END AS start_fact
        FROM gpu_leases l JOIN tasks t USING (task_id)
        LEFT JOIN simulated_start_events e ON e.task_id=l.task_id
        LEFT JOIN simulated_claim_observations o ON o.claim_id=l.claim_id
    """)


def start_fact(db: sqlite3.Connection, claim_id: str) -> StartFact:
    try:
        row = db.execute("SELECT start_fact FROM lease_start_facts WHERE claim_id=?",
                         (claim_id,)).fetchone()
    except sqlite3.Error:
        # The claim identity was read separately. A failed evidence read cannot authorize it.
        return "unknown"
    return row[0] if row else "unknown"
