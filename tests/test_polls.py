"""Trip Options, Polls and Votes with access control. Run with: pytest"""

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


def open_poll(t, **extra):
    a = add_option(t["niloy"], t, name="Hotel A").json["data"]["option_id"]
    b = add_option(t["maya"], t, name="Hotel B").json["data"]["option_id"]
    body = {"trip_id": t["trip_id"], "poll_title": "Where to stay?", "decision_category": "Accommodation", "trip_option_ids": [a, b]}
    body.update(extra)
    poll = t["niloy"].post("/api/polls", json=body)
    assert poll.status_code == 201, poll.json
    poll_id = poll.json["data"]["poll_id"]
    assert t["niloy"].patch(f"/api/polls/{poll_id}", json={"status": "Open"}).status_code == 200
    return a, b, poll_id


def vote(user, poll_id, options):
    return user.post(f"/api/polls/{poll_id}/votes", json={"selected_trip_option_ids": options})


# Trip Options -------------------------------------------------------------------

def test_any_member_proposes_and_added_by_is_the_signed_in_member(client, t):
    res = add_option(t["maya"], t, location={"address": "Asakusa", "latitude": 35.71, "longitude": 139.79})
    assert res.status_code == 201
    assert res.json["data"]["added_by"] == t["participant"] and res.json["data"]["status"] == "Proposed"
    assert add_option(t["sam"], t).json["errorCode"] == "TRIP_NOT_FOUND"
    assert add_option(t["maya"], t, added_by=1).status_code == 400  # system-managed
    assert add_option(t["maya"], t, location={"latitude": 200}).status_code == 400


def test_option_listing_is_limited_to_my_trips(client, t):
    add_option(t["niloy"], t, name="Pricey", cost=500)
    add_option(t["niloy"], t, name="Cheap", cost=80)
    res = t["maya"].get(f"/api/tripoptions?trip_id={t['trip_id']}&sort_by=cost&sort_order=asc&limit=1").json
    assert [o["name"] for o in res["data"]] == ["Cheap"] and res["total_count"] == 2
    assert t["sam"].get("/api/tripoptions").json["total_count"] == 0


def test_option_edit_and_delete_permissions(client, t):
    mine = add_option(t["maya"], t, name="Maya's").json["data"]["option_id"]
    theirs = add_option(t["niloy"], t, name="Niloy's").json["data"]["option_id"]
    assert t["maya"].patch(f"/api/tripoptions/{mine}", json={"cost": 150}).status_code == 200
    assert t["maya"].patch(f"/api/tripoptions/{theirs}", json={"cost": 1}).json["errorCode"] == "NOT_OPTION_OWNER"
    assert t["niloy"].patch(f"/api/tripoptions/{mine}", json={"cost": 140}).status_code == 200
    assert t["maya"].delete(f"/api/tripoptions/{mine}").json["errorCode"] == "ORGANIZER_ONLY"
    assert t["sam"].get(f"/api/tripoptions/{mine}").json["errorCode"] == "TRIP_OPTION_NOT_FOUND"
    assert t["niloy"].delete(f"/api/tripoptions/{mine}").status_code == 204


# Polls ------------------------------------------------------------------------

def test_poll_management_is_organizer_only(client, t):
    a = add_option(t["niloy"], t).json["data"]["option_id"]
    body = {"trip_id": t["trip_id"], "poll_title": "Stay", "decision_category": "Accommodation", "trip_option_ids": [a]}
    assert t["maya"].post("/api/polls", json=body).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["sam"].post("/api/polls", json=body).json["errorCode"] == "TRIP_NOT_FOUND"
    draft = t["niloy"].post("/api/polls", json=body).json["data"]
    assert draft["created_by"] == t["organizer"] and draft["status"] == "Draft"
    url = f"/api/polls/{draft['poll_id']}"
    assert t["maya"].patch(url, json={"status": "Open"}).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["maya"].delete(url).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["sam"].get(url).json["errorCode"] == "POLL_NOT_FOUND"
    assert t["niloy"].patch(url, json={"status": "Open"}).json["errorCode"] == "NOT_ENOUGH_OPTIONS"
    assert t["niloy"].put(url, json={}).status_code == 405
    assert t["niloy"].delete(url).status_code == 204


