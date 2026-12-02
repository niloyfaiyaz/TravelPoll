"""Poll resource and Vote sub resource (P6A section 5.2)."""

from flask import Blueprint, g, request

from .. import store
from ..auth import is_organizer, require_organizer, trip_access
from ..errors import bad_request, conflict, forbidden, not_found, unprocessable
from ..responses import check_only_params, filter_choice, filter_id, no_content, paginate, parse_id, parse_list_query, send
from ..validation import get_json_body, id_list, one_of, positive_int, text, validate

polls_bp = Blueprint("polls", __name__)


# Results, serializers and lookups ------------------------------------------------

def poll_votes(poll_id):
    """
    Votes cast by members who are still on the Trip. If someone is removed, their Vote stops
    counting; if they are invited back, they get a new membership and can vote again once.
    """
    poll = next(p for p in store.polls if p["poll_id"] == poll_id)
    active = {m["trip_member_id"] for m in store.active_members(poll["trip_id"])}
    return [v for v in store.votes if v["poll_id"] == poll_id and v["trip_member_id"] in active]


def tally(poll):
    """Counts the Votes per option. Several options sharing the top count is a tie."""
    counts = {option_id: 0 for option_id in poll["trip_option_ids"]}
    ballots = poll_votes(poll["poll_id"])
    for vote in ballots:
        for option_id in vote["selected_trip_option_ids"]:
            counts[option_id] += 1
    rows = sorted(({"trip_option_id": k, "votes": n} for k, n in counts.items()), key=lambda r: (-r["votes"], r["trip_option_id"]))
    top = rows[0]["votes"] if rows else 0
    winners = [r["trip_option_id"] for r in rows if r["votes"] == top] if top > 0 else []
    return {
        "tally": rows,
        "total_votes": len(ballots),
        "winning_option_ids": winners,
        "is_tie": len(winners) > 1,
        "requires_organizer_resolution": len(winners) > 1,
    }


def poll_json(poll, viewer):
    """
    Result Visibility Rule: once Closed everyone sees the Final Result. While Open, the Organizer
    always sees live counts and Participants see them only when the rule is "Always".
    """
    data = {k: v for k, v in poll.items() if k != "final_result"}
    data["vote_count"] = len(poll_votes(poll["poll_id"]))
    if poll["status"] == "Closed":
        data["final_result"] = poll["final_result"]
    elif poll["status"] == "Open" and (is_organizer(viewer) or poll["result_visibility_rule"] == "Always"):
        data["live_results"] = tally(poll)
    mine = next((v for v in poll_votes(poll["poll_id"]) if v["trip_member_id"] == viewer["trip_member_id"]), None)
    data["my_vote_id"] = mine["vote_id"] if mine else None
    return data


def load_poll(raw_poll_id):
    """A Poll in a Trip the signed-in User belongs to, with their membership (404 otherwise)."""
    poll_id = parse_id(raw_poll_id, "pollId")
    poll = next((p for p in store.polls if p["poll_id"] == poll_id), None)
    if poll is None:
        raise not_found("Poll")
    _, me = trip_access(poll["trip_id"], hide_as="Poll")
    return poll, me


def check_poll_options(trip_id, category, option_ids):
    """Options in a Poll must be live, Proposed, in the same Trip and of the Decision Category."""
    problems = []
    for option_id in option_ids:
        option = next((o for o in store.options if o["option_id"] == option_id and not o["deleted"] and o["trip_id"] == trip_id), None)
        if option is None:
            problems.append({"trip_option_id": option_id, "issue": "is not a Trip Option of this Trip"})
        elif option["status"] != "Proposed":
            problems.append({"trip_option_id": option_id, "issue": f"is {option['status']}, not Proposed"})
        elif option["option_type"] != category:
            problems.append({"trip_option_id": option_id, "issue": f"is {option['option_type']}, not {category}"})
    if problems:
        raise unprocessable("INELIGIBLE_TRIP_OPTION", "A Poll can include only Proposed Trip Options of its Decision Category.", problems)


# Polls ------------------------------------------------------------------------

POLL_EDITABLE = {
    "poll_title": text(max_len=200),
    "trip_option_ids": id_list,
    "voting_method": one_of(store.VOTING_METHODS),
    "result_visibility_rule": one_of(store.VISIBILITY_RULES),
}


