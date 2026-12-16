import os

import httpx
from app.common import ApiError, call_headers


def up_nodes() -> dict[str, str]:
    try:
        r = httpx.get(
            os.environ["REGISTRY_URL"] + "/nodes",
            params={"status": "UP"},
            headers=call_headers(),
            timeout=5,
        )
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise ApiError(503, "NO_HEALTHY_NODES", "Registry unavailable") from exc
    return {n["name"]: n["base_url"] for n in r.json()["data"]["nodes"]}


def metadata(method, path, **kwargs):
    response = httpx.request(
        method,
        os.environ["METADATA_URL"] + path,
        headers=call_headers(),
        timeout=5,
        **kwargs,
    )
    response.raise_for_status()
    return response.json()["data"]


def files():
    return metadata("GET", "/files")["files"]


def file_details(file_id):
    return metadata("GET", f"/files/{file_id}")


def chunk_locations(chunk_id):
    return metadata("GET", f"/chunks/{chunk_id}/replicas")


def replace_locations(chunk_id, nodes):
    return metadata("PUT", f"/chunks/{chunk_id}/replicas", json={"nodes": nodes})


def object_request(method, base_url, chunk_id, body=None, digest=None):
    headers = call_headers()
    if digest:
        headers["X-Chunk-SHA256"] = digest
    response = httpx.request(
        method,
        f"{base_url}/objects/{chunk_id}",
        headers=headers,
        content=body,
        timeout=5,
    )
    response.raise_for_status()
    return response.content
