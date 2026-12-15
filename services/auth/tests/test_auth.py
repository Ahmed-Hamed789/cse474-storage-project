import pytest
from app import security

ALI = {"name": "Ali", "email": "a@mail.com", "password": "Strong123"}


def test_register_then_verify(client):
    d = client.post("/auth/register", json=ALI).json()["data"]
    v = client.get("/auth/verify", headers={"Authorization": f"Bearer {d['token']}"})
    assert v.json()["data"] == {"user_id": d["user_id"], "role": "user"}


def test_email_is_unique_ignoring_case(client):
    client.post("/auth/register", json=ALI)
    r = client.post("/auth/register", json={**ALI, "email": "A@MAIL.COM"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EMAIL_TAKEN"


@pytest.mark.parametrize("pw", ["short", "x" * 73, "ع" * 40])
def test_bad_password_length_is_422(client, pw):
    assert (
        client.post("/auth/register", json={**ALI, "password": pw}).status_code == 422
    )


def test_wrong_password_and_unknown_email_look_the_same(client):
    client.post("/auth/register", json=ALI)
    a = client.post(
        "/auth/login", json={"email": ALI["email"], "password": "Wrong1234"}
    )
    b = client.post(
        "/auth/login", json={"email": "no@mail.com", "password": "Wrong1234"}
    )
    assert a.status_code == b.status_code == 401
    assert a.json()["error"] == b.json()["error"]


def test_refresh_token_works_once(client):
    client.post("/auth/register", json=ALI)
    t = client.post("/auth/login", json=ALI).json()["data"]["refresh_token"]
    assert client.post("/auth/refresh", json={"refresh_token": t}).status_code == 200
    assert client.post("/auth/refresh", json={"refresh_token": t}).status_code == 401


def test_expired_token_is_401(client):
    old = security.make_token(user_id=1, role="user", ttl_seconds=-1)
    assert (
        client.get(
            "/auth/verify", headers={"Authorization": f"Bearer {old}"}
        ).status_code
        == 401
    )