@polls_bp.post("/polls")
def create_poll():
    """Organizer only. Creates a Draft Poll; the signed-in Organizer is recorded as created_by."""
    body = validate(
        get_json_body(),
        {"trip_id": positive_int, "decision_category": one_of(store.OPTION_TYPES), **POLL_EDITABLE},
        required=("trip_id", "poll_title", "decision_category", "trip_option_ids"),
    )
    trip, me = trip_access(body["trip_id"])
    require_organizer(me, "create Polls")
    check_poll_options(trip["trip_id"], body["decision_category"], body["trip_option_ids"])

    poll = {
        "poll_id": store.next_id("polls"),
        "trip_id": trip["trip_id"],
        "poll_title": body["poll_title"],
        "decision_category": body["decision_category"],
        "trip_option_ids": body["trip_option_ids"],
        "voting_method": body.get("voting_method", "Single Choice"),
        "status": "Draft",
        "created_by": me["trip_member_id"],
        "created_at": store.now(),
        "opened_at": None,
        "closed_at": None,
        "result_visibility_rule": body.get("result_visibility_rule", "After Close"),
        "final_result": None,
    }
    store.polls.append(poll)
    return send(201, poll_json(poll, me))


@polls_bp.get("/polls")
def list_polls():
    """Polls in the signed-in User's Trips. Paginated; filter trip_id, status, decision_category; sort created_at."""
    query = parse_list_query(request.args, filters=["trip_id", "status", "decision_category"], sortable=["created_at"], default_sort="created_at")
    f = query["filters"]
    trip_id = filter_id(f["trip_id"], "trip_id") if "trip_id" in f else None
    status = filter_choice(f["status"], "status", store.POLL_STATUSES) if "status" in f else None
    category = filter_choice(f["decision_category"], "decision_category", store.OPTION_TYPES) if "decision_category" in f else None
    mine = store.trip_ids_for_user(g.user["user_id"])
    rows = [
        p for p in store.polls
        if p["trip_id"] in mine
        and (trip_id is None or p["trip_id"] == trip_id)
        and (status is None or p["status"] == status)
        and (category is None or p["decision_category"] == category)
    ]
    page, meta = paginate(rows, query, "poll_id")
    return send(200, [poll_json(p, store.membership(p["trip_id"], g.user["user_id"])) for p in page], **meta)


@polls_bp.get("/polls/<poll_id>")
def get_poll(poll_id):
    """Organizer or Participant of the Trip, with results as the visibility rule allows."""
    poll, me = load_poll(poll_id)
    return send(200, poll_json(poll, me))


@polls_bp.patch("/polls/<poll_id>")
def update_poll(poll_id):
    """
    Organizer only. Edits a Draft Poll, and moves it through its lifecycle with "status":
    Draft -> Open (needs at least two valid Proposed options) -> Closed (stores the Final Result).
    """
    poll, me = load_poll(poll_id)
    require_organizer(me, "manage Polls")
    changes = validate(get_json_body(), {**POLL_EDITABLE, "status": one_of(store.POLL_STATUSES)})
    if not changes:
        raise bad_request("Send at least one property to update.")
    new_status = changes.pop("status", None)

    # Every check runs before anything is saved, so a refused request changes nothing.
    if changes and poll["status"] != "Draft":
        raise conflict("POLL_NOT_EDITABLE", f"Only a Draft Poll can be edited; this one is {poll['status']}.")
    if "trip_option_ids" in changes:
        check_poll_options(poll["trip_id"], poll["decision_category"], changes["trip_option_ids"])
    transition = new_status is not None and new_status != poll["status"]
    if transition:
        option_ids = changes.get("trip_option_ids", poll["trip_option_ids"])
        if poll["status"] == "Draft" and new_status == "Open":
            check_poll_options(poll["trip_id"], poll["decision_category"], option_ids)
            if len(option_ids) < 2:
                raise unprocessable("NOT_ENOUGH_OPTIONS", "A Poll can open only with at least two valid Proposed Trip Options.")
        elif not (poll["status"] == "Open" and new_status == "Closed"):
            allowed = {"Draft": ["Open"], "Open": ["Closed"], "Closed": []}[poll["status"]]
            raise conflict("INVALID_STATUS_TRANSITION", f"A Poll cannot move from {poll['status']} to {new_status}.", {"allowed": allowed})

    poll.update(changes)
    if transition and new_status == "Open":
        poll["status"] = "Open"
        poll["opened_at"] = store.now()
    elif transition and new_status == "Closed":
        poll["status"] = "Closed"
        poll["closed_at"] = store.now()
        poll["final_result"] = {**tally(poll), "confirmed_option_ids": []}
    return send(200, poll_json(poll, me))


