"""Invitation sub resource (P6A section 5.1.6)."""

import hmac
import secrets
from datetime import datetime, timedelta, timezone

from flask import Blueprint, g, request

from .. import store
from ..auth import require_organizer, trip_access
from ..errors import bad_request, conflict, forbidden, not_found
from ..responses import filter_choice, invitation_json, member_json, no_content, parse_id, send, trip_json
from ..validation import MEMBER_PROFILE_FIELDS, check_birth_date, email, get_json_body, text, validate
from .trips import full_name, new_member

invitations_bp = Blueprint("invitations", __name__)

INVITATION_DAYS = 7


def find_invitation(trip_id, raw_invitation_id):
    invitation_id = parse_id(raw_invitation_id, "invitationId")
    invitation = next(
        (i for i in store.invitations if i["trip_id"] == trip_id and i["invitation_id"] == invitation_id),
        None,
    )
    if invitation is None:
        raise not_found("Invitation")
    return store.refresh_invitation_status(invitation)


@invitations_bp.post("/trips/<trip_id>/invitations")
def create_invitation(trip_id):
    """
    Organizer only. Creates a Pending Invitation that expires in 7 days. The Email Notification
    Service is not built yet, so this response returns the Invitation Token for the Organizer to
    share; list and detail responses never include it.
    """
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    require_organizer(me, "invite people")
    body = validate(get_json_body(), {"invitee_email": email}, required=("invitee_email",))
    invitee = body["invitee_email"]

    member_emails = {u["email"] for u in store.users for m in store.active_members(trip["trip_id"]) if m["user_id"] == u["user_id"]}
    if invitee in member_emails:
        raise conflict("ALREADY_MEMBER", f"{invitee} is already a member of this Trip.")
    pending = next(
        (i for i in store.invitations if i["trip_id"] == trip["trip_id"] and i["invitee_email"] == invitee and store.refresh_invitation_status(i)["status"] == "Pending"),
        None,
    )
    if pending is not None:
        raise conflict("DUPLICATE_INVITATION", f"{invitee} already has a Pending Invitation to this Trip.", {"invitation_id": pending["invitation_id"]})

    created = datetime.now(timezone.utc)
    invitation = {
        "invitation_id": store.next_id("invitations"),
        "trip_id": trip["trip_id"],
        "invitee_email": invitee,
        "invitation_token": secrets.token_urlsafe(24),
        "status": "Pending",
        "created_at": _iso(created),
        "expires_at": _iso(created + timedelta(days=INVITATION_DAYS)),
        "invited_by": me["trip_member_id"],
        "accepted_at": None,
    }
    store.invitations.append(invitation)
    return send(201, {**invitation_json(invitation), "invitation_token": invitation["invitation_token"]})


@invitations_bp.get("/trips/<trip_id>/invitations")
def list_invitations(trip_id):
    """Organizer only. All of the Trip's Invitations, optionally filtered by status."""
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    require_organizer(me, "view Invitations")
    unknown = [k for k in request.args if k != "status"]
    if unknown:
        raise bad_request(f'Unsupported query parameter "{unknown[0]}".', {"supported": ["status"]}, "UNSUPPORTED_QUERY_PARAMETER")
    status = filter_choice(request.args["status"], "status", store.INVITATION_STATUSES) if "status" in request.args else None
    rows = [
        i for i in store.invitations
        if i["trip_id"] == trip["trip_id"] and (status is None or store.refresh_invitation_status(i)["status"] == status)
    ]
    return send(200, [invitation_json(i) for i in rows], total_count=len(rows))


@invitations_bp.get("/trips/<trip_id>/invitations/<invitation_id>")
def get_invitation(trip_id, invitation_id):
    """Organizer only."""
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    require_organizer(me, "view Invitations")
    return send(200, invitation_json(find_invitation(trip["trip_id"], invitation_id)))


@invitations_bp.delete("/trips/<trip_id>/invitations/<invitation_id>")
def revoke_invitation(trip_id, invitation_id):
    """Organizer only. Soft delete that marks a Pending Invitation Revoked, keeping its history."""
    trip, me = trip_access(parse_id(trip_id, "tripId"))
    require_organizer(me, "revoke Invitations")
    invitation = find_invitation(trip["trip_id"], invitation_id)
    if invitation["status"] != "Pending":
        raise conflict("INVITATION_NOT_PENDING", f"Only a Pending Invitation can be revoked; this one is {invitation['status']}.")
    invitation["status"] = "Revoked"
    return no_content()


@invitations_bp.post("/trips/<trip_id>/invitations/<invitation_id>/acceptance")
def accept_invitation(trip_id, invitation_id):
    """
    The authenticated intended recipient only: they are not a Trip Member yet, so this is the one
    Trip URL that does not need membership (P6A 4.3). Checks the token, that the signed-in User's
    verified email is the invited one, and that the Invitation is still Pending; then creates the
    Participant membership and marks the Invitation Accepted in one step.
    """
    trip = store.active_trip(parse_id(trip_id, "tripId"))
    if trip is None:
        raise not_found("Invitation")
    invitation = find_invitation(trip["trip_id"], invitation_id)
    body = validate(get_json_body(), {"invitation_token": text(max_len=200), **MEMBER_PROFILE_FIELDS}, required=("invitation_token",))
    joined = store.now()
    check_birth_date(body.get("date_of_birth"), joined)

    if not hmac.compare_digest(body["invitation_token"].encode(), invitation["invitation_token"].encode()):
        raise forbidden("The Invitation Token is not valid for this Invitation.", "INVALID_INVITATION_TOKEN")
    if g.user["email"] != invitation["invitee_email"]:
        raise forbidden("This Invitation was sent to a different email address. Sign in with the invited account to accept it.", "INVITEE_EMAIL_MISMATCH")
    if invitation["status"] != "Pending":
        raise conflict("INVITATION_NOT_PENDING", f"This Invitation is {invitation['status']} and can no longer be accepted.")
    if store.membership(trip["trip_id"], g.user["user_id"]) is not None:
        raise conflict("ALREADY_MEMBER", "You are already a member of this Trip.")

    member = new_member(trip["trip_id"], g.user["user_id"], full_name(g.user), "Participant", body, joined)
    store.members.append(member)
    invitation["status"] = "Accepted"
    invitation["accepted_at"] = joined
    return send(201, {
        "invitation": invitation_json(invitation),
        "trip_member": member_json(member, member),
        "trip": trip_json(trip, member),
    })


def _iso(moment):
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
