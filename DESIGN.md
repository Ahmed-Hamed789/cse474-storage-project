# CSE474 Distributed File Storage: Design

**Goal:** a small version of Amazon S3. Files are cut into 1 MB chunks, every chunk is kept on 2 of 3 storage nodes, and when a node dies the system restores the lost copies by itself.

**Scope rule:** build what the specification asks for and nothing else. No frontend, no extra services, no extra endpoints and no extra database columns.

**Done means:** all 8 items of the final demonstration (section 9 of the spec) work live, and every row of the checklist at the end of this document is ticked.

## 1. How it fits together

```
                 +---------+
                 |  Auth   |
                 +----^----+
                      | verify token
 client ---------> +--+-------+   where do chunks go?   +-------------+
 upload/download   | Metadata | ----------------------> | Replication |
                   +--+----+--+ <---------------------- +--+---^---+--+
                      |    |      update chunk locations   |   |   |
         chunk bytes  |    | node addresses                |   |   | who is UP?
                      |    +--------------+     copy lost  |   |   |
                      v                   v     chunks     |   |   |
      +-----------+-----------+-----------+  <-------------+   |   |
      | storage-0 | storage-1 | storage-2 |                    |   |
      +-----+-----------+-----------+-----+      node is DOWN  |   |
            |  register + heartbeat (5 s) |                    |   v
            +-----------------------------+------------> +-----+----------+
                                                         | Node Registry  |
                                                         +----------------+
```

| Service | Copies | Database |
|---|---|---|
| Auth | 2 | its own PostgreSQL |
| Metadata | 2 | its own PostgreSQL |
| Node Registry | 2 | its own PostgreSQL |
| Replication | 2 | its own PostgreSQL |
| Storage Node | 3 (StatefulSet) | SQLite file on each node's own volume |

With Prometheus and Grafana this is 17 pods. The four main services use PostgreSQL because two copies of a service must see the same data, which a SQLite file inside each pod cannot give.

**Technology:** Python 3.11, FastAPI (it generates the API documentation at `/docs`), PostgreSQL, SQLite, Docker, Minikube, GitHub Actions. Everything runs in GitHub Codespaces, so no local Docker is needed.

## 2. Approaches considered

| Option | For | Against |
|---|---|---|
| **Python + FastAPI (chosen)** | Fastest to write, easiest to explain, automatic API docs | Slower than Go, which does not matter at this scale |
| Go | Small and fast | More code, slower to build |
| Java Spring | Very complete | Too much memory for about 11 service pods on a small machine |

## 3. Rules shared by every service

- **Endpoints:** `GET /health` (the process is alive), `GET /ready` (its own database answers), `GET /metrics`.
- **`/ready` checks only the service's own database.** If it checked other services, one failure would take everything offline.
- **Responses** use the spec's success and error JSON formats. Three kinds of response are not JSON: file downloads, chunk downloads and `/metrics`. Their errors still use the standard error format.
- **`request_id`** is created at the first service and passed on in the `X-Request-ID` header, so one upload can be followed through every log.
- **Logs** are JSON lines on stdout.
- **Access:** users send a JWT. Services call each other with one shared internal token from a Kubernetes Secret. Metadata treats that token as admin.
- **Independence:** each service has its own folder, dependencies, Dockerfile, tests and manifests. The small response/logging helper is copied into each service, not shared.
- **Timeouts:** every call between services gives up after 5 seconds.

## 4. The five services

Tables and columns are exactly those in the spec. Only constraints and indexes are added, because the spec asks for them.

### Auth
- **Register** returns `user_id` and `token`. **Login** returns `token` and `refresh_token`. **Refresh** swaps a refresh token for a new pair. **Verify** returns `user_id` and `role`.
- Passwords are hashed with bcrypt. Refresh tokens are stored only as hashes. Access tokens last 1 hour, refresh tokens 7 days.
- **Constraints and indexes:** `users.email` unique; `role` is `user` or `admin`; `refresh_tokens.token_hash` unique; index on `refresh_tokens.user_id`.

