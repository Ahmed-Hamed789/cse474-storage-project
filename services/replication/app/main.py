import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from app import checker, clients, db, planner, worker
from app.common import ApiError, create_app, ok, request_id, require_internal
from fastapi import Depends
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field


@asynccontextmanager
async def lifespan(app):
    factor = int(os.getenv("REPLICATION_FACTOR", "2"))
    schema = Path(__file__).with_name("schema.sql").read_text()
    db.start(schema.format(factor=factor))
    stop = threading.Event()

    def loop():
        request_id.set(str(uuid.uuid4()))
        if not db.applied.wait(30):
            return
        next_check = 0.0
        while not stop.is_set():
            try:
                if time.monotonic() >= next_check:
                    checker.check(False)
                    next_check = time.monotonic() + 60
                if not worker.run_once():
                    stop.wait(2)
            except Exception:  # noqa: BLE001 - isolate background task failures
                stop.wait(2)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=8)
        db.close()


app = create_app("replication", db.ready, lifespan)


class Chunk(BaseModel):
    chunk_id: int
    size: int = Field(gt=0)


@app.post("/replication/plan", dependencies=[Depends(require_internal)])
def plan(chunk: Chunk):
    nodes = clients.up_nodes()
    if not nodes:
        raise ApiError(503, "NO_HEALTHY_NODES", "No nodes are UP")
    with db.conn() as conn:
        policy = conn.execute(
            "SELECT default_factor FROM replication_policies WHERE id=1"
        ).fetchone()
    targets = planner.choose_nodes(
        chunk.chunk_id, list(nodes), policy["default_factor"]
    )
    return ok({"chunk_id": chunk.chunk_id, "target_nodes": targets})


class NodeDown(BaseModel):
    node: str = Field(min_length=1)


@app.post("/replication/node-down", dependencies=[Depends(require_internal)])
def node_down(body: NodeDown):
    return ok({"node": body.node, "tasks_created": checker.enqueue_missing(body.node)})


@app.get("/replication/tasks", dependencies=[Depends(require_internal)])
def tasks(status: str | None = None):
    with db.conn() as conn:
        rows = conn.execute(
            "SELECT * FROM replication_tasks WHERE (%s::text IS NULL OR status=%s) ORDER BY id DESC LIMIT 500",
            (status, status),
        ).fetchall()
    return ok({"tasks": jsonable_encoder(rows)})


@app.post("/integrity/check", dependencies=[Depends(require_internal)])
def integrity():
    return ok(checker.check(True))
