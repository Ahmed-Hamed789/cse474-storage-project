from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated

import httpx
from app import clients, db, download, upload
from app.common import ApiError, create_app, ok
from fastapi import Depends, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field


@asynccontextmanager
async def lifespan(app):
    db.start(Path(__file__).with_name("schema.sql").read_text())
    try:
        yield
    finally:
        db.close()


app = create_app("metadata", db.ready, lifespan)
Actor = Annotated[clients.User, Depends(clients.current_user)]
FILES = """SELECT id AS file_id,filename,size,status,created_at FROM files
         WHERE (owner_id=%s OR %s)"""
CHUNKS = """SELECT c.id AS chunk_id,c.chunk_no,c.hash,c.size,
    ARRAY(SELECT node_id FROM chunk_locations WHERE chunk_id=c.id ORDER BY node_id) AS replicas
    FROM chunks c"""


def details(id, user):
    with db.conn() as conn:
        file = conn.execute(
            FILES + " AND id=%s", (user.id, user.role == "admin", id)
        ).fetchone()
        if not file:
            raise ApiError(404, "FILE_NOT_FOUND", "File missing")
        file["chunks"] = conn.execute(
            CHUNKS + " WHERE file_id=%s ORDER BY chunk_no", (id,)
        ).fetchall()
        return file


@app.post("/files", status_code=201)
def create(file: UploadFile, user: Actor):
    return upload.save(file, user.id)


@app.get("/files")
def listing(user: Actor):
    with db.conn() as conn:
        rows = conn.execute(
            FILES + " ORDER BY id DESC", (user.id, user.role == "admin")
        ).fetchall()
    return ok({"files": jsonable_encoder(rows)})


@app.get("/files/{id}")
def info(id: int, user: Actor):
    return ok(jsonable_encoder(details(id, user)))


@app.get("/files/{id}/download")
def fetch(id: int, user: Actor):
    return download.stream(details(id, user))


@app.delete("/files/{id}")
def remove(id: int, user: Actor):
    file = details(id, user)
    with suppress(httpx.HTTPError):
        nodes = clients.nodes()
        for chunk in file["chunks"]:
            for name in chunk["replicas"]:
                if name in nodes:
                    with suppress(httpx.HTTPError):
                        clients.object_request("DELETE", nodes[name], chunk["chunk_id"])
    with db.conn() as conn:
        conn.execute("DELETE FROM files WHERE id=%s", (id,))
    return ok({"file_id": id, "deleted": True})


def replica_info(conn, id, user):
    row = conn.execute(
        CHUNKS
        + """ JOIN files f ON f.id=c.file_id
        WHERE c.id=%s AND (f.owner_id=%s OR %s)""",
        (id, user.id, user.role == "admin"),
    ).fetchone()
    if not row:
        raise ApiError(404, "CHUNK_NOT_FOUND", "Chunk missing")
    row.pop("chunk_no")
    row["nodes"] = row.pop("replicas")
    return row


@app.get("/chunks/{id}/replicas")
def replicas(id: int, user: Actor):
    with db.conn() as conn:
        return ok(replica_info(conn, id, user))


class Locations(BaseModel):
    nodes: set[Annotated[str, Field(min_length=1)]] = Field(min_length=1)


@app.put("/chunks/{id}/replicas")
def replace(id: int, body: Locations, user: Actor):
    if user.role != "admin":
        raise ApiError(403, "FORBIDDEN", "Admin required")
    with db.conn() as conn:
        if not conn.execute(
            "SELECT id FROM chunks WHERE id=%s FOR UPDATE", (id,)
        ).fetchone():
            raise ApiError(404, "CHUNK_NOT_FOUND", "Chunk missing")
        conn.execute("DELETE FROM chunk_locations WHERE chunk_id=%s", (id,))
        for name in body.nodes:
            conn.execute(
                "INSERT INTO chunk_locations(chunk_id,node_id) VALUES(%s,%s)",
                (id, name),
            )
        return ok(replica_info(conn, id, user))
