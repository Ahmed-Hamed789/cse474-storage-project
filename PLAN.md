# Distributed File Storage Implementation Plan

> **For coding agents:** read `AGENTS.md` first. Work through this plan one task at a time and tick each step (`- [ ]`) when it is done.

**Goal:** Build, deploy and demonstrate the CSE474 storage platform: files split into 1 MB chunks, two copies of each, and automatic repair when a node dies.

**Architecture:** Five FastAPI services that talk only over REST. Four run as 2 replicas with their own PostgreSQL; Storage Node runs as 3 instances with SQLite. Background work (heartbeats, failure sweep, repair) runs in daemon threads inside the owning service.

**Tech Stack:** Python 3.11, FastAPI, psycopg 3, httpx, PostgreSQL 16, SQLite, Docker Compose, Minikube, Prometheus, Grafana, GitHub Actions, GitHub Codespaces.

**Spec:** [DESIGN.md](DESIGN.md), which implements `CSE474_PROJECT_Final_Individual-2.docx`. Read both.

## Global Constraints

- Repository root is this folder (`kholy/`). All paths below are relative to it.
- No frontend, extra services, extra endpoints or extra database columns. Tables have exactly the columns in section 5 of the .docx; only constraints and indexes are added.
- Every service exposes `GET /health`, `GET /ready`, `GET /metrics`, and `/docs`. `/ready` checks only the service's own database.
- JSON responses use the section 3 envelope: `{"success", "data" | "error", "meta": {"service", "request_id"}}`. Only file downloads, chunk downloads and `/metrics` are not JSON.
- Service names: `auth`, `metadata`, `storage-node`, `node-registry`, `replication`. Every container listens on port 8000.
- Chunk size 1048576 bytes. Replication factor 2. Heartbeat every 5 s. DOWN after 15 s. Calls between services time out after 5 s.
- Write plain synchronous endpoints (`def`) and synchronous httpx.
- Services share no code at runtime. `common.py` and `db.py` are copied into each service.
- Pin every dependency with `==` at the version installed when it is first added.
- No real secret is ever committed.

## Review Focus

Each line has a test in the task named.

1. File names with Arabic letters, quotes or line breaks: the download works and the name survives (Task 5).
2. Files of 1 byte, exactly 1 MB, and 1 MB + 1 byte: correct chunk count and identical bytes back (Task 5).
3. A node returns with an empty disk: downloads use the other copy, the integrity check repairs it, and the last known location is never erased (Tasks 5, 6).
4. The Registry was offline and wrongly marks every node DOWN: no needless copying once nodes are UP again (Task 6).
5. Passwords over 72 bytes, bcrypt's limit: a clear validation error, not a crash (Task 1).

## Before Task 1: Codespaces setup

Everything runs in GitHub Codespaces, so the laptop needs no Docker and no virtualization. If Docker does work locally, the same commands run there too.

- [x] Create a **private** GitHub repository and upload every file in this folder to `main`, including `.devcontainer/devcontainer.json`, which installs Python 3.11, Docker, kubectl, Minikube and the Codex extension.

In that file, keep `-bookworm` in the image name: the Docker feature does not install with its default settings on Debian 13.

- [x] On GitHub, choose **Code > Codespaces > New with options** and pick the **2-core** machine.
- [x] Check in its terminal: `docker run --rm hello-world` prints "Hello from Docker!", and `minikube version` and `kubectl version --client` both print a version.

**Using the free hours well** (120 core-hours a month on a free account, 180 with the GitHub Student Developer Pack):

| Tasks | Machine | Free hours used per hour |
|---|---|---|
| 1 to 6, rest of 9 | 2-core | 2 |
| 7, 8, 9 (step 4 only), 10 and the demonstration | 4-core | 4 |

- Change the machine type from the codespace's menu on GitHub. It does not need to be recreated.
- Stop the codespace when you finish. It otherwise runs until it has been idle for 30 minutes.
- Push after every commit. Work that is not pushed is lost if the codespace is deleted.
- After a restart, run `docker start test-pg` for unit tests, or `minikube start` for Kubernetes.
- Check the remaining hours in GitHub's billing settings a week before the demonstration, and keep at least 5 hours of 4-core time (20 core-hours) for it.

## Files in every service

```
services/<name>/
  app/main.py       endpoints
  app/common.py     envelope, errors, logs, metrics, internal token
  app/db.py         PostgreSQL pool and schema (not in storage-node)
  app/schema.sql    tables, constraints, indexes
  tests/conftest.py, tests/test_*.py
  Dockerfile  requirements.txt
  k8s/              added in Task 7
```

Extra files are listed in each task. Commands run from the repository root in the Codespace terminal with `.venv` active. Because every service package is called `app`, run tests one service at a time: `(cd services/auth && python -m pytest -v)`.

---

### Task 1: Repository and Auth service

**Files:**
- Create: `.gitignore`, `requirements-dev.txt` (pytest, respx, ruff), `ruff.toml`
- Create: `services/auth/` as above, plus `app/security.py`
- Test: `services/auth/tests/test_common.py`, `test_auth.py`

**Interfaces, copied into later services:**

