import os
from contextlib import asynccontextmanager
from threading import Event, Thread

from app import chaos, heartbeat, store
from app.common import create_app, ok, require_internal
from fastapi import APIRouter, Depends, Header, Request, Response
from prometheus_client import Gauge

chunks = Gauge("storage_chunks", "Stored chunks", ["node"])
used = Gauge("storage_used_bytes", "Stored bytes", ["node"])


@asynccontextmanager
async def lifespan(app):
    store.initialize()
    node = os.environ["NODE_NAME"]
    chunks.labels(node).set_function(lambda: store.usage()[0])
    used.labels(node).set_function(lambda: store.usage()[1])
    stop = Event()
    worker = Thread(target=heartbeat.run, args=(stop,), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=5)


app = create_app("storage-node", store.usage, lifespan)
objects = APIRouter(
    prefix="/objects", dependencies=[Depends(require_internal), Depends(chaos.apply)]
)


async def raw(request: Request):
    return await request.body()


@objects.put("/{chunk_id}")
def put(
    chunk_id: int,
    body: bytes = Depends(raw),
    digest: str = Header(alias="X-Chunk-SHA256"),
):
    store.save(chunk_id, body, digest)
    return ok({"chunk_id": chunk_id, "size": len(body), "hash": digest})


@objects.get("/{chunk_id}")
def get(chunk_id: int):
    body, digest = store.read(chunk_id)
    return Response(
        body, media_type="application/octet-stream", headers={"X-Chunk-SHA256": digest}
    )


@objects.delete("/{chunk_id}")
def delete(chunk_id: int):
    return ok({"deleted": store.delete(chunk_id)})


app.include_router(objects)
app.include_router(chaos.router)
