"""Trip Member sub resource (P6A section 5.1.5)."""

from flask import Blueprint, request

from .. import store
from ..auth import require_organizer, trip_access
from ..errors import bad_request, conflict, forbidden, not_found
from ..responses import member_json, no_content, parse_id, send
from ..validation import MEMBER_PROFILE_FIELDS, check_birth_date, get_json_body, one_of, text, validate
from .trips import new_member

members_bp = Blueprint("members", __name__)


def find_member(trip_id, raw_member_id):
    member_id = parse_id(raw_member_id, "memberId")
    member = store.active_member(trip_id, member_id)
    if member is None:
        raise not_found("Trip Member")
    return member


@members_bp.post("/trips/<trip_id>/members")
def add_member(trip_id):
    """Organizer only. Adds a non-user Trip Member (a child or dependent); registered Users join by Invitation."""
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    require_organizer(me, "add Trip Members")
    body = validate(get_json_body(), {"name": text(), **MEMBER_PROFILE_FIELDS}, required=("name",))
    joined = store.now()
    check_birth_date(body.get("date_of_birth"), joined)
    member = new_member(trip["trip_id"], None, body["name"], None, body, joined)
    store.members.append(member)
    return send(201, member_json(member, me))


@members_bp.get("/trips/<trip_id>/members")
def list_members(trip_id):
    """Organizer or Participant. Other members' sensitive fields are hidden from Participants."""
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    if request.args:
        raise bad_request("This endpoint takes no query parameters.", code="UNSUPPORTED_QUERY_PARAMETER")
    members = sorted(store.active_members(trip["trip_id"]), key=lambda m: m["trip_member_id"])
    return send(200, [member_json(m, me) for m in members], total_count=len(members))


@members_bp.get("/trips/<trip_id>/members/<member_id>")
def get_member(trip_id, member_id):
    """Organizer or Participant, with the same field-level restriction."""
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    return send(200, member_json(find_member(trip["trip_id"], member_id), me))


@members_bp.patch("/trips/<trip_id>/members/<member_id>")
def update_member(trip_id, member_id):
    """
    - The Organizer manages non-user members' details and registered members' roles.
    - A registered member updates their own planning preferences and constraints.
    - Role changes need the Organizer, and a Trip always keeps at least one Organizer.
    """
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    member = find_member(trip["trip_id"], member_id)
    changes = validate(
        get_json_body(),
        {"name": text(), "role": one_of(["Organizer", "Participant"]), **MEMBER_PROFILE_FIELDS},
    )
    if not changes:
        raise bad_request("Send at least one property to update.")
    check_birth_date(changes.get("date_of_birth"), store.now())
    role = changes.pop("role", None)

    if role is not None:
        require_organizer(me, "change Trip roles")
        if member["user_id"] is None:
            raise bad_request("Non-user Trip Members do not have a role.", code="ROLE_NOT_APPLICABLE")
        demoting = member["role"] == "Organizer" and role == "Participant"
        if demoting and len(store.active_organizers(trip["trip_id"])) == 1:
            raise conflict("LAST_ORGANIZER", "A Trip must keep at least one Organizer. Make another member an Organizer first.")
    if changes:
        if member["user_id"] is None:
            require_organizer(me, "update non-user Trip Members")
        elif member["trip_member_id"] != me["trip_member_id"]:
            raise forbidden("Registered members update their own preferences and constraints.", "NOT_OWN_PROFILE")
        if "name" in changes and member["user_id"] is not None:
            raise bad_request("A registered member's name comes from their User account.", code="NAME_NOT_EDITABLE")

    member.update(changes, updated_at=store.now())
    if role is not None:
        member["role"] = role
    return send(200, member_json(member, me))


@members_bp.delete("/trips/<trip_id>/members/<member_id>")
def remove_member(trip_id, member_id):
    """
    Organizer only. Soft delete: deactivates the membership, which also ends that User's access
    to the Trip. The last active Organizer cannot be removed.
    """
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    require_organizer(me, "remove Trip Members")
    member = find_member(trip["trip_id"], member_id)
    if member["role"] == "Organizer" and len(store.active_organizers(trip["trip_id"])) == 1:
        raise conflict("LAST_ORGANIZER", "The last active Organizer cannot be removed. Make another member an Organizer first.")
    member["deleted"] = True
    member["updated_at"] = store.now()
    return no_content()