```python
# common.py
class ApiError(Exception):            # (status: int, code: str, message: str, details: dict | None = None)
def create_app(service: str, ready: Callable[[], None], lifespan=None) -> FastAPI
def ok(data: dict, status: int = 200) -> JSONResponse
def require_internal(token) -> None   # dependency; 401 UNAUTHORIZED unless X-Internal-Token matches env INTERNAL_TOKEN
def call_headers() -> dict[str, str]  # X-Request-ID and X-Internal-Token for outgoing calls

# db.py
def start(schema_sql: str) -> None    # background thread; retries every 2 s until the schema is applied
def ready() -> None                   # raises if the schema is not applied or SELECT 1 fails within 2 s
def conn()                            # context manager: pooled connection, dict rows, commit on success
```

**Endpoints:**

| Endpoint | Input | `data` | Errors |
|---|---|---|---|
| `POST /auth/register` | name, email, password | `user_id`, `token` (201) | 409 `EMAIL_TAKEN`, 422 `VALIDATION_ERROR` |
| `POST /auth/login` | email, password | `token`, `refresh_token` | 401 `INVALID_CREDENTIALS` |
| `POST /auth/refresh` | refresh_token | `token`, `refresh_token` | 401 `INVALID_TOKEN` |
| `GET /auth/verify` | Bearer header | `user_id`, `role` | 401 `INVALID_TOKEN` |

Environment: `DATABASE_URL`, `JWT_SECRET`, `INTERNAL_TOKEN`.

- [x] **Step 1: Set up.** In `.gitignore`, list `.venv`, `__pycache__`, `.env`, `*.db`, `data/`. Create `.venv`, then start the test database:

```bash
docker run -d --name test-pg -e POSTGRES_PASSWORD=test -p 5433:5432 postgres:16-alpine
```

`conftest.py` uses `TEST_DATABASE_URL`, default `postgresql://postgres:test@localhost:5433/postgres`. It recreates the `public` schema before each test and provides a `client` fixture that waits until `/ready` returns 200.

- [x] **Step 2: Write the failing tests for `common.py`.**

```python
def test_health_envelope(client):
    r = client.get("/health", headers={"X-Request-ID": "abc"})
    assert r.status_code == 200
    assert r.json()["success"] is True
    assert r.json()["meta"] == {"service": "auth", "request_id": "abc"}

def test_unknown_route_uses_error_envelope(client):
    r = client.get("/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert r.json()["meta"]["request_id"]

def test_ready_is_503_when_database_is_down(client, monkeypatch):
    monkeypatch.setattr("app.db.conn", Mock(side_effect=RuntimeError))
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["error"]["code"] == "NOT_READY"

def test_metrics_count_requests(client):
    client.get("/health")
    assert "http_requests_total" in client.get("/metrics").text
```

- [x] **Step 3: Write the failing Auth tests.** `ALI = {"name": "Ali", "email": "a@mail.com", "password": "Strong123"}`

```python
def test_register_then_verify(client):
    d = client.post("/auth/register", json=ALI).json()["data"]
    v = client.get("/auth/verify", headers={"Authorization": f"Bearer {d['token']}"})
    assert v.json()["data"] == {"user_id": d["user_id"], "role": "user"}

def test_email_is_unique_ignoring_case(client):
    client.post("/auth/register", json=ALI)
    r = client.post("/auth/register", json={**ALI, "email": "A@MAIL.COM"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EMAIL_TAKEN"

@pytest.mark.parametrize("pw", ["short", "x" * 73, "ع" * 40])
def test_bad_password_length_is_422(client, pw):
    assert client.post("/auth/register", json={**ALI, "password": pw}).status_code == 422

def test_wrong_password_and_unknown_email_look_the_same(client):
    client.post("/auth/register", json=ALI)
    a = client.post("/auth/login", json={"email": ALI["email"], "password": "Wrong1234"})
    b = client.post("/auth/login", json={"email": "no@mail.com", "password": "Wrong1234"})
    assert a.status_code == b.status_code == 401
    assert a.json()["error"] == b.json()["error"]

def test_refresh_token_works_once(client):
    client.post("/auth/register", json=ALI)
    t = client.post("/auth/login", json=ALI).json()["data"]["refresh_token"]
    assert client.post("/auth/refresh", json={"refresh_token": t}).status_code == 200
    assert client.post("/auth/refresh", json={"refresh_token": t}).status_code == 401

def test_expired_token_is_401(client):
    old = security.make_token(user_id=1, role="user", ttl_seconds=-1)
    assert client.get("/auth/verify", headers={"Authorization": f"Bearer {old}"}).status_code == 401
```

- [x] **Step 4: Run them.** `(cd services/auth && python -m pytest -v)`. Expected: FAIL, modules missing.

- [x] **Step 5: Implement `common.py` and `db.py`.**
  - `request_id` comes from `X-Request-ID` or a new UUID. Keep it on `request.state` for error handlers and in a context variable for `call_headers()`.
  - Map `RequestValidationError` to 422 `VALIDATION_ERROR` and unhandled exceptions to 500 `INTERNAL_ERROR` without leaking the exception text.
  - Metrics: counter `http_requests_total` and histogram `http_request_duration_seconds`, with labels `service`, `method`, `path` (the route template, never the raw URL) and, on the counter, `status`.
  - Log one JSON line per request: time, level, service, request_id, method, path, status, duration_ms.
  - Apply the schema inside `pg_advisory_lock(474)`. Two replicas running `CREATE TABLE IF NOT EXISTS` together can otherwise fail.
  - Give the pool `check=ConnectionPool.check_connection` so it recovers when PostgreSQL restarts.