### Metadata
- Users see only their own files. Admins see all of them.
- `GET /files/{id}` includes the file's chunks and the nodes holding each one. Replication uses this to find affected chunks, so no new endpoint is needed.
- `PUT /chunks/{id}/replicas` takes `{"nodes": ["storage-0","storage-1"]}` and replaces the old list.
- **File status:** `UPLOADING`, then `AVAILABLE` or `FAILED`. Only `AVAILABLE` files can be downloaded. Empty files are rejected.
- **Delete** removes the chunks from the nodes, then the database rows.
- **Constraints and indexes:** unique `(file_id, chunk_no)`; unique `(chunk_id, node_id)`; index on `files.owner_id`; deleting a file deletes its chunk and location rows.
- `node_id` holds the node's name, such as `storage-0`, matching the spec's example output.

### Storage Node
- Saves each chunk as a file and records its SHA-256 hash. It writes to a temporary file and then renames it, so a crash never leaves half a chunk.
- Re-checks the hash on every read and returns an error if the chunk is damaged.
- Keeps trying to register until the Registry answers, then sends a heartbeat every 5 seconds.
- **Chaos** applies only to `/objects`. If it also hit `/health`, Kubernetes would restart the pod in the middle of the demo.
  - `POST /chaos/latency` takes `{"ms": 500}`, `POST /chaos/error-rate` takes `{"rate": 0.5}`, `DELETE /chaos` clears both.

### Node Registry
- Every 5 seconds it marks DOWN any node silent for more than 15 seconds (set in the ConfigMap) and notifies Replication.
- Both copies of the Registry run this check. A single `UPDATE ... WHERE status='UP' ... RETURNING` makes sure only one of them sends the alert.
- A node that sends a heartbeat again is marked UP.
- **Constraints and indexes:** `nodes.name` unique; index on `(status, last_seen)`.

### Replication
- **Placement:** sort the UP nodes by name and start at position `chunk_id mod node count`. Consecutive chunks therefore rotate evenly around the three nodes.
- **Repair:** one task per chunk that has too few live copies.
- **Two workers, no clashes:** a worker locks its task row (`FOR UPDATE SKIP LOCKED`) while it copies. The other worker skips it, and if a worker crashes the lock is released automatically.
- **Retries:** up to 5 attempts, then `FAILED`. The next integrity check creates a new task.
- **Integrity check:** `POST /integrity/check` verifies the number of copies and their hashes. A lighter version that only counts copies runs every 60 seconds and catches anything a lost alert missed.
- **Constraints and indexes:** task status is `PENDING`, `DONE` or `FAILED`; only one `PENDING` task per chunk; index on `status`.

## 5. The three main flows

### Upload
1. Metadata verifies the token with Auth and creates the file as `UPLOADING`.
2. For each 1 MB chunk it computes the hash, saves the chunk row (which gives the `chunk_id`), and asks Replication for target nodes.
3. It gets node addresses from the Registry, sends the chunk to both nodes and records the nodes that succeeded.
4. The file becomes `AVAILABLE`.

If only one node accepts a chunk, the upload continues and the integrity check adds the second copy within about a minute. If neither does, the file becomes `FAILED` and the user gets an error.

### Download
Metadata reads the chunks in order. If a node is down, slow, returning errors or holding a damaged chunk, it uses the other copy. It checks each hash before sending the chunk on.

### A node dies
1. Heartbeats stop. Within 15 to 20 seconds the Registry marks the node DOWN and notifies Replication.
2. Replication finds every chunk on that node and creates a task for each.
3. Workers copy each chunk from the surviving node to a healthy one.
4. Only after a successful copy is the chunk's location list updated. If no copy survives, the old location is kept, so the chunk is usable again when its node returns.

**Known limits, kept for simplicity:** a node that returns still has its old chunk files, which waste space but are never read. With fewer than 2 healthy nodes, the second copies wait until a node returns.

## 6. Kubernetes

- Each service has `deployment.yaml`, `service.yaml` (ClusterIP), `configmap.yaml` and `secret.yaml`. Storage Node has a StatefulSet instead of a Deployment.
- The storage Service is headless (`clusterIP: None`), so each node has its own address, such as `storage-0.storage`.
- Each storage node and each PostgreSQL has its own PersistentVolumeClaim.
- Liveness uses `/health`. Readiness uses `/ready`.
- Real secret values are not committed. The repository holds placeholders.

## 7. Monitoring

