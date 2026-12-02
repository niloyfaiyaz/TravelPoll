"""Expenses and Expense Splits with access control. Run with: pytest"""

import pytest

from travelpoll import create_app, store

from helpers import make_trip


@pytest.fixture
def client():
    store.reset()
    return create_app().test_client()


@pytest.fixture
def t(client):
    return make_trip(client)


def create_expense(user, t, **extra):
    body = {"trip_id": t["trip_id"], "description": "Dinner", "amount": 90, "paid_by": t["participant"], "date": "2027-03-11", "split_method": "Equal"}
    body.update(extra)
    return user.post("/api/expenses", json=body)


def amounts(expense):
    return [s["amount_owed"] for s in expense["splits"]]


def test_any_member_records_an_expense(client, t):
    res = create_expense(t["maya"], t, amount=100)
    assert res.status_code == 201
    assert amounts(res.json["data"]) == [33.34, 33.33, 33.33]
    assert create_expense(t["sam"], t).json["errorCode"] == "TRIP_NOT_FOUND"
    assert create_expense(t["maya"], t, paid_by=999).json["errorCode"] == "MEMBER_NOT_IN_TRIP"


def test_split_rules(client, t):
    custom = [{"trip_member_id": t["organizer"], "amount": 40}, {"trip_member_id": t["participant"], "amount": 40}, {"trip_member_id": t["child"], "amount": 10.5}]
    assert amounts(create_expense(t["niloy"], t, amount=90.5, split_method="Custom", custom_allocations=custom).json["data"]) == [40, 40, 10.5]
    assert create_expense(t["niloy"], t, amount=100, split_method="Custom", custom_allocations=custom).json["errorCode"] == "ALLOCATION_MISMATCH"
    assert amounts(create_expense(t["niloy"], t, amount=48.25, split_member_ids=[t["organizer"], t["participant"]]).json["data"]) == [24.13, 24.12]
    assert create_expense(t["niloy"], t, amount=0).status_code == 400


def test_listing_is_limited_to_my_trips(client, t):
    create_expense(t["niloy"], t, description="Taxi", amount=30, date="2027-03-10")
    create_expense(t["maya"], t, description="Museum", amount=45, date="2027-03-12")
    res = t["maya"].get(f"/api/expenses?trip_id={t['trip_id']}&sort_by=amount&sort_order=desc&limit=1").json
    assert [e["description"] for e in res["data"]] == ["Museum"] and res["total_count"] == 2
    assert t["maya"].get("/api/expenses?date_from=2027-03-11").json["total_count"] == 1
    assert t["sam"].get("/api/expenses").json["total_count"] == 0


def test_editing_and_deleting_are_organizer_only(client, t):
    expense = create_expense(t["maya"], t).json["data"]
    url = f"/api/expenses/{expense['expense_id']}"
    assert t["maya"].get(url).status_code == 200
    assert t["sam"].get(url).json["errorCode"] == "EXPENSE_NOT_FOUND"
    assert t["maya"].patch(url, json={"amount": 60}).json["errorCode"] == "ORGANIZER_ONLY"
    assert amounts(t["niloy"].patch(url, json={"amount": 60}).json["data"]) == [20, 20, 20]
    assert t["maya"].delete(url).json["errorCode"] == "ORGANIZER_ONLY"
    assert t["niloy"].put(url, json={}).status_code == 405
    assert t["niloy"].delete(url).status_code == 204


def test_only_the_owner_or_organizer_marks_a_split_paid(client, t):
    expense = create_expense(t["maya"], t).json["data"]
    base = f"/api/expenses/{expense['expense_id']}/splits"
    splits = {s["trip_member_id"]: s["expense_split_id"] for s in t["maya"].get(base).json["data"]}
    assert t["maya"].get(f"{base}/{splits[t['organizer']]}").status_code == 200  # any member can view

    # Maya pays her own share; she cannot mark Niloy's or the child's.
    assert t["maya"].patch(f"{base}/{splits[t['participant']]}", json={"payment_status": "Paid"}).json["data"]["payment_status"] == "Paid"
    assert t["maya"].patch(f"{base}/{splits[t['organizer']]}", json={"payment_status": "Paid"}).json["errorCode"] == "NOT_SPLIT_OWNER"
    assert t["maya"].patch(f"{base}/{splits[t['child']]}", json={"payment_status": "Paid"}).json["errorCode"] == "NOT_SPLIT_OWNER"
    assert t["niloy"].patch(f"{base}/{splits[t['child']]}", json={"payment_status": "Paid"}).status_code == 200
    assert t["sam"].get(base).status_code == 404

    url = f"/api/expenses/{expense['expense_id']}"
    assert t["niloy"].patch(url, json={"amount": 75}).json["errorCode"] == "PAYMENT_ACTIVITY_EXISTS"
    assert t["niloy"].delete(url).json["errorCode"] == "PAYMENT_ACTIVITY_EXISTS"
    assert t["niloy"].post(base, json={}).status_code == 405
    assert t["niloy"].delete(f"{base}/{splits[t['child']]}").status_code == 405
    assert t["niloy"].patch(f"{base}/{splits[t['child']]}", json={"amount_owed": 1}).status_code == 400
