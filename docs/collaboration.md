# Uploading a file with two replicas

![Collaboration sequence](collaboration-sequenceDiagram.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
sequenceDiagram
    autonumber
    Client->>Auth: Log in
    Auth-->>Client: Bearer token
    Client->>Metadata: POST /files with multipart file
    Metadata->>Auth: Verify caller
    Metadata->>Catalog: Create UPLOADING row
    loop Each chunk in order
        Metadata->>Catalog: Assign ID and save digest
        Metadata->>Replication: POST /replication/plan
        Replication->>Registry: GET healthy nodes
        Replication-->>Metadata: Two distinct targets
        Metadata->>StorageA: PUT bytes and SHA-256
        StorageA-->>Metadata: Confirm stored object
        Metadata->>StorageB: PUT same bytes and SHA-256
        StorageB-->>Metadata: Confirm stored object
        Metadata->>Catalog: Save both replica locations
    end
    Metadata->>Catalog: Mark AVAILABLE
    Metadata-->>Client: 201 and file ID
~~~

</details>

Catalog is Metadata’s PostgreSQL database. The two storage participants represent a placement decision for one chunk. The next chunk can land on a different pair. The download path uses chunk order and can retry a second replica when the first fails.
