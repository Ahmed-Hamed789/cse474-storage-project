# Node Registry

Registration records a stable name and current URL. Heartbeats refresh last_seen and used_bytes. A sweep marks stale nodes DOWN after the timeout and notifies Replication. A returning node resumes reporting under the same name. The status and timestamp index supports the sweep.

## Request sequence

![Node Registry sequence](node-registry-sequenceDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
sequenceDiagram
    autonumber
    Storage->>Registry: Register and heartbeat
    Registry->>DB: Update last_seen
    Registry->>DB: Find stale UP rows
    Registry->>DB: Mark DOWN
    Registry->>Replication: POST /replication/node-down
    Replication-->>Registry: Tasks created
~~~

</details>

## Data model

![Node Registry data model](node-registry-erDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
erDiagram
    nodes {
        serial id PK
        text name UK
        text base_url
        timestamptz last_seen
        text status
        bigint used_bytes
    }
~~~

</details>

### Constraints and indexes

The [schema](../../services/node-registry/app/schema.sql) defines these keys and validation rules. Identifiers owned by another service are resolved through HTTP.

~~~sql
CREATE TABLE IF NOT EXISTS nodes (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    base_url TEXT NOT NULL,
    last_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL DEFAULT 'UP' CHECK (status IN ('UP', 'DOWN')),
    used_bytes BIGINT NOT NULL DEFAULT 0 CHECK (used_bytes >= 0)
);

CREATE INDEX IF NOT EXISTS nodes_status_last_seen ON nodes(status, last_seen);
~~~

## API

| Endpoint | Input | `data` |
|---|---|---|
| `POST /nodes/register` | `name`, `base_url` | `id`, `name`, `status` |
| `POST /nodes/{id}/heartbeat` | `used_bytes` | `id`, `status`; 404 `NODE_NOT_FOUND` |
| `GET /nodes?status=UP` | optional status | `nodes`: list of `id, name, base_url, last_seen, status, used_bytes`, sorted by name |

[Back to the project](../../README.md)
