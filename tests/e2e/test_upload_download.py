import os
from collections import Counter

MB = 1048576


def test_three_chunks_on_three_nodes(user):
    body = os.urandom(3 * MB)
    f = user.upload("demo.bin", body)
    nodes = Counter(n for c in user.chunks(f["file_id"]) for n in c["replicas"])
    assert nodes == {"storage-0": 2, "storage-1": 2, "storage-2": 2}
    assert user.download(f["file_id"]) == body
