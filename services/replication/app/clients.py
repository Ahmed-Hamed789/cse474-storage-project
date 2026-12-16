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
