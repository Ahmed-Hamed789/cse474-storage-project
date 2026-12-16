import os
from dataclasses import dataclass
from typing import Annotated

import httpx
from app.common import ApiError, call_headers, request_id, require_internal
from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


@dataclass
class User:
    id: int
    role: str


def current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
    token: str = Header("", alias="X-Internal-Token"),
):
    if token:
        require_internal(token)
        return User(0, "admin")
    if credentials:
        try:
            r = httpx.get(
                os.environ["AUTH_URL"] + "/auth/verify",
                headers={
                    "Authorization": "Bearer " + credentials.credentials,
                    "X-Request-ID": request_id.get(),
                },
                timeout=5,
            )
            if r.status_code == 200:
                data = r.json()["data"]
                return User(data["user_id"], data["role"])
            if r.status_code != 401:
                r.raise_for_status()
        except httpx.HTTPError as exc:
            raise ApiError(503, "AUTH_UNAVAILABLE", "Cannot verify token") from exc
    raise ApiError(401, "UNAUTHORIZED", "Invalid access token")


def nodes():
    r = httpx.get(
        os.environ["REGISTRY_URL"] + "/nodes", headers=call_headers(), timeout=5
    )
    r.raise_for_status()
    return {n["name"]: n for n in r.json()["data"]["nodes"]}


def plan(chunk_id, size):
    r = httpx.post(
        os.environ["REPLICATION_URL"] + "/replication/plan",
        json={"chunk_id": chunk_id, "size": size},
        headers=call_headers(),
        timeout=5,
    )
    r.raise_for_status()
    return r.json()["data"]["target_nodes"]


def object_request(method, node, chunk_id, body=None, digest=None):
    headers = call_headers()
    if digest:
        headers["X-Chunk-SHA256"] = digest
    url = f"{node['base_url']}/objects/{chunk_id}"
    r = httpx.request(method, url, headers=headers, content=body, timeout=5)
    r.raise_for_status()
    return r.content
