from hashlib import sha256
from urllib.parse import quote

import httpx
from app import clients
from app.common import ApiError
from fastapi.responses import StreamingResponse


def stream(file):
    if file["status"] != "AVAILABLE":
        raise ApiError(409, "FILE_NOT_AVAILABLE", "File is not available")
    try:
        nodes = clients.nodes()
    except httpx.HTTPError as exc:
        raise ApiError(503, "STORAGE_UNAVAILABLE", "Registry unavailable") from exc
    failed = set()

    def read(chunk):
        candidates = [n for n in chunk["replicas"] if n in nodes]
        for name in sorted(
            candidates, key=lambda n: (n in failed, nodes[n]["status"] != "UP")
        ):
            try:
                body = clients.object_request("GET", nodes[name], chunk["chunk_id"])
                if sha256(body).hexdigest() == chunk["hash"]:
                    return body
            except httpx.HTTPError:
                pass
            failed.add(name)
        raise ApiError(503, "CHUNK_UNAVAILABLE", "No valid copy")

    chunks = iter(file["chunks"])
    first = read(next(chunks))

    def parts():
        yield first
        for chunk in chunks:
            yield read(chunk)

    return StreamingResponse(
        parts(),
        media_type="application/octet-stream",
        headers={
            "Content-Length": str(file["size"]),
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(file["filename"], safe=""),
        },
    )
