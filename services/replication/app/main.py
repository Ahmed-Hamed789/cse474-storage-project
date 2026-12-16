import os
from contextlib import asynccontextmanager
from pathlib import Path

from app import clients, db, planner
from app.common import ApiError, create_app, ok, require_internal
from fastapi import Depends
from pydantic import BaseModel, Field


@asynccontextmanager
async def lifespan(app):
    factor = int(os.getenv("REPLICATION_FACTOR", "2"))
    schema = Path(__file__).with_name("schema.sql").read_text()
    db.start(schema.format(factor=factor))
    try:
        yield
    finally:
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
