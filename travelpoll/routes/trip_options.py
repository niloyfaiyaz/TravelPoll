"""Trip Option resource (P6A section 5.3).

Supporting resource for Polls: a Poll is a vote between Proposed Trip Options, and the
Organizer confirms the winning option here once the Poll is Closed.
"""

from flask import Blueprint, g, request

from .. import store
from ..auth import is_organizer, require_organizer, trip_access
from ..errors import bad_request, conflict, forbidden, not_found
from ..responses import filter_choice, filter_id, filter_number, no_content, paginate, parse_id, parse_list_query, send
from ..validation import datetime_string, get_json_body, non_negative_number, nullable, obj, one_of, positive_int, text, validate

trip_options_bp = Blueprint("trip_options", __name__)


def _latitude(value):
    if type(value) not in (int, float) or not -90 <= value <= 90:
        raise ValueError("must be a number from -90 to 90")
    return value


def _longitude(value):
    if type(value) not in (int, float) or not -180 <= value <= 180:
        raise ValueError("must be a number from -180 to 180")
    return value


LOCATION_FIELDS = {"address": text(max_len=300), "latitude": _latitude, "longitude": _longitude}


def _url(value):
    if not isinstance(value, str) or not value.startswith(("http://", "https://")) or len(value) > 2000:
        raise ValueError("must be an http(s) URL")
    return value


def _capacity(value):
    positive_int(value)
    return value


def _category_details(value):
    """Free-form details that depend on the Option Type, e.g. {"room_type": "Family"}."""
    if not isinstance(value, dict):
        raise ValueError("must be an object")
    return value


# Fields a client may set. Option ID, Trip, Added By, status and timestamps are system-managed.
EDITABLE_FIELDS = {
    "name": text(max_len=200),
    "description": nullable(text(max_len=2000)),
    "location": nullable(obj(LOCATION_FIELDS)),
    "cost": nullable(non_negative_number),
    "external_link": nullable(_url),
    "capacity": nullable(_capacity),
    "start_datetime": nullable(datetime_string),
    "end_datetime": nullable(datetime_string),
    "category_details": _category_details,
}

# Changing these on a Confirmed option sends it back to Proposed for re-evaluation (P6A 5.3.2).
MATERIAL_FIELDS = ("cost", "capacity", "start_datetime", "end_datetime", "location", "category_details")


def option_json(option):
    return {k: v for k, v in option.items() if k != "deleted"}


def load_option(raw_option_id):
    """A live Trip Option in a Trip the signed-in User belongs to, with their membership (404 otherwise)."""
    option_id = parse_id(raw_option_id, "optionId")
    option = next((o for o in store.options if o["option_id"] == option_id and not o["deleted"]), None)
    if option is None:
        raise not_found("Trip Option")
    _, me = trip_access(option["trip_id"], hide_as="Trip Option")
    return option, me


def open_polls_with(option_id):
    return [p for p in store.polls if p["status"] == "Open" and option_id in p["trip_option_ids"]]


def _check_range(start, end):
    if start and end and end < start:
        raise bad_request("end_datetime must be on or after start_datetime.")


@trip_options_bp.post("/tripoptions")
def create_option():
    """Organizer or Participant of the Trip. The signed-in User's membership is recorded as added_by."""
    body = validate(
        get_json_body(),
        {"trip_id": positive_int, "option_type": one_of(store.OPTION_TYPES), **EDITABLE_FIELDS},
        required=("trip_id", "option_type", "name"),
    )
    trip, me = trip_access(body["trip_id"])
    _check_range(body.get("start_datetime"), body.get("end_datetime"))

    option = {
        "option_id": store.next_id("options"),
        "trip_id": trip["trip_id"],
        "added_by": me["trip_member_id"],
        "option_type": body["option_type"],
        "name": body["name"],
        "description": body.get("description"),
        "location": body.get("location"),
        "cost": body.get("cost"),
        "external_link": body.get("external_link"),
        "capacity": body.get("capacity"),
        "start_datetime": body.get("start_datetime"),
        "end_datetime": body.get("end_datetime"),
        "status": "Proposed",
        "category_details": body.get("category_details", {}),
        "created_at": store.now(),
        "updated_at": None,
        "deleted": False,
    }
    store.options.append(option)
    return send(201, option_json(option))


@trip_options_bp.get("/tripoptions")
def list_options():
    """
    Options in the signed-in User's Trips. Paginated; filter by trip_id, option_type, status,
    min_cost, max_cost; sort by cost, name or created_at.
    """
    query = parse_list_query(
        request.args,
        filters=["trip_id", "option_type", "status", "min_cost", "max_cost"],
        sortable=["cost", "name", "created_at"],
        default_sort="created_at",
    )
    f = query["filters"]
    trip_id = filter_id(f["trip_id"], "trip_id") if "trip_id" in f else None
    option_type = filter_choice(f["option_type"], "option_type", store.OPTION_TYPES) if "option_type" in f else None
    status = filter_choice(f["status"], "status", store.OPTION_STATUSES) if "status" in f else None
    min_cost = filter_number(f["min_cost"], "min_cost") if "min_cost" in f else None
    max_cost = filter_number(f["max_cost"], "max_cost") if "max_cost" in f else None
    mine = store.trip_ids_for_user(g.user["user_id"])

    def matches(o):
        return (
            not o["deleted"]
            and o["trip_id"] in mine
            and (trip_id is None or o["trip_id"] == trip_id)
            and (option_type is None or o["option_type"] == option_type)
            and (status is None or o["status"] == status)
            and (min_cost is None or (o["cost"] is not None and o["cost"] >= min_cost))
            and (max_cost is None or (o["cost"] is not None and o["cost"] <= max_cost))
        )

    page, meta = paginate([o for o in store.options if matches(o)], query, "option_id")
    return send(200, [option_json(o) for o in page], **meta)


