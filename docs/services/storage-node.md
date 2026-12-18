# Storage Node

Each replica keeps local bytes and a SQLite index on its own volume. A write checks SHA-256 before storage. Reads verify the digest. Deletion is idempotent. Chaos rules affect local requests and can be cleared independently of stored objects.

## Request sequence

![Storage Node sequence](storage-node-sequenceDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
sequenceDiagram
    autonumber
    Storage->>Registry: Register stable name and URL
    Storage->>Registry: Heartbeat with used bytes
    Metadata->>Storage: PUT object with digest
    Storage->>Storage: Verify and persist bytes
    Storage->>SQLite: Record object metadata
    Storage-->>Metadata: Size and hash
~~~

</details>

## Data model

![Storage Node data model](storage-node-erDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
erDiagram
    objects {
        integer chunk_id PK
        text path
        integer size
        text hash
    }
    chaos_rules {
        integer id PK
        text type UK
        real value
        integer enabled
    }
~~~

</details>

### Constraints and indexes

The [schema](../../services/storage-node/app/schema.sql) defines these keys and validation rules. Identifiers owned by another service are resolved through HTTP.

~~~sql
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
~~~

## API

| Endpoint | Input | Result |
|---|---|---|
| `PUT /objects/{chunk_id}` | raw bytes, header `X-Chunk-SHA256` | `chunk_id`, `size`, `hash`; 400 `HASH_MISMATCH` |
| `GET /objects/{chunk_id}` | none | raw bytes, header `X-Chunk-SHA256`; 404 `OBJECT_NOT_FOUND`; 500 `CHUNK_CORRUPTED` |
| `DELETE /objects/{chunk_id}` | none | `deleted` (true or false), always 200 |
| `POST /chaos/latency` | `{"ms": 0..60000}` | the active rules |
| `POST /chaos/error-rate` | `{"rate": 0..1}` | the active rules |
| `DELETE /chaos` | none | no active rules |

[Back to the project](../../README.md)