Prometheus collects metrics every 2 seconds. One Grafana dashboard shows: request rate, error rate, response time, nodes UP, chunks per node, and repair tasks created, completed and pending.

## 8. CI/CD

One GitHub Actions pipeline with a matrix over the 5 services:

```
Lint -> Unit -> Integration -> Docker build -> Push to GHCR -> Deploy -> Smoke test -> Tag release
                                                                              |
                                                                              +-- fails -> Rollback
```

- **Integration test:** start everything with Docker Compose, upload a file, download it and compare hashes.
- **Deploy:** the pipeline cannot reach a Minikube running elsewhere, so the pipeline starts Minikube inside its own runner. It deploys the last release, then upgrades to the new version.
- **Rollback:** if the smoke test fails, `kubectl rollout undo` restores the last release. The very first run has no earlier release to return to.
- Pull requests stop after the Docker build. Only the main branch pushes and deploys.

## 9. Demonstration script

| Show | How |
|---|---|
| File upload | Upload a small file through Metadata's `/docs` page, then a 200 MB file with `curl` in the terminal |
| Chunk distribution | "Chunks per node" in Grafana, and `GET /chunks/{id}/replicas` |
| Node failure | `kubectl scale statefulset storage --replicas=2` |
| Auto re-replication | Repair tasks rise and finish in Grafana; download the file and compare its hash |
| Metrics spike | Request rate during the upload and the repair |
| Chaos injection | Add latency, then errors, to `storage-0`; downloads still succeed |
| CI pipeline run | Open a finished run on GitHub |
| Kubernetes scaling | `kubectl scale deployment metadata --replicas=4` |
| Auto restart | `kubectl exec deploy/auth -- sh -c "kill 1"`; the restart count goes up |
| Readiness blocks traffic | Scale Auth's PostgreSQL to 0. Auth pods show `0/1` and receive no traffic, without restarting |

**Important:** do not demonstrate node failure with `kubectl delete pod`. Kubernetes normally brings the pod back before the 15 seconds pass, so no repair happens. Scaling to 2 keeps `storage-2` away.

The file is large on purpose: repairing a tiny one finishes too fast to see on a graph.

## 10. Repository layout

```
services/
  auth/  metadata/  storage-node/  node-registry/  replication/
      app/  tests/  Dockerfile  requirements.txt  k8s/
infra/           PostgreSQL, Prometheus and Grafana manifests
tests/e2e/       upload/download and node-failure tests
docs/            diagrams
docker-compose.yml
.github/workflows/ci.yml
```

## 11. Build order

Each step ends with something that works.

1. **Auth.** Register, log in, verify. This sets the pattern for the other four.
2. **Node Registry and Storage Node.** Three nodes register; stopping one marks it DOWN.
3. **Replication (placement) and Metadata.** Upload and download a file with matching hashes.
4. **Replication (repair).** Stop a node and watch the copies return.
5. **Kubernetes.** The same behaviour on Minikube.
6. **Prometheus, Grafana and chaos.**
7. **CI/CD.**
8. **Diagrams and a full rehearsal of the demonstration.**

## 12. Requirements checklist

| Spec section | Requirement | Covered in |
|---|---|---|
| 2 | Own database, REST only, health/ready, containers, tests, API docs | 1, 3, 10 |
| 2 | 2 replicas (Storage Node: 3) | 1 |
| 2.1 | 5 ERDs and 5 sequence diagrams | Build step 8 |
| 2.1 | Architecture, collaboration and deployment diagrams | Build step 8 |
| 2.1 | Two real-world references: HDFS and Ceph | Architecture diagram |
| 3 | Standard response format | 3 |
| 4 | `/metrics`, JSON logs, ConfigMaps, Secrets, chaos endpoints | 3, 4, 6, 7 |
| 5 | All listed endpoints and tables | 4 |
| 7 | 8 pipeline stages and rollback | 8 |
| 8 | Manifests, restart, readiness, scaling | 6, 9 |
| 9 | 8 demonstration items | 9 |

**Ask the TA:** the spec wants an "event-driven" architecture diagram but allows only REST. This design shows node-down as an event delivered by a REST call, with no message broker. Also confirm that demonstrating Minikube from Codespaces is allowed.

