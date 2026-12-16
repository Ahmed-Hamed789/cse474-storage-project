"""Claim and execute repair tasks using database row locks."""

import hashlib

import httpx
from app import checker, clients, db, planner
from prometheus_client import Counter, Gauge

completed = Counter("replication_tasks_completed_total", "Repair tasks completed")
pending = Gauge("replication_tasks_pending", "Pending repair tasks")


def run_once():
    with db.conn() as conn:
        task = conn.execute(
            "SELECT * FROM replication_tasks WHERE status='PENDING' ORDER BY attempts,id LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if not task:
            return False
        try:
            try:
                chunk = clients.chunk_locations(task["chunk_id"])
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 404:
                    raise
                chunk = None
            if chunk:
                nodes = clients.up_nodes()
                live = sorted(set(chunk["nodes"]) & nodes.keys())
                if len(live) < checker.factor():
                    candidates = sorted(set(nodes) - set(chunk["nodes"]))
                    targets = planner.choose_nodes(task["chunk_id"], candidates, 1)
                    if not live or not targets:
                        raise RuntimeError("No source or target available")
                    body = None
                    for source in live:
                        try:
                            data = clients.object_request(
                                "GET", nodes[source], task["chunk_id"]
                            )
                            if hashlib.sha256(data).hexdigest() == chunk["hash"]:
                                body = data
                                break
                        except httpx.HTTPError:
                            continue
                    if body is None:
                        raise RuntimeError("No readable source")
                    target = targets[0]
                    clients.object_request(
                        "PUT", nodes[target], task["chunk_id"], body, chunk["hash"]
                    )
                    clients.replace_locations(task["chunk_id"], live + [target])
            conn.execute(
                "UPDATE replication_tasks SET status='DONE' WHERE id=%s", (task["id"],)
            )
            completed.inc()
        except Exception:  # noqa: BLE001 - isolate background task failures
            conn.execute(
                "UPDATE replication_tasks SET attempts=attempts+1, status=CASE WHEN attempts+1>=5 THEN 'FAILED' ELSE 'PENDING' END WHERE id=%s",
                (task["id"],),
            )
            return False
        return True