@trip_options_bp.get("/tripoptions/<option_id>")
def get_option(option_id):
    """Organizer or Participant of the Trip."""
    option, _ = load_option(option_id)
    return send(200, option_json(option))


@trip_options_bp.patch("/tripoptions/<option_id>")
def update_option(option_id):
    """
    - The proposer may edit their own Proposed option; the Organizer may edit any option.
    - Only the Organizer changes the status, confirming an option once it has won a Closed Poll.
    - A material change to a Confirmed option returns it to Proposed.
    """
    option, me = load_option(option_id)
    changes = validate(get_json_body(), {**EDITABLE_FIELDS, "status": one_of(store.OPTION_STATUSES)})
    if not changes:
        raise bad_request("Send at least one property to update.")
    status = changes.pop("status", None)

    if status is not None and status != option["status"]:
        require_organizer(me, "confirm or un-confirm a Trip Option")
    if changes and not is_organizer(me):
        if option["added_by"] != me["trip_member_id"]:
            raise forbidden("Only the member who proposed this option, or the Organizer, can edit it.", "NOT_OPTION_OWNER")
        if option["status"] == "Confirmed":
            raise forbidden("Only the Organizer can change a Confirmed option.", "ORGANIZER_ONLY")

    material = [k for k in MATERIAL_FIELDS if k in changes and changes[k] != option[k]]
    if material and open_polls_with(option["option_id"]):
        raise conflict("OPTION_IN_OPEN_POLL", "Cost, capacity, schedule, location and details cannot change while the option is in an Open Poll.")
    _check_range(changes.get("start_datetime", option["start_datetime"]), changes.get("end_datetime", option["end_datetime"]))

    if status == "Confirmed" and option["status"] == "Proposed":
        if material:
            raise bad_request("Confirm the option without changing its details in the same request.")
        poll = deciding_poll(option)
        poll["final_result"]["confirmed_option_ids"].append(option["option_id"])
        option["status"] = "Confirmed"
    elif status == "Proposed" and option["status"] == "Confirmed":
        _unconfirm(option)

    if material and option["status"] == "Confirmed":
        _unconfirm(option)  # re-evaluation is needed before it can be confirmed again

    option.update(changes, updated_at=store.now())
    return send(200, option_json(option))


@trip_options_bp.delete("/tripoptions/<option_id>")
def delete_option(option_id):
    """Organizer only. Soft delete; rejected while the option is in an Open Poll."""
    option, me = load_option(option_id)
    require_organizer(me, "delete Trip Options")
    polls = open_polls_with(option["option_id"])
    if polls:
        raise conflict("OPTION_IN_OPEN_POLL", "The Trip Option is in an Open Poll and cannot be deleted until the Poll closes.", {"poll_ids": [p["poll_id"] for p in polls]})
    if option["status"] == "Confirmed":
        _unconfirm(option)  # frees the Poll's decision so another option can be confirmed
    option["deleted"] = True
    option["updated_at"] = store.now()
    return no_content()


def deciding_poll(option):
    """
    Group decision rule: a Proposed option can be Confirmed only if it won (or tied for first in)
    a Closed Poll. In a Single Choice Poll only one option can be confirmed, which is how the
    Organizer resolves a tie.
    """
    closed = [p for p in store.polls if p["trip_id"] == option["trip_id"] and p["status"] == "Closed" and option["option_id"] in p["trip_option_ids"]]
    if not closed:
        raise conflict("GROUP_DECISION_REQUIRED", "Include this option in a Poll and close the Poll before confirming it.")
    winning = next((p for p in closed if option["option_id"] in p["final_result"]["winning_option_ids"]), None)
    if winning is None:
        raise conflict("NOT_A_POLL_WINNER", "This option did not win, or tie for first in, a Closed Poll.", {"poll_ids": [p["poll_id"] for p in closed]})
    already = [i for i in winning["final_result"]["confirmed_option_ids"] if i != option["option_id"]]
    if winning["voting_method"] == "Single Choice" and already:
        raise conflict("DECISION_ALREADY_MADE", "Another option was already confirmed from this Single Choice Poll.", {"poll_id": winning["poll_id"], "confirmed_option_ids": already})
    return winning


def _unconfirm(option):
    option["status"] = "Proposed"
    for poll in store.polls:
        result = poll.get("final_result")
        if result and option["option_id"] in result["confirmed_option_ids"]:
            result["confirmed_option_ids"].remove(option["option_id"])
