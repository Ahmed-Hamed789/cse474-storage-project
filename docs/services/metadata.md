# Metadata

A file starts UPLOADING. Each ordered chunk has a digest and one location per distinct replica. A complete write makes the file AVAILABLE. Failures leave a FAILED state. Deleting a file removes its dependent rows by cascade. The owner index supports file listing.

## Request sequence

![Metadata sequence](metadata-sequenceDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
sequenceDiagram
    autonumber
    Client->>Metadata: POST /files
    Metadata->>Auth: Verify bearer
    Metadata->>DB: Create upload
    loop Each chunk
    Metadata->>Replication: Request targets
    Metadata->>Storage: PUT bytes and digest on each target
    Metadata->>DB: Record locations
    end
    Metadata-->>Client: 201 with file ID
~~~

</details>

## Data model

![Metadata data model](metadata-erDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
erDiagram
    files {
        bigserial id PK
        bigint owner_id
        text filename
        bigint size
        text status
        timestamptz created_at
    }
    chunks {
        bigserial id PK
        bigint file_id FK
        integer chunk_no
        text hash
        integer size
    }
    chunk_locations {
        bigserial id PK
        bigint chunk_id FK
        text node_id
    }
    files ||--o{ chunks : contains
    chunks ||--o{ chunk_locations : maps
~~~

</details>

### Constraints and indexes

The [schema](../../services/metadata/app/schema.sql) defines these keys and validation rules. Identifiers owned by another service are resolved through HTTP.

~~~sql
CREATE TABLE IF NOT EXISTS files (
 id BIGSERIAL PRIMARY KEY,
 owner_id BIGINT NOT NULL,
 filename TEXT NOT NULL,
 size BIGINT NOT NULL DEFAULT 0 CHECK(size >= 0),
 status TEXT NOT NULL DEFAULT 'UPLOADING' CHECK(status IN ('UPLOADING','AVAILABLE','FAILED')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS files_owner ON files(owner_id);
CREATE TABLE IF NOT EXISTS chunks (
 id BIGSERIAL PRIMARY KEY,
 file_id BIGINT NOT NULL REFERENCES files ON DELETE CASCADE,
 chunk_no INTEGER NOT NULL,
 hash TEXT NOT NULL,
 size INTEGER NOT NULL CHECK(size>0),
 UNIQUE(file_id,chunk_no)
);
CREATE TABLE IF NOT EXISTS chunk_locations (
 id BIGSERIAL PRIMARY KEY,
 chunk_id BIGINT NOT NULL REFERENCES chunks ON DELETE CASCADE,
 node_id TEXT NOT NULL,
 UNIQUE(chunk_id,node_id)
);
~~~

## API

| Endpoint | Who | `data` |
|---|---|---|
| `POST /files` (multipart field `file`) | user | `file_id`, `chunks`, `replication_factor`, `status` (201) |
| `GET /files` | user; admin sees all | `files`: list of `file_id, filename, size, status, created_at` |
| `GET /files/{id}` | owner, admin | the same fields plus `chunks`: list of `chunk_id, chunk_no, hash, size, replicas` (node names) |
| `GET /files/{id}/download` | owner, admin | raw bytes |
| `DELETE /files/{id}` | owner, admin | `file_id`, `deleted` |
| `GET /chunks/{id}/replicas` | owner, admin | `chunk_id`, `hash`, `size`, `nodes` (names) |
| `PUT /chunks/{id}/replicas` | admin only | the same; input `{"nodes": [...]}`, at least one |

[Back to the project](../../README.md)
