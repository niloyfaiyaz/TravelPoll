"""Expense resource and Expense Split sub resource (P6A section 5.5).

Amounts are dollars in requests and responses, and integer cents internally, so splits always
add up to the Expense exactly with no floating-point rounding errors.
"""

from flask import Blueprint, g, request

from .. import store
from ..auth import is_organizer, require_organizer, trip_access
from ..errors import bad_request, conflict, forbidden, not_found, unprocessable
from ..responses import (
    cents_to_dollars,
    check_only_params,
    filter_choice,
    filter_date,
    filter_id,
    no_content,
    paginate,
    parse_id,
    parse_list_query,
    send,
)
from ..validation import date_string, is_number, get_json_body, id_list, money, obj, one_of, positive_int, text, to_cents, validate

expenses_bp = Blueprint("expenses", __name__)


# Split calculation ----------------------------------------------------------------

def calculate_splits(amount_cents, method, member_ids=None, custom=None):
    """
    Equal: divides the amount among the members; leftover cents go one each to the first
    members listed ($100.00 / 3 = 33.34 + 33.33 + 33.33).
    Custom: checks that the given amounts add up exactly to the Expense amount.
    Returns a list of (trip_member_id, amount_owed_cents).
    """
    if method == "Equal":
        base, remainder = divmod(amount_cents, len(member_ids))
        return [(member_id, base + (1 if i < remainder else 0)) for i, member_id in enumerate(member_ids)]
    total = sum(cents for _, cents in custom)
    if total != amount_cents:
        raise unprocessable(
            "ALLOCATION_MISMATCH",
            "Custom allocations must add up exactly to the Expense amount.",
            {"amount": cents_to_dollars(amount_cents), "allocated": cents_to_dollars(total), "difference": cents_to_dollars(amount_cents - total)},
        )
    return custom


def _allocation(value):
    """[{"trip_member_id": 2, "amount": 40.5}, ...] -> [(2, 4050), ...]"""
    if not isinstance(value, list) or not value:
        raise ValueError("must be a non-empty list of {trip_member_id, amount}")
    result = []
    for item in value:
        entry = obj({"trip_member_id": positive_int, "amount": _non_negative_money}, required=("trip_member_id", "amount"))(item)
        result.append((entry["trip_member_id"], entry["amount"]))
    if len({member_id for member_id, _ in result}) != len(result):
        raise ValueError("must list each Trip Member once")
    return result


def _non_negative_money(value):
    if not is_number(value) or value < 0:
        raise ValueError("must be a number that is zero or greater")
    return to_cents(value)


SPLIT_FIELDS = {
    "split_method": one_of(store.SPLIT_METHODS),
    "split_member_ids": id_list,
    "custom_allocations": _allocation,
}


def resolve_splits(trip_id, amount_cents, method, member_ids, custom):
    """Checks who shares the Expense, then calculates each share."""
    if method == "Equal":
        if custom is not None:
            raise bad_request("custom_allocations apply only to a Custom split.")
        # Default for an Equal split: every active member of the Trip, including non-user travelers.
        member_ids = member_ids or [m["trip_member_id"] for m in store.active_members(trip_id)]
    else:
        if member_ids is not None:
            raise bad_request("For a Custom split, list the members in custom_allocations instead of split_member_ids.")
        if custom is None:
            raise bad_request("custom_allocations are required for a Custom split.")
        member_ids = [member_id for member_id, _ in custom]
    outsiders = [i for i in member_ids if store.active_member(trip_id, i) is None]
    if outsiders:
        raise unprocessable("MEMBER_NOT_IN_TRIP", "Everyone sharing the Expense must be an active member of the same Trip.", {"trip_member_ids": outsiders})
    return calculate_splits(amount_cents, method, member_ids, custom)


def store_splits(expense_id, allocation):
    """Replaces the Expense's current Splits; earlier ones are kept but marked superseded."""
    for split in live_splits(expense_id):
        split["superseded"] = True
    for member_id, cents in allocation:
        store.splits.append({
            "expense_split_id": store.next_id("splits"),
            "expense_id": expense_id,
            "trip_member_id": member_id,
            "amount_owed_cents": cents,
            "payment_status": "Unpaid",
            "updated_at": None,
            "superseded": False,
        })


# Serializers and lookups --------------------------------------------------------

def live_splits(expense_id):
    return [s for s in store.splits if s["expense_id"] == expense_id and not s["superseded"]]


def has_payment_activity(expense_id):
    return any(s["payment_status"] == "Paid" for s in live_splits(expense_id))


