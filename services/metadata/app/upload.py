import os
from hashlib import sha256

import httpx
from app import clients, db
from app.common import ApiError, ok


def save_chunk(file_id, number, body, nodes):
    digest = sha256(body).hexdigest()
    with db.conn() as conn:
        chunk_id = conn.execute(
            """INSERT INTO chunks(file_id,chunk_no,hash,size)
        VALUES(%s,%s,%s,%s) RETURNING id""",
            (file_id, number, digest, len(body)),
        ).fetchone()["id"]
    copies = 0
    for name in clients.plan(chunk_id, len(body)):
        if name not in nodes:
            continue
        try:
            clients.object_request("PUT", nodes[name], chunk_id, body, digest)
        except httpx.HTTPError:
            continue
        with db.conn() as conn:
            conn.execute(
                "INSERT INTO chunk_locations(chunk_id,node_id) VALUES(%s,%s)",
                (chunk_id, name),
            )
        copies += 1
    if not copies:
        raise httpx.HTTPError("No copy stored")
    return copies


def save(file, owner):
    size = int(os.getenv("CHUNK_SIZE", "1048576"))
    body = file.file.read(size)
    if not body:
        raise ApiError(400, "EMPTY_FILE", "File is empty")
    # Reverse the multipart filename escapes used by browsers and HTTPX.
    name = file.filename.replace("%22", '"').replace("%0D", "\r").replace("%0A", "\n")
    with db.conn() as conn:
        file_id = conn.execute(
            "INSERT INTO files(owner_id,filename) VALUES(%s,%s) RETURNING id",
            (owner, name),
        ).fetchone()["id"]
    count = total = 0
    try:
        nodes = clients.nodes()
        factor = len(nodes)
        while body:
            factor = min(factor, save_chunk(file_id, count, body, nodes))
            total += len(body)
            count += 1
            body = file.file.read(size)
    except httpx.HTTPError as exc:
        with db.conn() as conn:
            conn.execute("UPDATE files SET status='FAILED' WHERE id=%s", (file_id,))
        raise ApiError(503, "STORAGE_UNAVAILABLE", "Could not store file") from exc
    with db.conn() as conn:
        conn.execute(
            "UPDATE files SET status='AVAILABLE',size=%s WHERE id=%s", (total, file_id)
        )
    return ok(
        {
            "file_id": file_id,
            "chunks": count,
            "replication_factor": factor,
            "status": "AVAILABLE",
        },
        201,
    )
