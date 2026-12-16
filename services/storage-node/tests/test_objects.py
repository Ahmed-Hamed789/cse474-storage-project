from hashlib import sha256


def damage(data_dir, id):
    (data_dir / str(id)).write_bytes(b"bad")


def test_round_trip(client, put):
    put(21, b"hello")
    r = client.get("/objects/21")
    assert (
        r.content == b"hello"
        and r.headers["X-Chunk-SHA256"] == sha256(b"hello").hexdigest()
    )


def test_wrong_hash_stores_nothing(client):
    r = client.put("/objects/1", content=b"x", headers={"X-Chunk-SHA256": "0" * 64})
    assert r.status_code == 400 and client.get("/objects/1").status_code == 404


def test_put_replaces_a_damaged_copy(client, put, data_dir):
    put(1, b"good")
    damage(data_dir, 1)
    assert client.get("/objects/1").json()["error"]["code"] == "CHUNK_CORRUPTED"
    put(1, b"good")
    assert client.get("/objects/1").content == b"good"


def test_delete_twice_is_fine(client, put):
    put(1, b"x")
    assert [client.delete("/objects/1").status_code for _ in range(2)] == [200, 200]


def test_usage(client, put):
    put(1, b"abc")
    metrics = client.get("/metrics").text
    assert 'storage_chunks{node="storage-0"} 1.0' in metrics
    assert 'storage_used_bytes{node="storage-0"} 3.0' in metrics
    for expected in [True, False]:
        assert client.delete("/objects/1").json()["data"]["deleted"] is expected


def test_private(client):
    del client.headers["X-Internal-Token"]
    assert client.get("/objects/1").status_code == 401
    assert client.delete("/chaos").status_code == 401
