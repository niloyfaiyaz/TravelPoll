"""In-memory data store for TravelPoll (P5B section 4).

Each list acts as a table. Records are plain dictionaries. Soft-deleted records keep an internal
"deleted" flag that is never returned to clients.
"""

from datetime import datetime, timezone

INVITATION_STATUSES = ["Pending", "Accepted", "Expired", "Revoked"]
TRIP_STATUSES = ["Planning"]
OPTION_TYPES = ["Accommodation", "Activity", "Restaurant", "Transportation"]
OPTION_STATUSES = ["Proposed", "Confirmed"]
POLL_STATUSES = ["Draft", "Open", "Closed"]
VOTING_METHODS = ["Single Choice", "Multiple Choice"]
VISIBILITY_RULES = ["Always", "After Close"]
SPLIT_METHODS = ["Equal", "Custom"]
PAYMENT_STATUSES = ["Unpaid", "Paid"]

# User Management and sessions
users = []
revoked_token_ids = set()  # "jti" of session JWTs that were logged out before they expired
# Trip Management Service
trips = []
members = []
invitations = []
# Trip Options Management Service
options = []
# Polling Management Service
polls = []
votes = []
# Expense Management Service
expenses = []
splits = []

_next_ids = {}


def next_id(table):
    _next_ids[table] = _next_ids.get(table, 0) + 1
    return _next_ids[table]


def reset():
    """Clears all data (used by POST /api/dev/reset and by the tests)."""
    for table in (users, trips, members, invitations, options, polls, votes, expenses, splits):
        table.clear()
    revoked_token_ids.clear()
    _next_ids.clear()


def now():
    """Current UTC time, e.g. 2026-11-13T17:49:39.828Z."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# Lookups shared by the routes -------------------------------------------------

def active_trip(trip_id):
    return next((t for t in trips if t["trip_id"] == trip_id and not t["deleted"]), None)


def active_members(trip_id):
    return [m for m in members if m["trip_id"] == trip_id and not m["deleted"]]


def active_organizers(trip_id):
    return [m for m in active_members(trip_id) if m["role"] == "Organizer"]


def active_member(trip_id, member_id):
    return next((m for m in active_members(trip_id) if m["trip_member_id"] == member_id), None)


def active_trip_ids():
    return {t["trip_id"] for t in trips if not t["deleted"]}


def membership(trip_id, user_id):
    """The User's active Trip Member record in a Trip, or None."""
    return next((m for m in active_members(trip_id) if m["user_id"] == user_id), None)


def trip_ids_for_user(user_id):
    """Live Trips where the User is an active member."""
    return {m["trip_id"] for m in members if m["user_id"] == user_id and not m["deleted"]} & active_trip_ids()


def refresh_invitation_status(invitation):
    """A Pending Invitation past its expiry time is reported as Expired."""
    if invitation["status"] == "Pending" and invitation["expires_at"] <= now():
        invitation["status"] = "Expired"
    return invitation
