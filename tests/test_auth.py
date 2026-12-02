"""Authentication URLs and the general access rules. Run with: pytest"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from travelpoll import config, create_app, store

from helpers import TRIP, User, make_trip


@pytest.fixture
def client():
    store.reset()
    return create_app().test_client()


def test_sign_in_creates_then_recognises_the_user(client):
    first = client.post("/api/sessions", json={"id_token": "dev:alex@example.com:Alex Kim"})
    assert first.status_code == 201
    data = first.json["data"]
    assert data["token_type"] == "Bearer" and data["is_new_user"] is True
    assert data["user"]["first_name"] == "Alex" and data["user"]["email"] == "alex@example.com"
    assert "external_identity_id" not in data["user"]

    again = client.post("/api/sessions", json={"id_token": "dev:alex@example.com"}).json["data"]
    assert again["is_new_user"] is False
    assert again["user"]["user_id"] == data["user"]["user_id"]
    assert again["session_token"] != data["session_token"]  # each sign-in gets its own session


def test_sign_in_failures(client):
    bad = client.post("/api/sessions", json={"id_token": "not-a-real-token"})
    assert bad.status_code == 401 and bad.json["errorCode"] == "INVALID_IDENTITY_TOKEN"
    assert client.post("/api/sessions", json={}).status_code == 400


def test_protected_urls_need_a_valid_session(client):
    missing = client.get("/api/trips")
    assert missing.status_code == 401 and missing.json["errorCode"] == "MISSING_TOKEN"
    wrong = client.get("/api/trips", headers={"Authorization": "Bearer made-up"})
    assert wrong.status_code == 401 and wrong.json["errorCode"] == "INVALID_TOKEN"
    for method, url in (("POST", "/api/trips"), ("GET", "/api/polls"), ("GET", "/api/expenses"), ("GET", "/api/tripoptions")):
        assert client.open(url, method=method).status_code == 401
    assert client.get("/api/health").status_code == 200  # public
    # A mistyped URL is reported as such, not as a sign-in problem.
    assert client.get("/api/tripz").json["errorCode"] == "ROUTE_NOT_FOUND"


def test_log_out_ends_only_that_session(client):
    phone = User(client, "niloy@example.com", "Niloy Sheikh")
    laptop = User(client, "niloy@example.com", "Niloy Sheikh")
    assert phone.delete("/api/sessions/current").status_code == 204
    assert phone.get("/api/trips").json["errorCode"] == "INVALID_TOKEN"
    assert laptop.get("/api/trips").status_code == 200
    assert client.delete("/api/sessions/current").status_code == 401


def test_session_token_is_a_signed_jwt(client):
    user = User(client, "niloy@example.com", "Niloy Sheikh")
    claims = jwt.decode(user.token, config.JWT_SECRET, algorithms=["HS256"], issuer=config.JWT_ISSUER)
    assert claims["sub"] == str(user.user_id) and {"jti", "iat", "exp"} <= claims.keys()

    # A token signed with another key, or edited to claim another User, is refused.
    forged = jwt.encode({**claims, "sub": "999"}, "someone-elses-key", algorithm="HS256")
    assert client.get("/api/trips", headers={"Authorization": f"Bearer {forged}"}).json["errorCode"] == "INVALID_TOKEN"
    header, payload, signature = user.token.split(".")
    tampered = jwt.encode({**claims, "sub": "999"}, "x", algorithm="HS256").split(".")[1]
    swapped = f"{header}.{tampered}.{signature}"
    assert client.get("/api/trips", headers={"Authorization": f"Bearer {swapped}"}).json["errorCode"] == "INVALID_TOKEN"


def test_expired_session_is_rejected(client):
    user = User(client, "niloy@example.com", "Niloy Sheikh")
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    expired = jwt.encode(
        {"sub": str(user.user_id), "jti": "old", "iat": past - timedelta(hours=24), "exp": past, "iss": config.JWT_ISSUER},
        config.JWT_SECRET, algorithm="HS256",
    )
    res = client.get("/api/trips", headers={"Authorization": f"Bearer {expired}"})
    assert res.status_code == 401 and res.json["errorCode"] == "TOKEN_EXPIRED"


def test_delete_sessions_without_current_also_logs_out(client):
    user = User(client, "niloy@example.com", "Niloy Sheikh")
    assert user.delete("/api/sessions").status_code == 204
    assert user.get("/api/trips").json["errorCode"] == "INVALID_TOKEN"


def test_non_members_get_404_and_participants_get_403(client):
    t = make_trip(client)
    trip_url = f"/api/trips/{t['trip_id']}"
    assert t["sam"].get(trip_url).json["errorCode"] == "TRIP_NOT_FOUND"
    assert t["sam"].get("/api/trips").json["total_count"] == 0
    denied = t["maya"].patch(trip_url, json={"description": "x"})
    assert denied.status_code == 403 and denied.json["errorCode"] == "ORGANIZER_ONLY"
    assert t["niloy"].patch(trip_url, json={"description": "x"}).status_code == 200


def test_removed_member_loses_access_but_stays_signed_in(client):
    t = make_trip(client)
    assert t["niloy"].delete(f"/api/trips/{t['trip_id']}/members/{t['participant']}").status_code == 204
    assert t["maya"].get(f"/api/trips/{t['trip_id']}").status_code == 404
    assert t["maya"].get("/api/trips").status_code == 200  # session still valid
    assert t["maya"].post("/api/trips", json=TRIP).status_code == 201
