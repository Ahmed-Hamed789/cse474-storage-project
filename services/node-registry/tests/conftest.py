import os
import secrets
import time

import psycopg
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("REPLICATION_URL", "http://replication")
    monkeypatch.setenv("INTERNAL_TOKEN", secrets.token_hex(32))


@pytest.fixture
def client(monkeypatch):
    url = os.getenv(
        "TEST_DATABASE_URL", "postgresql://postgres:test@localhost:5433/postgres"
    )
    monkeypatch.setenv("DATABASE_URL", url)
    with psycopg.connect(url) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")

    from app.main import app

    with TestClient(app) as client:
        client.headers["X-Internal-Token"] = os.environ["INTERNAL_TOKEN"]
        for _ in range(100):
            if client.get("/ready").status_code == 200:
                yield client
                return
            time.sleep(0.05)
        pytest.fail("Registry did not become ready")


@pytest.fixture
def register(client):
    def create(name):
        body = {"name": name, "base_url": f"http://{name}:8000"}
        data = client.post("/nodes/register", json=body).json()["data"]
        assert data == {"id": data["id"], "name": name, "status": "UP"}
        return data["id"]

    return create


@pytest.fixture
def age(client):
    from app import db

    def move_back(name, seconds):
        with db.conn() as conn:
            conn.execute(
                "UPDATE nodes SET last_seen=last_seen-make_interval(secs => %s) WHERE name=%s",
                (seconds, name),
            )

    return move_back
