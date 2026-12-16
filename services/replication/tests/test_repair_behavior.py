import hashlib

import pytest
from app import checker, clients, db, worker


def test_missing_replica_enqueues_and_repairs(client, monkeypatch):
    data = b"synthetic chunk"
    digest = hashlib.sha256(data).hexdigest()
    locations = ["storage-0", "storage-1"]
    writes = []
    monkeypatch.setattr(
        clients,
        "up_nodes",
        lambda: {"storage-0": "http://storage-0", "storage-2": "http://storage-2"},
    )
    monkeypatch.setattr(
        clients, "files", lambda: [{"file_id": 1, "status": "AVAILABLE"}]
    )
    monkeypatch.setattr(
        clients,
        "file_details",
        lambda _: {
            "chunks": [{"chunk_id": 99901, "replicas": locations[:], "hash": digest}]
        },
    )
    monkeypatch.setattr(
        clients, "chunk_locations", lambda _: {"nodes": locations[:], "hash": digest}
    )
    monkeypatch.setattr(
        clients,
        "replace_locations",
        lambda _, nodes: locations.__setitem__(slice(None), nodes),
    )

    def request(method, node, chunk_id, body=None, digest=None):
        if method == "PUT":
            writes.append((node, body))
        return data

    monkeypatch.setattr(clients, "object_request", request)
    with db.conn() as conn:
        conn.execute("DELETE FROM replication_tasks WHERE chunk_id=99901")
    assert checker.enqueue_missing("storage-1") == 1
    assert checker.enqueue_missing("storage-1") == 0
    assert worker.run_once()
    assert sorted(locations) == ["storage-0", "storage-2"]
    assert writes == [("http://storage-2", data)]


def test_deep_check_does_not_erase_last_copies(client, monkeypatch):
    digest = hashlib.sha256(b"correct").hexdigest()
    locations = ["storage-0", "storage-1"]
    monkeypatch.setattr(clients, "up_nodes", lambda: {n: n for n in locations})
    monkeypatch.setattr(
        clients, "files", lambda: [{"file_id": 1, "status": "AVAILABLE"}]
    )
    monkeypatch.setattr(
        clients,
        "file_details",
        lambda _: {
            "chunks": [{"chunk_id": 99902, "replicas": locations[:], "hash": digest}]
        },
    )
    monkeypatch.setattr(clients, "object_request", lambda *args: b"damaged")
    monkeypatch.setattr(
        clients,
        "replace_locations",
        lambda *_: pytest.fail("must retain the last locations"),
    )
    assert checker.check(True)["corrupted"] == 2
    assert locations == ["storage-0", "storage-1"]


def test_failed_copy_retries_five_times_without_losing_locations(client, monkeypatch):
    data = b"valid chunk"
    digest = hashlib.sha256(data).hexdigest()
    locations = ["storage-0", "storage-1"]
    monkeypatch.setattr(
        clients, "up_nodes", lambda: {"storage-0": "s0", "storage-2": "s2"}
    )
    monkeypatch.setattr(
        clients, "files", lambda: [{"file_id": 1, "status": "AVAILABLE"}]
    )
    monkeypatch.setattr(
        clients,
        "file_details",
        lambda _: {
            "chunks": [{"chunk_id": 99903, "replicas": locations[:], "hash": digest}]
        },
    )
    monkeypatch.setattr(
        clients, "chunk_locations", lambda _: {"nodes": locations[:], "hash": digest}
    )

    def request(method, *args):
        if method == "PUT":
            raise RuntimeError("injected write failure")
        return data

    monkeypatch.setattr(clients, "object_request", request)
    with db.conn() as conn:
        conn.execute("DELETE FROM replication_tasks WHERE chunk_id=99903")
    assert checker.enqueue_missing("storage-1") == 1
    for _ in range(5):
        assert not worker.run_once()
    with db.conn() as conn:
        row = conn.execute(
            "SELECT status, attempts FROM replication_tasks WHERE chunk_id=99903"
        ).fetchone()
    assert (row["status"], row["attempts"]) == ("FAILED", 5)
    assert locations == ["storage-0", "storage-1"]


def test_restored_nodes_complete_without_copy(client, monkeypatch):
    locations = ["storage-0", "storage-1"]
    monkeypatch.setattr(
        clients, "up_nodes", lambda: {"storage-0": "s0", "storage-1": "s1"}
    )
    monkeypatch.setattr(clients, "chunk_locations", lambda _: {"nodes": locations[:]})
    monkeypatch.setattr(
        clients, "object_request", lambda *args: pytest.fail("should not copy")
    )
    with db.conn() as conn:
        conn.execute("DELETE FROM replication_tasks WHERE chunk_id=99904")
        conn.execute(
            "INSERT INTO replication_tasks(chunk_id, source_node) VALUES(99904,'storage-0')"
        )
    assert worker.run_once()
    with db.conn() as conn:
        row = conn.execute(
            "SELECT status FROM replication_tasks WHERE chunk_id=99904"
        ).fetchone()
    assert row["status"] == "DONE"


def test_deleted_chunk_finishes_task(client, monkeypatch):
    import httpx

    request = httpx.Request("GET", "http://metadata/chunks/99905/replicas")
    response = httpx.Response(404, request=request)

    def missing(_):
        raise httpx.HTTPStatusError("missing", request=request, response=response)

    monkeypatch.setattr(clients, "chunk_locations", missing)
    with db.conn() as conn:
        conn.execute("DELETE FROM replication_tasks WHERE chunk_id=99905")
        conn.execute(
            "INSERT INTO replication_tasks(chunk_id, source_node) VALUES(99905,'storage-0')"
        )
    assert worker.run_once()
    with db.conn() as conn:
        row = conn.execute(
            "SELECT status FROM replication_tasks WHERE chunk_id=99905"
        ).fetchone()
    assert row["status"] == "DONE"


def test_chaos_response_is_not_corruption(client, monkeypatch):
    import httpx

    digest = hashlib.sha256(b"correct").hexdigest()
    monkeypatch.setattr(
        clients, "up_nodes", lambda: {"storage-0": "s0", "storage-1": "s1"}
    )
    monkeypatch.setattr(
        clients, "files", lambda: [{"file_id": 1, "status": "AVAILABLE"}]
    )
    monkeypatch.setattr(
        clients,
        "file_details",
        lambda _: {
            "chunks": [
                {
                    "chunk_id": 99906,
                    "replicas": ["storage-0", "storage-1"],
                    "hash": digest,
                }
            ]
        },
    )

    def request(method, base, chunk):
        if base == "s0":
            return b"correct"
        req = httpx.Request("GET", "http://s1/objects/99906")
        resp = httpx.Response(503, json={"error": {"code": "CHAOS_ERROR"}}, request=req)
        raise httpx.HTTPStatusError("chaos", request=req, response=resp)

    monkeypatch.setattr(clients, "object_request", request)
    monkeypatch.setattr(
        clients, "replace_locations", lambda *_: pytest.fail("chaos is not corruption")
    )
    assert checker.check(True)["corrupted"] == 0
