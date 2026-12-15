from unittest.mock import Mock


def test_health_envelope(client):
    r = client.get("/health", headers={"X-Request-ID": "abc"})
    assert r.status_code == 200
    assert r.json()["success"] is True
    assert r.json()["meta"] == {"service": "auth", "request_id": "abc"}


def test_unknown_route_uses_error_envelope(client):
    r = client.get("/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert r.json()["meta"]["request_id"]


def test_ready_is_503_when_database_is_down(client, monkeypatch):
    monkeypatch.setattr("app.db.conn", Mock(side_effect=RuntimeError))
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["error"]["code"] == "NOT_READY"


def test_metrics_count_requests(client):
    client.get("/health")
    assert "http_requests_total" in client.get("/metrics").text
