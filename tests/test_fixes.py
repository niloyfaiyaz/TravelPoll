"""Regression tests for bugs found in code review. Run with: pytest"""

import pytest

from travelpoll import create_app, store

from helpers import add_option, make_trip


@pytest.fixture
def client():
    store.reset()
    return create_app().test_client()


@pytest.fixture
def t(client):
    return make_trip(client)


def draft_poll(t, option_ids, **extra):
    body = {"trip_id": t["trip_id"], "poll_title": "Stay", "decision_category": "Accommodation", "trip_option_ids": option_ids, **extra}
    return t["niloy"].post("/api/polls", json=body).json["data"]["poll_id"]


def test_refused_poll_update_saves_nothing(client, t):
    a = add_option(t["niloy"], t, name="A").json["data"]["option_id"]
    b = add_option(t["niloy"], t, name="B").json["data"]["option_id"]
    poll_id = draft_poll(t, [a, b])
    res = t["niloy"].patch(f"/api/polls/{poll_id}", json={"poll_title": "CHANGED", "trip_option_ids": [a], "status": "Open"})
    assert res.json["errorCode"] == "NOT_ENOUGH_OPTIONS"
    poll = t["niloy"].get(f"/api/polls/{poll_id}").json["data"]
    assert poll["poll_title"] == "Stay" and poll["trip_option_ids"] == [a, b] and poll["status"] == "Draft"


def test_rejoining_member_cannot_vote_twice(client, t):
    a = add_option(t["niloy"], t, name="A").json["data"]["option_id"]
    b = add_option(t["niloy"], t, name="B").json["data"]["option_id"]
    poll_id = draft_poll(t, [a, b])
    t["niloy"].patch(f"/api/polls/{poll_id}", json={"status": "Open"})
    assert t["maya"].post(f"/api/polls/{poll_id}/votes", json={"selected_trip_option_ids": [a]}).status_code == 201

    # Maya is removed (her vote stops counting) and invited back.
    t["niloy"].delete(f"/api/trips/{t['trip_id']}/members/{t['participant']}")
    invitation = t["niloy"].post(f"/api/trips/{t['trip_id']}/invitations", json={"invitee_email": t["maya"].email}).json["data"]
    t["maya"].post(f"/api/trips/{t['trip_id']}/invitations/{invitation['invitation_id']}/acceptance", json={"invitation_token": invitation["invitation_token"]})
    assert t["maya"].post(f"/api/polls/{poll_id}/votes", json={"selected_trip_option_ids": [b]}).status_code == 201
    assert t["maya"].post(f"/api/polls/{poll_id}/votes", json={"selected_trip_option_ids": [b]}).json["errorCode"] == "DUPLICATE_VOTE"

    result = t["niloy"].patch(f"/api/polls/{poll_id}", json={"status": "Closed"}).json["data"]["final_result"]
    assert result["total_votes"] == 1 and result["winning_option_ids"] == [b]


def test_deleting_a_confirmed_option_frees_the_decision(client, t):
    a = add_option(t["niloy"], t, name="A").json["data"]["option_id"]
    b = add_option(t["niloy"], t, name="B").json["data"]["option_id"]
    poll_id = draft_poll(t, [a, b])
    t["niloy"].patch(f"/api/polls/{poll_id}", json={"status": "Open"})
    t["maya"].post(f"/api/polls/{poll_id}/votes", json={"selected_trip_option_ids": [a]})
    t["niloy"].post(f"/api/polls/{poll_id}/votes", json={"selected_trip_option_ids": [b]})
    t["niloy"].patch(f"/api/polls/{poll_id}", json={"status": "Closed"})  # a tie
    assert t["niloy"].patch(f"/api/tripoptions/{a}", json={"status": "Confirmed"}).status_code == 200
    assert t["niloy"].delete(f"/api/tripoptions/{a}").status_code == 204
    assert t["niloy"].patch(f"/api/tripoptions/{b}", json={"status": "Confirmed"}).status_code == 200


def test_expense_still_editable_after_a_member_leaves(client, t):
    expense = t["maya"].post("/api/expenses", json={
        "trip_id": t["trip_id"], "description": "Dinner", "amount": 90, "paid_by": t["participant"], "date": "2027-03-11", "split_method": "Equal",
    }).json["data"]
    t["niloy"].delete(f"/api/trips/{t['trip_id']}/members/{t['child']}")
    res = t["niloy"].patch(f"/api/expenses/{expense['expense_id']}", json={"amount": 60})
    assert res.status_code == 200
    assert [s["amount_owed"] for s in res.json["data"]["splits"]] == [30, 30]


def test_non_ascii_digits_in_ids_are_a_400(client, t):
    assert t["niloy"].get("/api/trips/%C2%B2").status_code == 400
    assert t["niloy"].get("/api/polls?trip_id=%C2%B2").status_code == 400


def test_infinity_and_nan_are_rejected(client, t):
    for bad in ("Infinity", "NaN", "-Infinity"):
        body = f'{{"trip_id": {t["trip_id"]}, "description": "x", "amount": {bad}, "paid_by": {t["organizer"]}, "date": "2027-03-11", "split_method": "Equal"}}'
        res = client.post("/api/expenses", data=body, content_type="application/json", headers={"Authorization": f"Bearer {t['niloy'].token}"})
        assert res.status_code == 400, bad
        option = f'{{"trip_id": {t["trip_id"]}, "option_type": "Activity", "name": "x", "cost": {bad}}}'
        res = client.post("/api/tripoptions", data=option, content_type="application/json", headers={"Authorization": f"Bearer {t['niloy'].token}"})
        assert res.status_code == 400, bad
