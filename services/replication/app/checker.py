"""Find missing or corrupted replicas and enqueue repair work."""

import hashlib

import httpx
from app import clients, db
from prometheus_client import Counter

tasks_created = Counter("replication_tasks_created_total", "Repair tasks created")


def factor():
    with db.conn() as conn:
        return conn.execute(
            "SELECT default_factor FROM replication_policies WHERE id=1"
        ).fetchone()["default_factor"]


def chunks():
    for file in clients.files():
        if file["status"] == "AVAILABLE":
            yield from clients.file_details(file["file_id"])["chunks"]


def enqueue(chunk_id, source):
    with db.conn() as conn:
        row = conn.execute(
            "INSERT INTO replication_tasks(chunk_id,source_node) VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING id",
            (chunk_id, source),
        ).fetchone()
    if row:
        tasks_created.inc()
    return int(bool(row))


def enqueue_missing(exclude=None):
    nodes = clients.up_nodes()
    nodes.pop(exclude, None)
    target = factor()
    count = 0
    for chunk in chunks():
        live = sorted(set(chunk["replicas"]) & nodes.keys())
        if len(live) < target and live:
            count += enqueue(chunk["chunk_id"], live[0])
    return count


def check(deep=False):
    nodes = clients.up_nodes()
    target = factor()
    result = {
        "chunks_checked": 0,
        "under_replicated": 0,
        "corrupted": 0,
        "tasks_created": 0,
    }
    for chunk in chunks():
        result["chunks_checked"] += 1
        live = sorted(set(chunk["replicas"]) & nodes.keys())
        bad, good = [], []
        if deep:
            for node in live:
                try:
                    data = clients.object_request("GET", nodes[node], chunk["chunk_id"])
                    (
                        good
                        if hashlib.sha256(data).hexdigest() == chunk["hash"]
                        else bad
                    ).append(node)
                except httpx.HTTPStatusError as exc:
                    try:
                        code = exc.response.json().get("error", {}).get("code")
                    except ValueError:
                        code = None
                    if code in ("OBJECT_NOT_FOUND", "CHUNK_CORRUPTED"):
                        bad.append(node)
                except httpx.RequestError:
                    pass
            result["corrupted"] += len(bad)
            if good and bad:
                locations = [n for n in chunk["replicas"] if n not in bad]
                clients.replace_locations(chunk["chunk_id"], locations)
                live = [n for n in live if n not in bad]
        if len(live) < target:
            result["under_replicated"] += 1
            if live:
                result["tasks_created"] += enqueue(chunk["chunk_id"], live[0])
    return result
