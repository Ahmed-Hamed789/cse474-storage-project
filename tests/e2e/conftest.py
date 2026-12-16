import os
import secrets
import time
from pathlib import Path

import httpx
import pytest


def up_nodes():
    token = os.getenv("INTERNAL_TOKEN")
    if not token:
        token = dict(
            line.split("=", 1)
            for line in Path(".env").read_text().splitlines()
            if "=" in line
        )["INTERNAL_TOKEN"]
    r = httpx.get(
        "http://127.0.0.1:8003/nodes?status=UP", headers={"X-Internal-Token": token}
    )
    r.raise_for_status()
    return {node["name"] for node in r.json()["data"]["nodes"]}


def wait_until(check, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(1)
    pytest.fail("Condition timed out")


class User:
    def __init__(self, client):
        self.client = client

    def upload(self, name, body):
        r = self.client.post("/files", files={"file": (name, body)})
        assert r.status_code == 201, r.text
        return r.json()["data"]

    def chunks(self, id):
        return (
            self.client.get(f"/files/{id}").raise_for_status().json()["data"]["chunks"]
        )

    def download(self, id):
        return self.client.get(f"/files/{id}/download").raise_for_status().content


@pytest.fixture
def user():
    wait_until(lambda: len(up_nodes()) == 3, 30)
    r = httpx.post(
        "http://127.0.0.1:8001/auth/register",
        json={
            "name": "Test",
            "email": secrets.token_hex(10) + "@example.com",
            "password": secrets.token_hex(16),
        },
    )
    token = r.raise_for_status().json()["data"]["token"]
    with httpx.Client(
        base_url="http://127.0.0.1:8002",
        headers={"Authorization": "Bearer " + token},
        timeout=60,
    ) as client:
        yield User(client)
