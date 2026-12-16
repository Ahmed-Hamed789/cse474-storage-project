import time


def test_errors_hit_objects_but_not_health(client, put):
    put(1, b"x")
    client.post("/chaos/error-rate", json={"rate": 1})
    assert client.get("/objects/1").json()["error"]["code"] == "CHAOS_ERROR"
    assert all(
        client.get(p).status_code == 200 for p in ["/health", "/ready", "/metrics"]
    )
    client.delete("/chaos")
    assert client.get("/objects/1").status_code == 200


def test_latency_delays_objects(client, put):
    put(1, b"x")
    client.post("/chaos/latency", json={"ms": 300})
    start = time.monotonic()
    client.get("/objects/1")
    assert time.monotonic() - start >= 0.3
