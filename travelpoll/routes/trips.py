"""Trip resource (P6A section 5.1.4)."""

from flask import Blueprint, g, request

from .. import store
from ..auth import require_organizer, trip_access
from ..errors import bad_request
from ..responses import filter_choice, member_json, no_content, paginate, parse_id, parse_list_query, send, trip_json
from ..validation import MEMBER_PROFILE_FIELDS, check_birth_date, date_string, get_json_body, nullable, obj, text, validate

trips_bp = Blueprint("trips", __name__)

TRIP_FIELDS = {
    "trip_name": text(),
    "destination": text(),
    "start_date": date_string,
    "end_date": date_string,
    "description": nullable(text(max_len=2000)),
}


def full_name(user):
    return f"{user['first_name']} {user['last_name']}".strip()


@trips_bp.post("/trips")
def create_trip():
    """
    Any signed-in User. Creates the Trip and the User's Trip Member record with the Organizer
    role together. organizer_profile optionally adds their planning preferences.
    """
    body = validate(
        get_json_body(),
        {**TRIP_FIELDS, "organizer_profile": obj(MEMBER_PROFILE_FIELDS)},
        required=("trip_name", "destination", "start_date", "end_date"),
    )
    if body["end_date"] < body["start_date"]:
        raise bad_request("end_date must be on or after start_date.")
    profile = body.get("organizer_profile", {})
    created = store.now()
    check_birth_date(profile.get("date_of_birth"), created)

    trip = {
        "trip_id": store.next_id("trips"),
        "trip_name": body["trip_name"],
        "destination": body["destination"],
        "start_date": body["start_date"],
        "end_date": body["end_date"],
        "description": body.get("description"),
        "status": "Planning",
        "created_by": g.user["user_id"],
        "created_at": created,
        "updated_at": None,
        "deleted": False,
    }
    organizer = new_member(trip["trip_id"], g.user["user_id"], full_name(g.user), "Organizer", profile, created)
    store.trips.append(trip)
    store.members.append(organizer)
    return send(201, {**trip_json(trip, organizer), "organizer": member_json(organizer, organizer)})


@trips_bp.get("/trips")
def list_trips():
    """Only the Trips where the signed-in User is an active member. Paginated; sortable by start date."""
    query = parse_list_query(request.args, filters=["status"], sortable=["start_date", "created_at"], default_sort="start_date")
    status = filter_choice(query["filters"]["status"], "status", store.TRIP_STATUSES) if "status" in query["filters"] else None
    mine = store.trip_ids_for_user(g.user["user_id"])
    rows = [t for t in store.trips if t["trip_id"] in mine and (status is None or t["status"] == status)]
    page, meta = paginate(rows, query, "trip_id")
    return send(200, [trip_json(t, store.membership(t["trip_id"], g.user["user_id"])) for t in page], **meta)


@trips_bp.get("/trips/<trip_id>")
def get_trip(trip_id):
    """Organizer or Participant of the Trip."""
    trip, member = trip_access(parse_id(trip_id, "tripId"))
    return send(200, trip_json(trip, member))


@trips_bp.patch("/trips/<trip_id>")
def update_trip(trip_id):
    """Organizer only. Updates the editable properties; ID, status and creation data are system-managed."""
    trip, member = trip_access(parse_id(trip_id, "tripId"))
    require_organizer(member, "modify Trip details")
    changes = validate(get_json_body(), TRIP_FIELDS)
    if not changes:
        raise bad_request("Send at least one property to update.")
    if changes.get("end_date", trip["end_date"]) < changes.get("start_date", trip["start_date"]):
        raise bad_request("end_date must be on or after start_date.")
    trip.update(changes, updated_at=store.now())
    return send(200, trip_json(trip, member))


@trips_bp.delete("/trips/<trip_id>")
def delete_trip(trip_id):
    """Organizer only. Soft delete: the Trip disappears from views but its records are kept."""
    trip, member = trip_access(parse_id(trip_id, "tripId"))
    require_organizer(member, "delete the Trip")
    trip["deleted"] = True
    trip["updated_at"] = store.now()
    return no_content()


def new_member(trip_id, user_id, name, role, profile, joined_at):
    """A Trip Member record. Non-user travelers have no user_id and no role."""
    return {
        "trip_member_id": store.next_id("members"),
        "trip_id": trip_id,
        "user_id": user_id,
        "name": name,
        "role": role,
        "date_of_birth": profile.get("date_of_birth"),
        "dietary_restrictions": profile.get("dietary_restrictions", []),
        "allergies": profile.get("allergies", []),
        "accessibility_needs": profile.get("accessibility_needs", []),
        "trip_preferences": profile.get("trip_preferences"),
        "joined_at": joined_at,
        "updated_at": None,
        "deleted": False,
    }