- [x] **Step 6: Implement Auth.** Schema from DESIGN section 4. In `security.py`: `make_token(user_id, role, ttl_seconds=3600) -> str` (HS256), `hash_password`, `check_password`, `new_refresh_token() -> tuple[str, str]` (token, SHA-256). Passwords are 8 to 72 bytes in UTF-8. Store emails in lowercase. Use up a refresh token with `DELETE ... WHERE token_hash=%s AND expires_at > now() RETURNING user_id`. Read the Bearer token with FastAPI's `HTTPBearer(auto_error=False)` so `/docs` shows an Authorize button.

- [x] **Step 7: Run the tests again.** Expected: all PASS. `ruff check .` is clean.

- [x] **Step 8: Dockerfile.** Base `python:3.11-slim`, non-root user, and the exec form `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]` so the app is process 1. `docker build services/auth` succeeds.

- [x] **Step 9: Commit.** `feat: add auth service`

---

### Task 2: Node Registry

**Files:**
- Create: `services/node-registry/`, plus `app/sweep.py`
- Test: `tests/test_nodes.py`, `tests/test_sweep.py`

**Interfaces:**
- Consumes: `common.py` and `db.py` from Task 1.
- Produces (all need the internal token):

| Endpoint | Input | `data` |
|---|---|---|
| `POST /nodes/register` | `name`, `base_url` | `id`, `name`, `status` |
| `POST /nodes/{id}/heartbeat` | `used_bytes` | `id`, `status`; 404 `NODE_NOT_FOUND` |
| `GET /nodes?status=UP` | optional status | `nodes`: list of `id, name, base_url, last_seen, status, used_bytes`, sorted by name |

- Calls `POST {REPLICATION_URL}/replication/node-down` with `{"node": "storage-2"}`.
- `sweep.py`: `mark_down(timeout_seconds: int) -> list[str]`, `notify(name: str) -> bool`, `start() -> None`.

Environment: `DATABASE_URL`, `INTERNAL_TOKEN`, `REPLICATION_URL`, `NODE_TIMEOUT_SECONDS=15`, `SWEEP_INTERVAL_SECONDS=5`.

- [x] **Step 1: Write the failing tests.** Fixture helpers: `register(name)` returns the id; `age(name, seconds)` moves `last_seen` back.

```python
def test_registering_twice_keeps_one_node(register, client):
    assert register("storage-0") == register("storage-0")

def test_heartbeat_revives_a_down_node(register, age, client):
    i = register("storage-0"); age("storage-0", 60); mark_down(15)
    client.post(f"/nodes/{i}/heartbeat", json={"used_bytes": 5})
    assert [n["name"] for n in client.get("/nodes?status=UP").json()["data"]["nodes"]] == ["storage-0"]

def test_only_silent_nodes_go_down(register, age):
    register("storage-0"); register("storage-1"); age("storage-1", 16)
    assert mark_down(15) == ["storage-1"]

def test_two_sweepers_report_a_failure_once(register, age):
    register("storage-0"); age("storage-0", 16)
    with ThreadPoolExecutor(2) as ex:
        results = list(ex.map(mark_down, [15, 15]))
    assert sorted(map(len, results)) == [0, 1]

@respx.mock
def test_notify_tries_three_times():
    route = respx.post(url__regex=".*/replication/node-down").respond(500)
    assert notify("storage-1") is False and route.call_count == 3

def test_internal_token_is_required(client):
    assert client.get("/nodes", headers={"X-Internal-Token": "wrong"}).status_code == 401
```

- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.** Registering is an upsert on `name`. `mark_down` is one statement, using the database clock so the replicas never disagree:

```sql
UPDATE nodes SET status='DOWN'
WHERE status='UP' AND last_seen < now() - make_interval(secs => %s) RETURNING name
```

Metric: gauge `nodes_up`, read from the database. The sweep thread logs errors and keeps running.

- [x] **Step 4: Run the tests.** Expected: PASS.
- [x] **Step 5: Commit.** `feat: add node registry`

---

### Task 3: Storage Node

**Files:**
- Create: `services/storage-node/`, plus `app/store.py`, `app/chaos.py`, `app/heartbeat.py`. No `db.py`.
- Test: `tests/test_objects.py`, `test_chaos.py`, `test_heartbeat.py`

**Interfaces:**
- Consumes: Task 2's register and heartbeat endpoints.
- Produces (all need the internal token):

| Endpoint | Input | Result |
|---|---|---|
| `PUT /objects/{chunk_id}` | raw bytes, header `X-Chunk-SHA256` | `chunk_id`, `size`, `hash`; 400 `HASH_MISMATCH` |
| `GET /objects/{chunk_id}` | none | raw bytes, header `X-Chunk-SHA256`; 404 `OBJECT_NOT_FOUND`; 500 `CHUNK_CORRUPTED` |
| `DELETE /objects/{chunk_id}` | none | `deleted` (true or false), always 200 |
| `POST /chaos/latency` | `{"ms": 0..60000}` | the active rules |
| `POST /chaos/error-rate` | `{"rate": 0..1}` | the active rules |
| `DELETE /chaos` | none | no active rules |

Environment: `NODE_NAME`, `BASE_URL`, `REGISTRY_URL`, `INTERNAL_TOKEN`, `DATA_DIR=/data`.

- [x] **Step 1: Write the failing tests.** `put(id, body)` sends the correct hash header.

