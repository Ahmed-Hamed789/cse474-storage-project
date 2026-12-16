CREATE TABLE IF NOT EXISTS replication_policies (
    id INTEGER PRIMARY KEY,
    default_factor INTEGER NOT NULL CHECK(default_factor > 0)
);
INSERT INTO replication_policies(id,default_factor) VALUES(1,{factor})
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS replication_tasks (
    id BIGSERIAL PRIMARY KEY,
    chunk_id BIGINT NOT NULL,
    source_node TEXT NOT NULL,
    target_node TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','DONE','FAILED')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tasks_status ON replication_tasks(status);
CREATE UNIQUE INDEX IF NOT EXISTS pending_chunk ON replication_tasks(chunk_id)
WHERE status='PENDING';
