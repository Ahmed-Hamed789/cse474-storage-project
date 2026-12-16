import os
import secrets
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NODE_NAME", "storage-0")
    monkeypatch.setenv("BASE_URL", "http://storage-0:8000")
    monkeypatch.setenv("REGISTRY_URL", "http://registry")
    monkeypatch.setenv("INTERNAL_TOKEN", secrets.token_hex())
    from app import store

    store.initialize()
    return tmp_path


@pytest.fixture
def client(monkeypatch):
    from app.main import app, heartbeat

    monkeypatch.setattr(heartbeat, "beat", lambda node_id: 1)
    with TestClient(app) as c:
        c.headers["X-Internal-Token"] = os.environ["INTERNAL_TOKEN"]
        yield c


@pytest.fixture
def put(client):
    def send(id, body):
        digest = sha256(body).hexdigest()
        r = client.put(
            f"/objects/{id}", content=body, headers={"X-Chunk-SHA256": digest}
        )
        assert r.json()["data"] == {"chunk_id": id, "size": len(body), "hash": digest}

    return send
