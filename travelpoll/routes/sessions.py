"""Authentication URLs (P6A section 4): log in and log out."""

from flask import Blueprint, g

from .. import store
from ..auth import create_session, verify_identity_token
from ..responses import no_content, send
from ..validation import get_json_body, text, validate

sessions_bp = Blueprint("sessions", __name__)


def user_json(user):
    return {k: v for k, v in user.items() if k != "external_identity_id"}


@sessions_bp.post("/sessions")
def create_session_route():
    """
    POST /sessions: verifies the Google identity token, finds the User by their stable Google
    identifier (or creates them on first sign-in), and starts a TravelPoll session.
    """
    body = validate(get_json_body(), {"id_token": text(max_len=4096)}, required=("id_token",))
    identity = verify_identity_token(body["id_token"])

    # Returning Users are recognised by provider + stable identifier, never by email.
    user = next((u for u in store.users if u["identity_provider"] == identity["provider"] and u["external_identity_id"] == identity["sub"]), None)
    is_new_user = user is None
    if user is None:
        user = {
            "user_id": store.next_id("users"),
            "first_name": identity["first_name"],
            "last_name": identity["last_name"],
            "email": identity["email"],
            "identity_provider": identity["provider"],
            "external_identity_id": identity["sub"],
            "created_at": store.now(),
        }
        store.users.append(user)
    else:
        user["email"] = identity["email"]  # keep the current verified email

    token, expires_at = create_session(user["user_id"])
    return send(201, {
        "session_token": token,
        "token_type": "Bearer",
        "expires_at": expires_at,
        "is_new_user": is_new_user,
        "user": user_json(user),
    })


@sessions_bp.delete("/sessions/current")
@sessions_bp.delete("/sessions")
def delete_session():
    """
    DELETE /sessions/current (also accepted as DELETE /sessions): logs out. The token's ID is
    recorded so that this JWT is refused from now on, even before it expires.
    """
    store.revoked_token_ids.add(g.token_id)
    return no_content()
