# Replication

The policy row defines the desired copy count. A node-down notification schedules work for affected chunks. Only one pending task per chunk is allowed. Workers copy a verified surviving replica, update Metadata and finish the task. Failed attempts increment the retry count. Task history remains available for diagnosis.

## Request sequence

![Replication sequence](replication-sequenceDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
sequenceDiagram
    autonumber
    Registry->>Replication: Report node down
    Replication->>Metadata: Locate affected chunks
    Replication->>DB: Queue missing copies
    Replication->>Registry: List healthy nodes
    Replication->>Source: GET surviving object
    Replication->>Target: PUT verified bytes
    Replication->>Metadata: Replace locations
    Replication->>DB: Mark complete
~~~

</details>

## Data model

![Replication data model](replication-erDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
erDiagram
    replication_policies {
        integer id PK
        integer default_factor
    }
    replication_tasks {
        bigserial id PK
        bigint chunk_id
        text source_node
        text target_node
        text status
        integer attempts
        timestamptz created_at
    }
~~~

</details>

### Constraints and indexes

The [schema](../../services/replication/app/schema.sql) defines these keys and validation rules. Identifiers owned by another service are resolved through HTTP.

~~~sql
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
~~~

## API

| Endpoint | `data` |
|---|---|
| `POST /replication/node-down` `{"node"}` | `node`, `tasks_created` |
| `GET /replication/tasks?status=` | `tasks`: list of all table columns, newest first, at most 500 |
| `POST /integrity/check` | `chunks_checked`, `under_replicated`, `corrupted`, `tasks_created` |

Internal placement uses POST /replication/plan with chunk_id and size. It returns target_nodes or HTTP 503 if no healthy node is available.

[Back to the project](../../README.md)