def split_json(split):
    return {
        "expense_split_id": split["expense_split_id"],
        "expense_id": split["expense_id"],
        "trip_member_id": split["trip_member_id"],
        "amount_owed": cents_to_dollars(split["amount_owed_cents"]),
        "payment_status": split["payment_status"],
        "updated_at": split["updated_at"],
    }


def expense_json(expense, with_splits=False):
    data = {
        "expense_id": expense["expense_id"],
        "trip_id": expense["trip_id"],
        "description": expense["description"],
        "amount": cents_to_dollars(expense["amount_cents"]),
        "paid_by": expense["paid_by"],
        "date": expense["date"],
        "split_method": expense["split_method"],
        "created_at": expense["created_at"],
        "updated_at": expense["updated_at"],
    }
    if with_splits:
        data["splits"] = [split_json(s) for s in live_splits(expense["expense_id"])]
    return data


def load_expense(raw_expense_id):
    """A live Expense in a Trip the signed-in User belongs to, with their membership (404 otherwise)."""
    expense_id = parse_id(raw_expense_id, "expenseId")
    expense = next((e for e in store.expenses if e["expense_id"] == expense_id and not e["deleted"]), None)
    if expense is None:
        raise not_found("Expense")
    _, me = trip_access(expense["trip_id"], hide_as="Expense")
    return expense, me


def check_payer(trip_id, member_id):
    if store.active_member(trip_id, member_id) is None:
        raise unprocessable("MEMBER_NOT_IN_TRIP", "paid_by must be an active member of the same Trip.")


# Expenses ---------------------------------------------------------------------

EXPENSE_FIELDS = {
    "description": text(max_len=500),
    "amount": money,
    "paid_by": positive_int,
    "date": date_string,
}


@expenses_bp.post("/expenses")
def create_expense():
    """Organizer or Participant of the Trip. Creates an Expense and calculates its Splits."""
    body = validate(
        get_json_body(),
        {"trip_id": positive_int, **EXPENSE_FIELDS, **SPLIT_FIELDS},
        required=("trip_id", "description", "amount", "paid_by", "date", "split_method"),
    )
    trip, _ = trip_access(body["trip_id"])
    check_payer(trip["trip_id"], body["paid_by"])
    allocation = resolve_splits(trip["trip_id"], body["amount"], body["split_method"], body.get("split_member_ids"), body.get("custom_allocations"))

    expense = {
        "expense_id": store.next_id("expenses"),
        "trip_id": trip["trip_id"],
        "description": body["description"],
        "amount_cents": body["amount"],
        "paid_by": body["paid_by"],
        "date": body["date"],
        "split_method": body["split_method"],
        "created_at": store.now(),
        "updated_at": None,
        "deleted": False,
    }
    store.expenses.append(expense)
    store_splits(expense["expense_id"], allocation)
    return send(201, expense_json(expense, with_splits=True))


@expenses_bp.get("/expenses")
def list_expenses():
    """
    Expenses in the signed-in User's Trips. Paginated; filter by trip_id, paid_by, date_from and
    date_to; sort by date or amount.
    """
    query = parse_list_query(request.args, filters=["trip_id", "paid_by", "date_from", "date_to"], sortable=["date", "amount"], default_sort="date")
    f = query["filters"]
    trip_id = filter_id(f["trip_id"], "trip_id") if "trip_id" in f else None
    paid_by = filter_id(f["paid_by"], "paid_by") if "paid_by" in f else None
    date_from = filter_date(f["date_from"], "date_from") if "date_from" in f else None
    date_to = filter_date(f["date_to"], "date_to") if "date_to" in f else None
    mine = store.trip_ids_for_user(g.user["user_id"])
    rows = [
        e for e in store.expenses
        if not e["deleted"]
        and e["trip_id"] in mine
        and (trip_id is None or e["trip_id"] == trip_id)
        and (paid_by is None or e["paid_by"] == paid_by)
        and (date_from is None or e["date"] >= date_from)
        and (date_to is None or e["date"] <= date_to)
    ]
    page, meta = paginate(rows, query, "expense_id", sort_fields={"amount": "amount_cents"})
    return send(200, [expense_json(e) for e in page], **meta)


@expenses_bp.get("/expenses/<expense_id>")
def get_expense(expense_id):
    """Organizer or Participant of the Trip."""
    expense, _ = load_expense(expense_id)
    return send(200, expense_json(expense, with_splits=True))


