import os
from urllib.parse import quote

import pytest

MB = 1048576


@pytest.mark.parametrize("size,chunks", [(1, 1), (MB, 1), (MB + 1, 2), (3 * MB, 3)])
def test_round_trip_sizes(api, cluster, size, chunks):
    body = os.urandom(size)
    d = api.upload("f.bin", body)
    assert (d["chunks"], d["replication_factor"], d["status"]) == (
        chunks,
        2,
        "AVAILABLE",
    )
    assert api.download(d["file_id"]).content == body


@pytest.mark.parametrize("name", ["تقرير.pdf", 'a"b.txt', "a\r\nX-Evil: 1.txt"])
def test_file_names_survive(api, cluster, name):
    r = api.download(api.upload(name, b"x")["file_id"])
    assert r.status_code == 200 and "X-Evil" not in r.headers
    assert quote(name, safe="") in r.headers["Content-Disposition"]


def test_empty_file_is_rejected(api, cluster):
    assert api.upload_raw("f", b"").json()["error"]["code"] == "EMPTY_FILE"


def test_upload_survives_one_dead_node(api, cluster):
    cluster.fail("storage-0")
    d = api.upload("f", os.urandom(3 * MB))
    assert d["status"] == "AVAILABLE" and d["replication_factor"] == 1


def test_upload_fails_when_no_node_accepts(api, cluster):
    for n in cluster.nodes:
        cluster.fail(n)
    assert api.upload_raw("f", b"x").json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    assert api.files()[0]["status"] == "FAILED"
