import os
import secrets
import time

import psycopg
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    url = os.getenv(
        "TEST_DATABASE_URL", "postgresql://postgres:test@localhost:5433/postgres"
    )
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("INTERNAL_TOKEN", secrets.token_hex(32))
    with psycopg.connect(url) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")

    from app.main import app

    with TestClient(app) as client:
        for _ in range(100):
            if client.get("/ready").status_code == 200:
                yield client
                return
            time.sleep(0.05)
        pytest.fail("Auth did not become ready")
