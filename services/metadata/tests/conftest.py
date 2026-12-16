import os
import secrets
import time

import psycopg
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("REGISTRY_URL", "http://registry")
    monkeypatch.setenv("INTERNAL_TOKEN", secrets.token_hex(32))


from hashlib import sha256

import httpx
import respx


class Cluster:
    def __init__(self):
        self.nodes = {f"storage-{i}": {} for i in range(3)}
        self.failed = set()

    def fail(self, node):
        self.failed.add(node)

    def wipe(self, node):
        self.nodes[node].clear()

    def damage(self, node):
        for key in self.nodes[node]:
            self.nodes[node][key] = b"bad"

    def object(self, request):
        node = request.url.host
        if node in self.failed:
            return httpx.Response(503)
        key = request.url.path
        disk = self.nodes[node]
        if request.method == "PUT":
            assert (
                request.headers["X-Chunk-SHA256"] == sha256(request.content).hexdigest()
            )
            disk[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            disk.pop(key, None)
            return httpx.Response(200)
        return (
            httpx.Response(200, content=disk[key])
            if key in disk
            else httpx.Response(404)
        )


@pytest.fixture
def cluster(monkeypatch):
    for name in ("AUTH", "REGISTRY", "REPLICATION"):
        monkeypatch.setenv(name + "_URL", "http://" + name.lower())
    monkeypatch.setenv("INTERNAL_TOKEN", secrets.token_hex())
    world = Cluster()
    with respx.mock(assert_all_called=False) as mock:
        for i in (1, 2):
            mock.get(
                "http://auth/auth/verify", headers={"Authorization": f"Bearer {i}"}
            ).respond(json={"success": True, "data": {"user_id": i, "role": "user"}})
        nodes = [
            {"name": n, "base_url": "http://" + n, "status": "UP"} for n in world.nodes
        ]
        mock.get("http://registry/nodes").respond(
            json={"success": True, "data": {"nodes": nodes}}
        )
        mock.post("http://replication/replication/plan").respond(
            json={"success": True, "data": {"target_nodes": ["storage-0", "storage-1"]}}
        )
        mock.route(url__regex=r"http://storage-\d/objects/\d+").mock(
            side_effect=world.object
        )
        yield world


@pytest.fixture
def client(cluster, monkeypatch):
    from app.main import app

    url = os.getenv(
        "TEST_DATABASE_URL", "postgresql://postgres:test@localhost:5433/postgres"
    )
    schema = "metadata_" + secrets.token_hex(6)
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(f"CREATE SCHEMA {schema}")
        monkeypatch.setenv(
            "DATABASE_URL",
            psycopg.conninfo.make_conninfo(url, options="-c search_path=" + schema),
        )
        try:
            with TestClient(app) as c:
                for _ in range(100):
                    if c.get("/ready").is_success:
                        yield c
                        return
                    time.sleep(0.05)
                pytest.fail("Database unavailable")
        finally:
            db.execute(f"DROP SCHEMA {schema} CASCADE")


class Api:
    def __init__(self, client, headers):
        self.client = client
        self.headers = headers

    def get(self, path):
        return self.client.get(path, headers=self.headers)

    def put(self, path, json):
        return self.client.put(path, headers=self.headers, json=json)

    def upload_raw(self, name, body):
        return self.client.post(
            "/files", headers=self.headers, files={"file": (name, body)}
        )

    def upload(self, name, body):
        r = self.upload_raw(name, body)
        assert r.status_code == 201, r.text
        return r.json()["data"]

    def download(self, i):
        return self.get(f"/files/{i}/download")

    def files(self):
        return self.get("/files").json()["data"]["files"]

    def chunks(self, i):
        return self.get(f"/files/{i}").json()["data"]["chunks"]

    def chunks_of(self, i):
        return self.get(f"/chunks/{i}/replicas").json()["data"]


@pytest.fixture
def api(client):
    return Api(client, {"Authorization": "Bearer 1"})


@pytest.fixture
def other_api(client):
    return Api(client, {"Authorization": "Bearer 2"})


@pytest.fixture
def internal(client):
    return Api(client, {"X-Internal-Token": os.environ["INTERNAL_TOKEN"]})