```python
def test_round_trip(client, put):
    put(21, b"hello")
    r = client.get("/objects/21")
    assert r.content == b"hello" and r.headers["X-Chunk-SHA256"] == sha256(b"hello").hexdigest()

def test_wrong_hash_stores_nothing(client):
    r = client.put("/objects/1", content=b"x", headers={"X-Chunk-SHA256": "0" * 64})
    assert r.status_code == 400 and client.get("/objects/1").status_code == 404

def test_put_replaces_a_damaged_copy(client, put, data_dir):
    put(1, b"good"); damage(data_dir, 1)
    assert client.get("/objects/1").json()["error"]["code"] == "CHUNK_CORRUPTED"
    put(1, b"good")
    assert client.get("/objects/1").content == b"good"

def test_delete_twice_is_fine(client, put):
    put(1, b"x")
    assert [client.delete("/objects/1").status_code for _ in range(2)] == [200, 200]

def test_errors_hit_objects_but_not_health(client, put):
    put(1, b"x"); client.post("/chaos/error-rate", json={"rate": 1})
    assert client.get("/objects/1").json()["error"]["code"] == "CHAOS_ERROR"
    assert all(client.get(p).status_code == 200 for p in ["/health", "/ready", "/metrics"])
    client.delete("/chaos")
    assert client.get("/objects/1").status_code == 200

def test_latency_delays_objects(client, put):
    put(1, b"x"); client.post("/chaos/latency", json={"ms": 300})
    start = time.monotonic(); client.get("/objects/1")
    assert time.monotonic() - start >= 0.3

@respx.mock
def test_unknown_node_registers_again():
    reg = respx.post(url__regex=".*/nodes/register").respond(json={"success": True, "data": {"id": 4}})
    respx.post(url__regex=r".*/nodes/\d+/heartbeat").respond(404)
    assert heartbeat.beat(node_id=9) == 4 and reg.called
```

- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.**
  - `chunk_id` is typed `int`, so a path can never leave `DATA_DIR`.
  - Read the raw body in a small async dependency; keep the endpoint itself synchronous.
  - Write to a uniquely named temporary file, fsync, `os.replace`, then upsert the row.
  - Chaos rules live in `chaos_rules` (one row per type) and run as a dependency on the `/objects` routes. `CHAOS_ERROR` is a 503.
  - `beat(node_id: int | None) -> int | None` registers when the id is `None` or unknown, and returns `None` if the Registry cannot be reached. Its thread runs every 5 s and never affects `/ready`.
  - Metrics: gauges `storage_chunks` and `storage_used_bytes`, label `node`.
- [x] **Step 4: Run the tests.** Expected: PASS.
- [x] **Step 5: Commit.** `feat: add storage node with chaos endpoints`

---

### Task 4: Replication, placement only

**Files:**
- Create: `services/replication/`, plus `app/planner.py`, `app/clients.py`
- Test: `tests/test_planner.py`

**Interfaces:**
- Consumes: `GET /nodes?status=UP`.
- Produces: `POST /replication/plan` (internal), input `chunk_id`, `size`; `data` is `chunk_id`, `target_nodes`; 503 `NO_HEALTHY_NODES`.
- `planner.choose_nodes(chunk_id: int, nodes: list[str], count: int) -> list[str]`
- `clients.up_nodes() -> dict[str, str]` (name to base URL)

- [x] **Step 1: Write the failing tests.**

```python
N = ["storage-0", "storage-1", "storage-2"]

def test_three_chunks_spread_two_per_node():
    assert Counter(n for c in (7, 8, 9) for n in choose_nodes(c, N, 2)) == {n: 2 for n in N}

def test_copies_are_on_different_nodes():
    assert all(len(set(choose_nodes(c, N, 2))) == 2 for c in range(30))

def test_input_order_does_not_matter():
    assert choose_nodes(5, N, 2) == choose_nodes(5, N[::-1], 2)

def test_fewer_nodes_than_copies():
    assert choose_nodes(5, ["storage-1"], 2) == ["storage-1"] and choose_nodes(5, [], 2) == []

def test_no_nodes_is_503(client, registry_returns):
    registry_returns([])
    r = client.post("/replication/plan", json={"chunk_id": 1, "size": 10})
    assert r.status_code == 503 and r.json()["error"]["code"] == "NO_HEALTHY_NODES"
```

- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.** Create both tables now. Insert one `replication_policies` row (id 1, from env `REPLICATION_FACTOR=2`) with `ON CONFLICT DO NOTHING`; plans read the factor from that row. `replication_tasks.target_node` may be null. Add the unique index on `chunk_id` `WHERE status='PENDING'`.
- [x] **Step 4: Run the tests.** Expected: PASS.
- [x] **Step 5: Commit.** `feat: add replication planning`

---

### Task 5: Metadata, and the first full upload

**Files:**
- Create: `services/metadata/`, plus `app/clients.py`, `app/upload.py`, `app/download.py`
- Create: `docker-compose.yml`, `.env.example`, `tests/e2e/conftest.py`, `tests/e2e/test_upload_download.py`
- Test: `services/metadata/tests/test_access.py`, `test_upload.py`, `test_download.py`

**Interfaces:**
- Consumes: Auth `verify`, Replication `plan`, Registry `GET /nodes`, Storage `/objects`.
- Produces:

| Endpoint | Who | `data` |
|---|---|---|
| `POST /files` (multipart field `file`) | user | `file_id`, `chunks`, `replication_factor`, `status` (201) |
| `GET /files` | user; admin sees all | `files`: list of `file_id, filename, size, status, created_at` |
| `GET /files/{id}` | owner, admin | the same fields plus `chunks`: list of `chunk_id, chunk_no, hash, size, replicas` (node names) |
| `GET /files/{id}/download` | owner, admin | raw bytes |
| `DELETE /files/{id}` | owner, admin | `file_id`, `deleted` |
| `GET /chunks/{id}/replicas` | owner, admin | `chunk_id`, `hash`, `size`, `nodes` (names) |
| `PUT /chunks/{id}/replicas` | admin only | the same; input `{"nodes": [...]}`, at least one |

