import os
import uuid

import httpx
from app import store
from app.common import call_headers, request_id


def beat(node_id: int | None) -> int | None:
    url = os.environ["REGISTRY_URL"] + "/nodes"
    request_id.set(str(uuid.uuid4()))
    try:
        with httpx.Client(timeout=5, headers=call_headers()) as client:
            if node_id is not None:
                r = client.post(
                    f"{url}/{node_id}/heartbeat", json={"used_bytes": store.usage()[1]}
                )
                if r.status_code != 404:
                    r.raise_for_status()
                    return node_id
            r = client.post(
                url + "/register",
                json={
                    "name": os.environ["NODE_NAME"],
                    "base_url": os.environ["BASE_URL"],
                },
            )
            r.raise_for_status()
            return r.json()["data"]["id"]
    except httpx.HTTPError:
        return None


def run(stop):
    node_id = None
    while not stop.is_set():
        node_id = beat(node_id)
        stop.wait(5)
