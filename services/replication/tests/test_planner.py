from collections import Counter

from app.planner import choose_nodes

N = ["storage-0", "storage-1", "storage-2"]


def test_three_chunks_spread_two_per_node():
    assert Counter(n for c in (7, 8, 9) for n in choose_nodes(c, N, 2)) == {
        n: 2 for n in N
    }


def test_copies_are_on_different_nodes():
    assert all(len(set(choose_nodes(c, N, 2))) == 2 for c in range(30))


def test_input_order_does_not_matter():
    assert choose_nodes(5, N, 2) == choose_nodes(5, N[::-1], 2)


def test_fewer_nodes_than_copies():
    assert (
        choose_nodes(5, ["storage-1"], 2) == ["storage-1"]
        and choose_nodes(5, [], 2) == []
    )


def test_no_nodes_is_503(client, registry_returns):
    registry_returns([])
    r = client.post("/replication/plan", json={"chunk_id": 1, "size": 10})
    assert r.status_code == 503 and r.json()["error"]["code"] == "NO_HEALTHY_NODES"


def test_plan(client, registry_returns):
    registry_returns(N)
    r = client.post("/replication/plan", json={"chunk_id": 1, "size": 10})
    assert r.json()["data"] == {"chunk_id": 1, "target_nodes": N[1:]}
