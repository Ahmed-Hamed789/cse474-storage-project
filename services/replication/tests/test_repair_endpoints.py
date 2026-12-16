"""Contract checks for the internal repair API."""


def test_node_down_requires_internal_auth(client):
    response = client.post(
        "/replication/node-down",
        json={"node": "storage-1"},
        headers={"X-Internal-Token": ""},
    )
    assert response.status_code == 401


def test_tasks_endpoint_lists_tasks(client):
    response = client.get("/replication/tasks", params={"status": "PENDING"})
    assert response.status_code == 200
    assert isinstance(response.json()["data"]["tasks"], list)


def test_integrity_endpoint_requires_internal_auth(client):
    response = client.post("/integrity/check", headers={"X-Internal-Token": ""})
    assert response.status_code == 401