@expenses_bp.patch("/expenses/<expense_id>")
def update_expense(expense_id):
    """
    Organizer only. A change to the amount, payer or split recalculates the Splits, and is
    rejected once any Split has been marked Paid.
    """
    expense, me = load_expense(expense_id)
    require_organizer(me, "edit Expenses")
    changes = validate(get_json_body(), {**EXPENSE_FIELDS, **SPLIT_FIELDS})
    if not changes:
        raise bad_request("Send at least one property to update.")
    affects_allocation = any(k in changes for k in ("amount", "paid_by", "split_method", "split_member_ids", "custom_allocations"))
    if "paid_by" in changes:
        check_payer(expense["trip_id"], changes["paid_by"])

    allocation = None
    if affects_allocation:
        if has_payment_activity(expense["expense_id"]):
            raise conflict("PAYMENT_ACTIVITY_EXISTS", "The amount, payer and split cannot change after a Split has been marked Paid.")
        method = changes.get("split_method", expense["split_method"])
        member_ids = changes.get("split_member_ids")
        if method == "Equal" and member_ids is None and expense["split_method"] == "Equal":
            # Keep the same people, minus anyone who has since left the Trip.
            member_ids = [s["trip_member_id"] for s in live_splits(expense["expense_id"]) if store.active_member(expense["trip_id"], s["trip_member_id"])]
        if method == "Custom" and "custom_allocations" not in changes:
            raise bad_request("Send custom_allocations to recalculate a Custom split.")
        allocation = resolve_splits(expense["trip_id"], changes.get("amount", expense["amount_cents"]), method, member_ids, changes.get("custom_allocations"))
        expense["split_method"] = method

    for key in ("description", "paid_by", "date"):
        if key in changes:
            expense[key] = changes[key]
    if "amount" in changes:
        expense["amount_cents"] = changes["amount"]
    if allocation is not None:
        store_splits(expense["expense_id"], allocation)
    expense["updated_at"] = store.now()
    return send(200, expense_json(expense, with_splits=True))


@expenses_bp.delete("/expenses/<expense_id>")
def delete_expense(expense_id):
    """Organizer only. Soft delete that removes the Expense from balances; rejected once any Split is Paid."""
    expense, me = load_expense(expense_id)
    require_organizer(me, "delete Expenses")
    if has_payment_activity(expense["expense_id"]):
        raise conflict("PAYMENT_ACTIVITY_EXISTS", "An Expense with a Paid Split cannot be deleted.")
    expense["deleted"] = True
    expense["updated_at"] = store.now()
    return no_content()


# Expense Splits (read and payment status only) -------------------------------------

def find_split(expense, raw_split_id):
    split_id = parse_id(raw_split_id, "splitId")
    split = next((s for s in live_splits(expense["expense_id"]) if s["expense_split_id"] == split_id), None)
    if split is None:
        raise not_found("Expense Split")
    return split


@expenses_bp.get("/expenses/<expense_id>/splits")
def list_splits(expense_id):
    """Organizer or Participant of the Trip. All current Splits; payment_status filters them."""
    expense, _ = load_expense(expense_id)
    check_only_params(request.args, ["payment_status"])
    status = filter_choice(request.args["payment_status"], "payment_status", store.PAYMENT_STATUSES) if "payment_status" in request.args else None
    rows = [s for s in live_splits(expense["expense_id"]) if status is None or s["payment_status"] == status]
    return send(200, [split_json(s) for s in rows], total_count=len(rows))


@expenses_bp.get("/expenses/<expense_id>/splits/<split_id>")
def get_split(expense_id, split_id):
    """Organizer or Participant of the Trip."""
    expense, _ = load_expense(expense_id)
    return send(200, split_json(find_split(expense, split_id)))


@expenses_bp.patch("/expenses/<expense_id>/splits/<split_id>")
def update_split(expense_id, split_id):
    """
    The Organizer, or the registered member who owes this share. Changes only the Payment Status;
    the Amount Owed stays as calculated.
    """
    expense, me = load_expense(expense_id)
    split = find_split(expense, split_id)
    if not is_organizer(me) and split["trip_member_id"] != me["trip_member_id"]:
        raise forbidden("Only the Organizer or the member who owes this share can update it.", "NOT_SPLIT_OWNER")
    body = validate(get_json_body(), {"payment_status": one_of(store.PAYMENT_STATUSES)}, required=("payment_status",))
    split["payment_status"] = body["payment_status"]
    split["updated_at"] = store.now()
    return send(200, split_json(split))
