import httpx
import respx
from app import heartbeat


@respx.mock
def test_unknown_node_registers_again():
    reg = respx.post(url__regex=".*/nodes/register").respond(
        json={"success": True, "data": {"id": 4}}
    )
    respx.post(url__regex=r".*/nodes/\d+/heartbeat").respond(404)
    assert heartbeat.beat(node_id=9) == 4 and reg.called


@respx.mock
def test_offline():
    respx.post("http://registry/nodes/register").mock(
        side_effect=httpx.ConnectError("offline")
    )
    assert heartbeat.beat(None) is None
