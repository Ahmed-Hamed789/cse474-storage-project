import json
import os
import threading
import uuid
from datetime import UTC, datetime

import httpx
from app import common, db


def mark_down(timeout_seconds: int) -> list[str]:
    with db.conn() as conn:
        rows = conn.execute(
            """UPDATE nodes SET status='DOWN'
               WHERE status='UP' AND last_seen < now() - make_interval(secs => %s)
               RETURNING name""",
            (timeout_seconds,),
        ).fetchall()
    return [row["name"] for row in rows]


def notify(name: str) -> bool:
    url = os.environ["REPLICATION_URL"].rstrip("/") + "/replication/node-down"
    # The worker has no incoming request. Use one ID across all retries.
    token = common.request_id.set(str(uuid.uuid4()))
    try:
        for _ in range(3):
            try:
                response = httpx.post(
                    url, json={"node": name}, headers=common.call_headers(), timeout=5
                )
                if response.is_success:
                    return True
            except httpx.RequestError:
                continue
        return False
    finally:
        common.request_id.reset(token)


def log_error(message):
    print(
        json.dumps(
            {
                "time": datetime.now(UTC).isoformat(),
                "level": "ERROR",
                "service": "node-registry",
                "message": message,
            }
        ),
        flush=True,
    )


def run(interval, timeout):
    while not stopped.wait(interval):
        try:
            for name in mark_down(timeout):
                if not notify(name):
                    log_error(f"Failed to notify Replication about {name}")
        except Exception as exc:  # noqa: BLE001 - keep the daemon alive after a failed sweep.
            log_error(f"Sweep failed ({type(exc).__name__})")


def start() -> None:
    global stopped, worker
    interval = int(os.getenv("SWEEP_INTERVAL_SECONDS", "5"))
    timeout = int(os.getenv("NODE_TIMEOUT_SECONDS", "15"))
    stopped = threading.Event()
    worker = threading.Thread(target=run, args=(interval, timeout), daemon=True)
    worker.start()


def stop():
    stopped.set()
    worker.join()