@polls_bp.delete("/polls/<poll_id>")
def delete_poll(poll_id):
    """Organizer only. Hard delete, allowed only for a Draft Poll (which has no Votes or decisions yet)."""
    poll, me = load_poll(poll_id)
    require_organizer(me, "delete Polls")
    if poll["status"] != "Draft" or poll_votes(poll["poll_id"]):
        raise conflict("POLL_NOT_DELETABLE", "Only a Draft Poll without Votes can be deleted.")
    store.polls.remove(poll)
    return no_content()


# Votes ------------------------------------------------------------------------

def check_selection(poll, selected):
    """A Vote must follow the Poll's Voting Method and pick only options in the Poll."""
    if poll["voting_method"] == "Single Choice" and len(selected) != 1:
        raise unprocessable("VOTING_METHOD_VIOLATION", "This is a Single Choice Poll: select exactly one Trip Option.")
    outside = [i for i in selected if i not in poll["trip_option_ids"]]
    if outside:
        raise unprocessable("OPTION_NOT_IN_POLL", "Every selected Trip Option must belong to this Poll.", {"trip_option_ids": outside})


def require_open(poll):
    if poll["status"] != "Open":
        raise conflict("POLL_NOT_OPEN", f"Votes are accepted only while a Poll is Open; this Poll is {poll['status']}.")


def find_vote(poll, raw_vote_id, me):
    """Individual Votes are private: a Participant sees only their own; the Organizer sees all."""
    vote_id = parse_id(raw_vote_id, "voteId")
    vote = next((v for v in poll_votes(poll["poll_id"]) if v["vote_id"] == vote_id), None)
    if vote is None or (not is_organizer(me) and vote["trip_member_id"] != me["trip_member_id"]):
        raise not_found("Vote")
    return vote


@polls_bp.post("/polls/<poll_id>/votes")
def submit_vote(poll_id):
    """An Organizer or Participant of the Trip votes for themself; one Vote per member per Poll."""
    poll, me = load_poll(poll_id)
    body = validate(get_json_body(), {"selected_trip_option_ids": id_list}, required=("selected_trip_option_ids",))
    require_open(poll)
    existing = next((v for v in poll_votes(poll["poll_id"]) if v["trip_member_id"] == me["trip_member_id"]), None)
    if existing is not None:
        raise conflict("DUPLICATE_VOTE", "You already voted in this Poll. Update your existing Vote instead.", {"vote_id": existing["vote_id"]})
    check_selection(poll, body["selected_trip_option_ids"])

    vote = {
        "vote_id": store.next_id("votes"),
        "poll_id": poll["poll_id"],
        "trip_member_id": me["trip_member_id"],
        "selected_trip_option_ids": body["selected_trip_option_ids"],
        "submitted_at": store.now(),
        "updated_at": None,
    }
    store.votes.append(vote)
    return send(201, vote)


@polls_bp.get("/polls/<poll_id>/votes")
def list_votes(poll_id):
    """The Organizer sees every Vote; a Participant sees only their own. trip_member_id narrows the list."""
    poll, me = load_poll(poll_id)
    check_only_params(request.args, ["trip_member_id"])
    member_id = filter_id(request.args["trip_member_id"], "trip_member_id") if "trip_member_id" in request.args else None
    rows = [
        v for v in poll_votes(poll["poll_id"])
        if (is_organizer(me) or v["trip_member_id"] == me["trip_member_id"])
        and (member_id is None or v["trip_member_id"] == member_id)
    ]
    return send(200, rows, total_count=len(rows))


@polls_bp.get("/polls/<poll_id>/votes/<vote_id>")
def get_vote(poll_id, vote_id):
    """The voter sees their own Vote; the Organizer can see any Vote."""
    poll, me = load_poll(poll_id)
    return send(200, find_vote(poll, vote_id, me))


@polls_bp.patch("/polls/<poll_id>/votes/<vote_id>")
def change_vote(poll_id, vote_id):
    """The original voter only, while the Poll is Open."""
    poll, me = load_poll(poll_id)
    vote = find_vote(poll, vote_id, me)
    if vote["trip_member_id"] != me["trip_member_id"]:
        raise forbidden("Only the member who cast this Vote can change it.", "NOT_OWN_VOTE")
    body = validate(get_json_body(), {"selected_trip_option_ids": id_list}, required=("selected_trip_option_ids",))
    require_open(poll)
    check_selection(poll, body["selected_trip_option_ids"])
    vote["selected_trip_option_ids"] = body["selected_trip_option_ids"]
    vote["updated_at"] = store.now()
    return send(200, vote)
