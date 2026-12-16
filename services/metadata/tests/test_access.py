def test_other_users_get_404(api, other_api, cluster):
    i = api.upload("f", b"x")["file_id"]
    assert other_api.get(f"/files/{i}").status_code == 404 and other_api.files() == []


def test_replica_update_is_internal_and_never_empty(api, internal, cluster):
    c = api.chunks(api.upload("f", b"x")["file_id"])[0]["chunk_id"]
    assert (
        api.put(f"/chunks/{c}/replicas", json={"nodes": ["storage-2"]}).status_code
        == 403
    )
    assert internal.put(f"/chunks/{c}/replicas", json={"nodes": []}).status_code == 422
    assert (
        internal.put(f"/chunks/{c}/replicas", json={"nodes": ["storage-2"]}).status_code
        == 200
    )
    assert api.chunks_of(c)["nodes"] == ["storage-2"]
