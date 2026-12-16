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


@pytest.fixture
def client(monkeypatch):
    url = os.getenv(
        "TEST_DATABASE_URL", "postgresql://postgres:test@localhost:5433/postgres"
    )
    monkeypatch.setenv("DATABASE_URL", url)
    with psycopg.connect(url) as connection:
        connection.execute("CREATE SCHEMA IF NOT EXISTS replication_test")
    monkeypatch.setenv(
        "DATABASE_URL",
        psycopg.conninfo.make_conninfo(url, options="-c search_path=replication_test"),
    )

    from app.main import app

    with TestClient(app) as client:
        client.headers["X-Internal-Token"] = os.environ["INTERNAL_TOKEN"]
        for _ in range(100):
            if client.get("/ready").status_code == 200:
                yield client
                return
            time.sleep(0.05)
        pytest.fail("Replication did not become ready")


@pytest.fixture
def registry_returns():
    import respx

    with respx.mock() as mock:

        def reply(names):
            nodes = [{"name": n, "base_url": "http://" + n} for n in names]
            mock.get("http://registry/nodes?status=UP").respond(
                json={"success": True, "data": {"nodes": nodes}}
            )

        yield reply
