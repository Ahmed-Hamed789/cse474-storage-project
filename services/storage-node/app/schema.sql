CREATE TABLE IF NOT EXISTS objects (
    chunk_id INTEGER PRIMARY KEY,
    path TEXT NOT NULL,
    size INTEGER NOT NULL CHECK(size >= 0),
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chaos_rules (
    id INTEGER PRIMARY KEY,
    type TEXT UNIQUE NOT NULL CHECK(type IN ('latency','error-rate')),
    value REAL NOT NULL,
    enabled INTEGER NOT NULL CHECK(enabled IN (0,1))
);
