"""Trips, Trip Members and Invitations with access control. Run with: pytest"""

import pytest

from travelpoll import create_app, store

from helpers import TRIP, make_trip, sign_in


@pytest.fixture
def client():
    store.reset()
    return create_app().test_client()


# Trips ------------------------------------------------------------------------

def test_create_trip_makes_the_user_organizer(client):
    niloy, _, _ = sign_in(client)
    res = niloy.post("/api/trips", json={**TRIP, "organizer_profile": {"dietary_restrictions": ["halal"]}})
    assert res.status_code == 201
    data = res.json["data"]
    assert data["created_by"] == niloy.user_id and data["my_role"] == "Organizer" and data["member_count"] == 1
    assert data["organizer"]["user_id"] == niloy.user_id and data["organizer"]["name"] == "Niloy Sheikh"
    assert data["organizer"]["dietary_restrictions"] == ["halal"]
    assert niloy.post("/api/trips", json={**TRIP, "end_date": "2027-03-01"}).status_code == 400
    assert niloy.post("/api/trips", json={**TRIP, "created_by": 9}).status_code == 400  # system-managed


def test_list_shows_only_my_trips_with_pagination(client):
    niloy, maya, _ = sign_in(client)
    for name, start in (("C", "2027-05-01"), ("A", "2027-01-01"), ("B", "2027-03-01")):
        niloy.post("/api/trips", json={**TRIP, "trip_name": name, "start_date": start, "end_date": start})
    maya.post("/api/trips", json={**TRIP, "trip_name": "Maya's"})
    page = niloy.get("/api/trips?sort_by=start_date&sort_order=asc&limit=2&offset=0").json
    assert [t["trip_name"] for t in page["data"]] == ["A", "B"]
    assert (page["limit"], page["offset"], page["total_count"]) == (2, 0, 3)
    assert maya.get("/api/trips").json["total_count"] == 1
    assert niloy.get("/api/trips?limit=500").status_code == 400
    assert niloy.get("/api/trips?colour=blue").json["errorCode"] == "UNSUPPORTED_QUERY_PARAMETER"


def test_trip_access_by_role(client):
    t = make_trip(client)
    url = f"/api/trips/{t['trip_id']}"
    assert t["maya"].get(url).json["data"]["my_role"] == "Participant"
    assert t["maya"].delete(url).status_code == 403
    assert t["sam"].delete(url).status_code == 404
    assert t["niloy"].put(url, json=TRIP).status_code == 405
    assert t["niloy"].delete(url).status_code == 204
    assert t["niloy"].get(url).status_code == 404
    assert t["maya"].get("/api/trips").json["total_count"] == 0


# Trip Members -----------------------------------------------------------------

def test_sensitive_fields_are_hidden_from_other_participants(client):
    t = make_trip(client)
    base = f"/api/trips/{t['trip_id']}/members"
    t["niloy"].patch(f"{base}/{t['child']}", json={"allergies": ["peanut"]})
    as_maya = t["maya"].get(f"{base}/{t['child']}").json["data"]
    assert "allergies" not in as_maya and "allergies" in as_maya["restricted_fields"]
    assert t["niloy"].get(f"{base}/{t['child']}").json["data"]["allergies"] == ["peanut"]
    assert "allergies" in t["maya"].get(f"{base}/{t['participant']}").json["data"]  # her own record
    listing = t["maya"].get(base).json
    assert listing["total_count"] == 3
    assert t["sam"].get(base).status_code == 404


