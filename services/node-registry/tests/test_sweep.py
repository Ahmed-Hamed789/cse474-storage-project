from concurrent.futures import ThreadPoolExecutor

import respx
from app.sweep import mark_down, notify


def test_only_silent_nodes_go_down(register, age):
    register("storage-0")
    register("storage-1")
    age("storage-1", 16)
    assert mark_down(15) == ["storage-1"]


def test_two_sweepers_report_a_failure_once(register, age):
    register("storage-0")
    age("storage-0", 16)
    with ThreadPoolExecutor(2) as ex:
        results = list(ex.map(mark_down, [15, 15]))
    assert sorted(map(len, results)) == [0, 1]


@respx.mock
def test_notify_tries_three_times():
    route = respx.post(url__regex=".*/replication/node-down").respond(500)
    assert notify("storage-1") is False and route.call_count == 3


@respx.mock
def test_notify_sends_authenticated_alert():
    import os

    route = respx.post(
        "http://replication/replication/node-down", json={"node": "storage-1"}
    ).respond(200)
    assert notify("storage-1") is True
    assert route.call_count == 1
    headers = route.calls.last.request.headers
    assert headers["X-Internal-Token"] == os.environ["INTERNAL_TOKEN"]
    assert headers["X-Request-ID"]
