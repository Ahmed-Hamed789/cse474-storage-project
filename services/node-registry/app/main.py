from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from app import db, sweep
from app.common import ApiError, create_app, ok, require_internal
from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from prometheus_client import Gauge
from pydantic import BaseModel, Field


@asynccontextmanager
async def lifespan(app):
    db.start(Path(__file__).with_name("schema.sql").read_text())
    sweep.start()
    try:
        yield
    finally:
        sweep.stop()
        db.close()


app = create_app("node-registry", db.ready, lifespan)
router = APIRouter(prefix="/nodes", dependencies=[Depends(require_internal)])


def count_up():
    with db.conn() as conn:
        return conn.execute("SELECT count(*) FROM nodes WHERE status='UP'").fetchone()[
            "count"
        ]


Gauge("nodes_up", "Storage nodes currently UP").set_function(count_up)


class Registration(BaseModel):
    name: str = Field(min_length=1)
    base_url: str = Field(min_length=1)


class Heartbeat(BaseModel):
    used_bytes: int = Field(ge=0, le=2**63 - 1)


@router.post("/register")
def register(node: Registration):
    with db.conn() as conn:
        row = conn.execute(
            """INSERT INTO nodes (name, base_url) VALUES (%s, %s)
               ON CONFLICT (name) DO UPDATE
               SET base_url=excluded.base_url, last_seen=now(), status='UP'
               RETURNING id, name, status""",
            (node.name, node.base_url),
        ).fetchone()
    return ok(row)


@router.post("/{id}/heartbeat")
def heartbeat(id: int, body: Heartbeat):
    with db.conn() as conn:
        row = conn.execute(
            """UPDATE nodes SET used_bytes=%s, last_seen=now(), status='UP'
               WHERE id=%s RETURNING id, status""",
            (body.used_bytes, id),
        ).fetchone()
    if row is None:
        raise ApiError(404, "NODE_NOT_FOUND", "Unknown node")
    return ok(row)


@router.get("")
def list_nodes(status: Literal["UP", "DOWN"] | None = None):
    with db.conn() as conn:
        rows = conn.execute(
            "SELECT * FROM nodes WHERE status=COALESCE(%s, status) ORDER BY name",
            (status,),
        ).fetchall()
    return ok({"nodes": jsonable_encoder(rows)})


app.include_router(router)