def test_member_management_rules(client):
    t = make_trip(client)
    base = f"/api/trips/{t['trip_id']}/members"
    assert t["maya"].post(base, json={"name": "Kid"}).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["niloy"].post(base, json={"name": "Kid", "date_of_birth": "2099-01-01"}).status_code == 400

    # Maya edits her own preferences, not someone else's; roles are for the Organizer.
    assert t["maya"].patch(f"{base}/{t['participant']}", json={"allergies": ["shellfish"]}).status_code == 200
    assert t["maya"].patch(f"{base}/{t['organizer']}", json={"allergies": ["x"]}).json["errorCode"] == "NOT_OWN_PROFILE"
    assert t["maya"].patch(f"{base}/{t['child']}", json={"allergies": ["x"]}).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["maya"].patch(f"{base}/{t['participant']}", json={"role": "Organizer"}).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["niloy"].patch(f"{base}/{t['participant']}", json={"allergies": ["x"]}).json["errorCode"] == "NOT_OWN_PROFILE"
    assert t["niloy"].patch(f"{base}/{t['child']}", json={"role": "Participant"}).json["errorCode"] == "ROLE_NOT_APPLICABLE"
    assert t["niloy"].patch(f"{base}/{t['organizer']}", json={"name": "N"}).json["errorCode"] == "NAME_NOT_EDITABLE"

    # The last Organizer stays until someone else is promoted.
    assert t["niloy"].delete(f"{base}/{t['organizer']}").json["errorCode"] == "LAST_ORGANIZER"
    assert t["niloy"].patch(f"{base}/{t['organizer']}", json={"role": "Participant"}).json["errorCode"] == "LAST_ORGANIZER"
    assert t["maya"].delete(f"{base}/{t['child']}").status_code == 403
    assert t["niloy"].patch(f"{base}/{t['participant']}", json={"role": "Organizer"}).status_code == 200
    assert t["maya"].delete(f"{base}/{t['organizer']}").status_code == 204


# Invitations ------------------------------------------------------------------

def test_invitations_are_organizer_only(client):
    t = make_trip(client)
    base = f"/api/trips/{t['trip_id']}/invitations"
    assert t["maya"].post(base, json={"invitee_email": "lee@example.com"}).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["maya"].get(base).status_code == 403
    assert t["sam"].get(base).status_code == 404

    created = t["niloy"].post(base, json={"invitee_email": "Lee@Example.com"})
    assert created.status_code == 201 and "invitation_token" in created.json["data"]
    invitation_id = created.json["data"]["invitation_id"]
    assert "invitation_token" not in t["niloy"].get(f"{base}/{invitation_id}").json["data"]
    assert "invitation_token" not in t["niloy"].get(f"{base}?status=Pending").json["data"][0]
    assert t["maya"].get(f"{base}/{invitation_id}").status_code == 403
    assert t["niloy"].post(base, json={"invitee_email": "lee@example.com"}).json["errorCode"] == "DUPLICATE_INVITATION"
    assert t["niloy"].post(base, json={"invitee_email": t["maya"].email}).json["errorCode"] == "ALREADY_MEMBER"
    assert t["maya"].delete(f"{base}/{invitation_id}").status_code == 403
    assert t["niloy"].delete(f"{base}/{invitation_id}").status_code == 204
    assert t["niloy"].patch(f"{base}/{invitation_id}", json={}).status_code == 405


def test_acceptance_checks_token_and_signed_in_email(client):
    t = make_trip(client)
    base = f"/api/trips/{t['trip_id']}/invitations"
    invitation = t["niloy"].post(base, json={"invitee_email": "sam@example.com"}).json["data"]
    url = f"{base}/{invitation['invitation_id']}/acceptance"
    token = invitation["invitation_token"]

    assert t["sam"].post(url, json={"invitation_token": "wrong"}).json["errorCode"] == "INVALID_INVITATION_TOKEN"
    assert t["maya"].post(url, json={"invitation_token": token}).json["errorCode"] == "INVITEE_EMAIL_MISMATCH"
    ok = t["sam"].post(url, json={"invitation_token": token, "dietary_restrictions": ["vegan"]})
    assert ok.status_code == 201
    assert ok.json["data"]["trip_member"]["role"] == "Participant"
    assert ok.json["data"]["trip_member"]["user_id"] == t["sam"].user_id
    assert t["sam"].get(f"/api/trips/{t['trip_id']}").status_code == 200  # now a member
    assert t["sam"].post(url, json={"invitation_token": token}).json["errorCode"] == "INVITATION_NOT_PENDING"