def test_full_decision_with_confirmation(client, t):
    a, b, poll_id = open_poll(t)
    assert t["maya"].get(f"/api/polls?trip_id={t['trip_id']}&status=Open").json["total_count"] == 1
    assert t["sam"].get("/api/polls").json["total_count"] == 0
    assert vote(t["maya"], poll_id, [a]).status_code == 201
    assert vote(t["niloy"], poll_id, [a]).status_code == 201
    assert vote(t["sam"], poll_id, [a]).json["errorCode"] == "POLL_NOT_FOUND"

    # Live counts: the Organizer sees them; Participants wait for the close (default rule).
    assert t["niloy"].get(f"/api/polls/{poll_id}").json["data"]["live_results"]["total_votes"] == 2
    as_maya = t["maya"].get(f"/api/polls/{poll_id}").json["data"]
    assert "live_results" not in as_maya and as_maya["my_vote_id"] is not None

    assert t["maya"].patch(f"/api/polls/{poll_id}", json={"status": "Closed"}).status_code == 403
    result = t["niloy"].patch(f"/api/polls/{poll_id}", json={"status": "Closed"}).json["data"]["final_result"]
    assert result["winning_option_ids"] == [a] and result["is_tie"] is False
    assert t["maya"].get(f"/api/polls/{poll_id}").json["data"]["final_result"]["total_votes"] == 2

    assert t["maya"].patch(f"/api/tripoptions/{a}", json={"status": "Confirmed"}).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["niloy"].patch(f"/api/tripoptions/{b}", json={"status": "Confirmed"}).json["errorCode"] == "NOT_A_POLL_WINNER"
    assert t["niloy"].patch(f"/api/tripoptions/{a}", json={"status": "Confirmed"}).json["data"]["status"] == "Confirmed"
    # Only the Organizer may change a Confirmed option, even the member who proposed it.
    assert t["niloy"].patch(f"/api/tripoptions/{a}", json={"cost": 250}).json["data"]["status"] == "Proposed"


def test_tie_resolution(client, t):
    a, b, poll_id = open_poll(t)
    vote(t["maya"], poll_id, [a])
    vote(t["niloy"], poll_id, [b])
    result = t["niloy"].patch(f"/api/polls/{poll_id}", json={"status": "Closed"}).json["data"]["final_result"]
    assert result["is_tie"] is True
    assert t["niloy"].patch(f"/api/tripoptions/{b}", json={"status": "Confirmed"}).status_code == 200
    assert t["niloy"].patch(f"/api/tripoptions/{a}", json={"status": "Confirmed"}).json["errorCode"] == "DECISION_ALREADY_MADE"


# Votes ------------------------------------------------------------------------

def test_votes_are_private_and_only_the_voter_changes_them(client, t):
    a, b, poll_id = open_poll(t)
    maya_vote = vote(t["maya"], poll_id, [a]).json["data"]
    niloy_vote = vote(t["niloy"], poll_id, [b]).json["data"]
    assert maya_vote["trip_member_id"] == t["participant"]
    assert vote(t["maya"], poll_id, [b]).json["errorCode"] == "DUPLICATE_VOTE"
    assert vote(t["maya"], poll_id, [a, b]).json["errorCode"] == "DUPLICATE_VOTE"

    base = f"/api/polls/{poll_id}/votes"
    assert t["maya"].get(base).json["total_count"] == 1  # only her own
    assert t["niloy"].get(base).json["total_count"] == 2  # the Organizer sees all
    assert t["maya"].get(f"{base}/{niloy_vote['vote_id']}").json["errorCode"] == "VOTE_NOT_FOUND"
    assert t["niloy"].get(f"{base}/{maya_vote['vote_id']}").status_code == 200
    assert t["niloy"].patch(f"{base}/{maya_vote['vote_id']}", json={"selected_trip_option_ids": [b]}).json["errorCode"] == "NOT_OWN_VOTE"
    assert t["maya"].patch(f"{base}/{maya_vote['vote_id']}", json={"selected_trip_option_ids": [b]}).json["data"]["selected_trip_option_ids"] == [b]
    assert t["maya"].delete(f"{base}/{maya_vote['vote_id']}").status_code == 405

    t["niloy"].patch(f"/api/polls/{poll_id}", json={"status": "Closed"})
    assert t["maya"].patch(f"{base}/{maya_vote['vote_id']}", json={"selected_trip_option_ids": [a]}).json["errorCode"] == "POLL_NOT_OPEN"


def test_voting_method_and_visibility_always(client, t):
    a, b, poll_id = open_poll(t, result_visibility_rule="Always")
    assert vote(t["maya"], poll_id, [a, b]).json["errorCode"] == "VOTING_METHOD_VIOLATION"
    vote(t["maya"], poll_id, [a])
    assert t["maya"].get(f"/api/polls/{poll_id}").json["data"]["live_results"]["total_votes"] == 1
