import os

import pytest

MB = 1048576


@pytest.mark.parametrize("fault", ["fail", "wipe", "damage"])
def test_download_uses_the_other_copy(api, cluster, fault):
    body = os.urandom(3 * MB)
    i = api.upload("f", body)["file_id"]
    getattr(cluster, fault)("storage-1")
    assert api.download(i).content == body


def test_no_copy_left_is_a_clean_503(api, cluster):
    i = api.upload("f", b"x")["file_id"]
    for n in cluster.nodes:
        cluster.wipe(n)
    assert api.download(i).json()["error"]["code"] == "CHUNK_UNAVAILABLE"