- Errors: 401 `UNAUTHORIZED`, 403 `FORBIDDEN`, 404 `FILE_NOT_FOUND` or `CHUNK_NOT_FOUND` (also used for other people's files), 400 `EMPTY_FILE`, 409 `FILE_NOT_AVAILABLE`, 503 `AUTH_UNAVAILABLE`, `STORAGE_UNAVAILABLE` or `CHUNK_UNAVAILABLE`.
- `current_user() -> User(id: int, role: str)` is a dependency. A valid internal token gives `User(0, "admin")`.

Environment: `DATABASE_URL`, `INTERNAL_TOKEN`, `AUTH_URL`, `REPLICATION_URL`, `REGISTRY_URL`, `CHUNK_SIZE=1048576`.

- [x] **Step 1: Write the failing unit tests.** The `cluster` fixture uses respx to fake Auth, Registry, Replication and three in-memory nodes. It offers `cluster.fail(node)`, `cluster.wipe(node)` and `cluster.damage(node)`.

```python
MB = 1048576

@pytest.mark.parametrize("size,chunks", [(1, 1), (MB, 1), (MB + 1, 2), (3 * MB, 3)])
def test_round_trip_sizes(api, cluster, size, chunks):
    body = os.urandom(size)
    d = api.upload("f.bin", body)
    assert (d["chunks"], d["replication_factor"], d["status"]) == (chunks, 2, "AVAILABLE")
    assert api.download(d["file_id"]).content == body

@pytest.mark.parametrize("name", ["تقرير.pdf", 'a"b.txt', "a\r\nX-Evil: 1.txt"])
def test_file_names_survive(api, cluster, name):
    r = api.download(api.upload(name, b"x")["file_id"])
    assert r.status_code == 200 and "X-Evil" not in r.headers
    assert quote(name, safe="") in r.headers["Content-Disposition"]

def test_empty_file_is_rejected(api, cluster):
    assert api.upload_raw("f", b"").json()["error"]["code"] == "EMPTY_FILE"

def test_upload_survives_one_dead_node(api, cluster):
    cluster.fail("storage-0")
    d = api.upload("f", os.urandom(3 * MB))
    assert d["status"] == "AVAILABLE" and d["replication_factor"] == 1

def test_upload_fails_when_no_node_accepts(api, cluster):
    for n in cluster.nodes: cluster.fail(n)
    assert api.upload_raw("f", b"x").json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    assert api.files()[0]["status"] == "FAILED"

@pytest.mark.parametrize("fault", ["fail", "wipe", "damage"])
def test_download_uses_the_other_copy(api, cluster, fault):
    body = os.urandom(3 * MB); i = api.upload("f", body)["file_id"]
    getattr(cluster, fault)("storage-1")
    assert api.download(i).content == body

def test_no_copy_left_is_a_clean_503(api, cluster):
    i = api.upload("f", b"x")["file_id"]
    for n in cluster.nodes: cluster.wipe(n)
    assert api.download(i).json()["error"]["code"] == "CHUNK_UNAVAILABLE"

def test_other_users_get_404(api, other_api, cluster):
    i = api.upload("f", b"x")["file_id"]
    assert other_api.get(f"/files/{i}").status_code == 404 and other_api.files() == []

def test_replica_update_is_internal_and_never_empty(api, internal, cluster):
    c = api.chunks(api.upload("f", b"x")["file_id"])[0]["chunk_id"]
    assert api.put(f"/chunks/{c}/replicas", json={"nodes": ["storage-2"]}).status_code == 403
    assert internal.put(f"/chunks/{c}/replicas", json={"nodes": []}).status_code == 422
    assert internal.put(f"/chunks/{c}/replicas", json={"nodes": ["storage-2"]}).status_code == 200
    assert api.chunks_of(c)["nodes"] == ["storage-2"]
```

- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.**
  - Read the upload 1 MB at a time; never hold the whole file in memory.
  - `replication_factor` in the upload response is the lowest number of copies any chunk really has.
  - On download, fetch the first chunk before sending headers, so total failure is a proper 503. Try UP nodes first. A node that fails once is tried last for the rest of that download.
  - Send `Content-Length`, and the name as `filename*=UTF-8''<percent-encoded>`.
  - Deleting objects on nodes is best effort; the database rows always go.
- [x] **Step 4: Run the unit tests.** Expected: PASS.
- [x] **Step 5: Write `docker-compose.yml`.** One container per service, one PostgreSQL per database, three storage nodes with volumes. Host ports: auth 8001, metadata 8002, node-registry 8003, replication 8004, storage 8010 to 8012. Secrets come from `.env`, copied from `.env.example`.
- [x] **Step 6: Write the end-to-end test.**

```python
def test_three_chunks_on_three_nodes(user):
    body = os.urandom(3 * MB)
    f = user.upload("demo.bin", body)
    nodes = Counter(n for c in user.chunks(f["file_id"]) for n in c["replicas"])
    assert nodes == {"storage-0": 2, "storage-1": 2, "storage-2": 2}
    assert user.download(f["file_id"]) == body
```

- [x] **Step 7: Run it.** `docker compose up -d --build --wait && python -m pytest tests/e2e -v`. Expected: PASS. Then upload a file by hand through `/docs` on forwarded port 8002 (the Ports tab in Codespaces).
- [x] **Step 8: Commit.** `feat: add metadata service and end-to-end upload`

---

### Task 6: Repair and integrity checking

**Files:**
- Create: `services/replication/app/checker.py`, `app/worker.py`
- Modify: `services/replication/app/main.py`, `app/clients.py`
- Test: `services/replication/tests/test_worker.py`, `test_checker.py`, `tests/e2e/test_node_failure.py`

**Interfaces:**
- Consumes: Metadata `GET /files`, `GET /files/{id}`, `GET` and `PUT /chunks/{id}/replicas`; Storage `/objects`.
- Produces (internal):

| Endpoint | `data` |
|---|---|
| `POST /replication/node-down` `{"node"}` | `node`, `tasks_created` |
| `GET /replication/tasks?status=` | `tasks`: list of all table columns, newest first, at most 500 |
| `POST /integrity/check` | `chunks_checked`, `under_replicated`, `corrupted`, `tasks_created` |

- `checker.enqueue_missing(exclude: str | None = None) -> int`, `checker.check(deep: bool) -> dict`
- `worker.run_once() -> bool` (False when there was nothing to do)

- [x] **Step 1: Write the failing tests.** The `world` fixture fakes Metadata, the Registry and the nodes in memory. Chunk 1 starts on storage-0 and storage-1.

```python
def test_node_down_creates_one_task_per_chunk(world, client):
    r = [client.post("/replication/node-down", json={"node": "storage-1"}) for _ in range(2)]
    assert [x.json()["data"]["tasks_created"] for x in r] == [1, 0]

def test_repair_copies_then_updates_locations(world):
    world.down("storage-1"); enqueue_missing(); run_once()
    assert world.replicas(1) == ["storage-0", "storage-2"]
    assert world.bytes("storage-2", 1) == world.bytes("storage-0", 1)
    assert tasks()[0]["status"] == "DONE"

def test_no_copy_when_nodes_are_back(world):
    world.down("storage-0"); world.down("storage-1"); enqueue_missing()
    world.up("storage-0"); world.up("storage-1"); run_once()
    assert tasks()[0]["status"] == "DONE" and world.writes == 0

def test_fails_after_five_attempts_and_keeps_locations(world):
    world.down("storage-1"); world.break_writes("storage-2"); enqueue_missing()
    for _ in range(6): run_once()
    assert (tasks()[0]["status"], tasks()[0]["attempts"]) == ("FAILED", 5)
    assert world.replicas(1) == ["storage-0", "storage-1"]

def test_deleted_file_ends_the_task(world):
    world.down("storage-1"); enqueue_missing(); world.delete_chunk(1); run_once()
    assert tasks()[0]["status"] == "DONE"

def test_two_workers_do_not_copy_twice(world):
    world.down("storage-1"); enqueue_missing()
    with ThreadPoolExecutor(2) as ex: list(ex.map(lambda _: run_once(), range(2)))
    assert world.writes == 1

@pytest.mark.parametrize("fault", ["wipe", "damage"])
def test_deep_check_repairs_a_bad_copy(world, fault):
    getattr(world, fault)("storage-1")
    assert check(deep=True)["corrupted"] == 1
    run_once()
    good = [n for n in world.replicas(1) if world.is_good(n, 1)]
    assert len(good) == 2

def test_last_location_is_never_erased(world):
    world.wipe("storage-0"); world.wipe("storage-1"); check(deep=True)
    assert world.replicas(1) == ["storage-0", "storage-1"]

def test_chaos_errors_are_not_corruption(world):
    world.chaos("storage-1")
    assert check(deep=True)["corrupted"] == 0
```

- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement the checker.**
  - Look only at files that are `AVAILABLE`. A chunk needs repair when fewer of its nodes are UP than the factor. `exclude` is the node named in `node-down`.
  - Insert tasks with `ON CONFLICT DO NOTHING`.
  - The deep check reads every copy on UP nodes. A copy is bad on `OBJECT_NOT_FOUND`, `CHUNK_CORRUPTED` or a hash that differs from Metadata's. Timeouts and `CHAOS_ERROR` are not bad copies.
  - When at least one good copy exists, remove the bad nodes from the chunk's locations. It is then under-replicated and the normal repair handles it.
  - A thread runs `check(deep=False)` every 60 s.
- [x] **Step 4: Implement the worker.** One transaction per task, so a crash releases the lock:
  1. `SELECT ... WHERE status='PENDING' ORDER BY attempts, id LIMIT 1 FOR UPDATE SKIP LOCKED`
  2. Read the chunk's current locations. If the chunk is gone, or enough copies are UP, mark `DONE`.
  3. Choose the target with `choose_nodes(chunk_id, up_nodes_without_a_copy, 1)`. Copy from a live node, trying each in turn.
  4. Only after the write succeeds, `PUT` the live nodes plus the target, and mark `DONE`.
  5. On any failure add 1 to `attempts`; at 5 mark `FAILED`.

  The thread loops without pause while tasks succeed, and sleeps 2 s after a failure or when idle. Metrics: counters `replication_tasks_created_total` and `replication_tasks_completed_total`, gauge `replication_tasks_pending`.
- [x] **Step 5: Run the unit tests.** Expected: PASS.
- [x] **Step 6: Write the end-to-end failure tests.**

```python
def test_node_failure_heals(user, compose):
    body = os.urandom(5 * MB); f = user.upload("heal.bin", body)["file_id"]
    compose("stop", "storage-2")
    try:
        assert user.download(f) == body
        wait_until(lambda: all(set(c["replicas"]) == {"storage-0", "storage-1"}
                               for c in user.chunks(f)), timeout=90)
        assert user.download(f) == body
    finally:
        compose("start", "storage-2")
        wait_until(lambda: "storage-2" in up_nodes(), timeout=30)

def test_download_survives_chaos(user, chaos):
    body = os.urandom(3 * MB); f = user.upload("chaos.bin", body)["file_id"]
    with chaos("storage-0", rate=1):
        assert user.download(f) == body
```

- [x] **Step 7: Run them.** `docker compose up -d --build --wait && python -m pytest tests/e2e -v`. Expected: PASS.
- [x] **Step 8: Commit.** `feat: add automatic repair and integrity check`

**Milestone:** the whole platform works locally. Everything after this is operations and documents.

---

### Task 7: Kubernetes

**Files:**
- Create in each `services/<name>/k8s/`: `deployment.yaml` (`statefulset.yaml` for storage-node), `service.yaml`, `configmap.yaml`, `secret.yaml`
- Create: `infra/namespace.yaml`, `infra/postgres/{auth,metadata,node-registry,replication}.yaml`
- Create: `infra/deploy.sh`, `infra/smoke.py`

**Interfaces:**
- Produces: `infra/deploy.sh <registry-prefix> <image-tag>` and `infra/smoke.py` (exit code 0 on success). Task 9 uses both.
- Object names: Deployments `auth`, `metadata`, `node-registry`, `replication`; StatefulSets `storage` and `postgres-<service>`; namespace `dfs`.

- [x] **Step 1: Write the manifests.**
  - Deployments have `replicas: 2`; `storage` has 3, with a 1 Gi claim per pod. Each PostgreSQL has a 1 Gi claim.
  - Liveness `/health` and readiness `/ready`: period 5 s, timeout 3 s, 3 failures.
  - `NODE_NAME` comes from `metadata.name`. `BASE_URL` is `http://$(NODE_NAME).storage:8000`. The `storage` Service has `clusterIP: None`.
  - `NODE_TIMEOUT_SECONDS: "15"` is in the node-registry ConfigMap.
  - Requests per service pod: 50m CPU, 96Mi memory. Memory limit: 256Mi.
  - Image: `${REGISTRY}/dfs-<service>:${IMAGE_TAG}`, with `imagePullPolicy: IfNotPresent`. `terminationGracePeriodSeconds: 5` for storage.
- [x] **Step 2: Write `deploy.sh`.** Manifests contain the placeholders `${REGISTRY}`, `${IMAGE_TAG}`, `${INTERNAL_TOKEN}`, `${JWT_SECRET}` and `${DB_PASSWORD}`, filled with `sed` and piped to `kubectl apply -f -`. Secret values are reused from the cluster if they exist and generated with `openssl rand -hex 24` otherwise, so a second deploy does not break the databases. It waits for every rollout, up to 180 s each, and exits non-zero on failure.
- [x] **Step 3: Write `smoke.py`.** Port-forward Auth and Metadata, register a user with a random email, upload 3 MB, download it and compare hashes. Retry for up to 60 s while nodes register.
- [x] **Step 4: Deploy.** Verified on the existing 2-core Codespace with 4096 MiB instead of the suggested 4 cores.

```bash
minikube start --driver=docker --cpus 4 --memory 6g
for s in auth metadata storage-node node-registry replication; do
  docker build -t local/dfs-$s:dev services/$s && minikube image load local/dfs-$s:dev
done
bash infra/deploy.sh local dev && python infra/smoke.py
kubectl config set-context --current --namespace=dfs
```

Expected: 15 pods Running and ready, and the smoke test passes.

- [x] **Step 5: Check each required behaviour and note the result.**

| Run | Expect |
|---|---|
| `kubectl exec deploy/auth -- sh -c "kill 1"` | That pod's RESTARTS goes up by 1 |
| `kubectl scale statefulset postgres-auth --replicas=0` | Auth pods show `0/1`, `kubectl get endpoints auth` is empty, no restarts. Scale back to 1 and they recover |
| `kubectl scale deployment metadata --replicas=4` | 4 ready pods |
| `kubectl scale statefulset storage --replicas=2` | Within about 30 s plus copying time, every chunk is on storage-0 and storage-1. Scale back to 3 |

- [x] **Step 6: Commit.** `feat: add kubernetes manifests`

---

### Task 8: Prometheus and Grafana

**Files:**
- Create: `infra/monitoring/prometheus.yaml`, `infra/monitoring/grafana.yaml`, `infra/monitoring/dashboard.json`
- Modify: `infra/deploy.sh` (apply the monitoring manifests; build the dashboard ConfigMap from `dashboard.json`)

**Interfaces:**
- Consumes: the metrics named in Tasks 1, 2, 3 and 6.

- [x] **Step 1: Prometheus.** Discover pods in `dfs` through the Kubernetes API (a ServiceAccount with a Role to get, list and watch pods), keeping pods annotated `prometheus.io/scrape: "true"`. Scrape every 2 s. Add that annotation to the five services.
- [x] **Step 2: Grafana.** Provision the data source and dashboard from ConfigMaps. Set `GF_DASHBOARDS_MIN_REFRESH_INTERVAL=2s`. The admin password comes from a Secret that `deploy.sh` generates.
- [x] **Step 3: Build the dashboard,** refreshing every 2 s:

| Panel | Query |
|---|---|
| Request rate | `sum by (service) (rate(http_requests_total[10s]))` |
| Error rate | `sum by (service) (rate(http_requests_total{status=~"5.."}[10s]))` |
| Response time (p95) | `histogram_quantile(0.95, sum by (le, service) (rate(http_request_duration_seconds_bucket[10s])))` |
| Nodes UP | `max(nodes_up)` |
| Chunks per node | `storage_chunks` |
| Repair tasks | `sum(replication_tasks_created_total)`, `sum(replication_tasks_completed_total)`, `max(replication_tasks_pending)` |

- [x] **Step 4: Verify.** Redeploy. All 17 pods are ready and every Prometheus target is UP. Open Grafana with `kubectl port-forward svc/grafana 3000:3000` and forwarded port 3000. Upload 200 MB with `curl` from the terminal, then scale storage to 2. Nodes UP falls to 2, the created and completed counters rise to the same value, and no panel says "No data". If the repair is too quick to see clearly, use a larger file.
- [x] **Step 5: Commit.** `feat: add prometheus and grafana`

---
Verification on 2 cores: 17 ready pods, 11 healthy targets, 6 panels checked via the Grafana datasource API (browser reached login only). A 200 MiB curl upload and scale-down showed 2 nodes, 136 repairs created and completed, 0 pending. All three storage pods restored.

### Task 9: CI/CD

**Files:**
- Create: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: `infra/deploy.sh`, `infra/smoke.py`, `tests/e2e`.

- [x] **Step 1: Write the workflow.** Runs on pull requests and on pushes to `main`. Permissions: `contents: write`, `packages: write`.

| Job | Does |
|---|---|
| `lint` | `ruff check .` |
| `unit` | matrix over 5 services, with a `postgres:16-alpine` service container |
| `integration` | Docker Compose up, `pytest tests/e2e`, logs printed on failure |
| `build` | matrix: build each image |
| `push` | `main` only: push `ghcr.io/<owner in lowercase>/dfs-<service>:<commit sha>` |
| `deploy` | `main` only: the steps below |
| `release` | `main` only: create tag `v0.1.<run number>` and push the images under that tag |

- [x] **Step 2: Write the deploy job.** Start Minikube in the runner. Pull each image with the job's token and `minikube image load` it, so the cluster needs no registry password. If an earlier `v0.1.*` tag exists, deploy and smoke test it first. Deploy the new commit and run `smoke.py`. If that fails, run `kubectl rollout undo` on the four Deployments and the `storage` StatefulSet, smoke test again to prove the rollback worked, and still fail the job so no release is tagged.
- [ ] **Step 3: Verify.** Push to `main`: every job is green and tag `v0.1.N` exists. Push a second time: the log shows the previous release being deployed first.
- [x] **Step 4: Prove the rollback.** On Minikube (4-core machine): `kubectl set image deployment/auth "*=ghcr.io/none/none:broken"`. The rollout stalls while the old pods keep serving. `kubectl rollout undo deployment/auth` restores it and `smoke.py` passes.
- [x] **Step 5: Commit.** `ci: add full pipeline with rollback`
Local verification: seven jobs parsed, shell steps syntax checked, Ruff passed. Two-core Minikube: unreachable loopback image, 2 auth replicas available during stall, undo and smoke passed. Hosted pushes, packages and tags not exercised.

---

### Task 10: Diagrams, README and rehearsal

**Files:**
- Create: `docs/services/<name>.md` for all 5 services
- Create: `docs/architecture.md`, `docs/collaboration.md`, `docs/deployment.md`, `docs/demo.md`, `README.md`

- [x] **Step 1: Write the 5 service documents.** Each has a Mermaid ERD matching `schema.sql`, the indexes and constraints, the data lifecycle (when rows are created, changed and deleted), a sequence diagram of the main flow, and the API table from this plan. Main flows: login and verify (Auth), upload (Metadata), register, heartbeat and store (Storage Node), failure detection (Node Registry), repair (Replication).
- [x] **Step 2: Write the 3 system diagrams.**
  - **Architecture:** the 5 services, with `node-down` shown as an event sent over REST. Compare with HDFS (NameNode, DataNodes, heartbeats, re-replication) and Ceph (replicas spread over nodes, self-healing), each with a link to its official documentation.
  - **Collaboration:** numbered messages for one upload with replication.
  - **Deployment:** pods, StatefulSets, volumes, Services, Prometheus and Grafana.
- [x] **Step 3: Write `README.md`.** What it is, how to run it with Compose and with Minikube, how to run the tests, and links to the documents.
- [x] **Step 4: Write `docs/demo.md`** from DESIGN section 9, with the exact commands and the expected result of each.
- [ ] **Step 5: Check the diagrams on GitHub.** All 13 render without errors.
- [ ] **Step 6: Rehearse.** Run `docs/demo.md` from a fresh `minikube delete`, twice, without fixing anything by hand in between. Record the second run as a backup in case the internet fails on the day.
- [ ] **Step 7: Tick every row of DESIGN section 12** against something you have seen working.
- [x] **Step 8: Commit.** `docs: add diagrams, readme and demo script`

Local checks: 13 Mermaid blocks parsed. Hosted rendering, clean-cluster rehearsals, recording and full rubric sign-off remain open.
