from app.sweep import mark_down


def test_registering_twice_keeps_one_node(register, client):
    assert register("storage-0") == register("storage-0")


def test_heartbeat_revives_a_down_node(register, age, client):
    i = register("storage-0")
    age("storage-0", 60)
    mark_down(15)
    client.post(f"/nodes/{i}/heartbeat", json={"used_bytes": 5})
    assert [
        n["name"] for n in client.get("/nodes?status=UP").json()["data"]["nodes"]
    ] == ["storage-0"]


def test_internal_token_is_required(client):
    assert (
        client.get("/nodes", headers={"X-Internal-Token": "wrong"}).status_code == 401
    )


def test_list_and_metric_track_node_state(register, age, client):
    register("storage-1")
    register("storage-0")
    age("storage-1", 60)
    mark_down(15)
    nodes = client.get("/nodes").json()["data"]["nodes"]
    assert [n["name"] for n in nodes] == ["storage-0", "storage-1"]
    assert nodes[1]["status"] == "DOWN"
    assert nodes[1]["base_url"] == "http://storage-1:8000"
    assert nodes[1]["last_seen"]
    assert "nodes_up 1.0" in client.get("/metrics").text
    response = client.post(f"/nodes/{nodes[1]['id']}/heartbeat", json={"used_bytes": 5})
    assert response.json()["data"] == {"id": nodes[1]["id"], "status": "UP"}
    assert client.get("/nodes").json()["data"]["nodes"][1]["used_bytes"] == 5
    assert "nodes_up 2.0" in client.get("/metrics").text


def test_unknown_node(client):
    response = client.post("/nodes/99/heartbeat", json={"used_bytes": 0})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NODE_NOT_FOUND"
