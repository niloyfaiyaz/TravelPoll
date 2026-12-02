"""Authentication and access control (P6A sections 4 and 20).

- Authentication Gateway: verifies a Google identity token and returns who the person is.
- Sessions: TravelPoll's own session tokens are signed JWTs (HS256), sent as
  "Authorization: Bearer <token>". Logging out records the token's ID so it stops working.
- Trip Member Authorization: decides what the signed-in User may do in a Trip, based on their
  active Trip Member record and its Role. It is checked on every request, so removing someone
  from a Trip takes effect immediately even though their session stays valid.
"""

import re
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from flask import g, request

from . import config, store
from .errors import forbidden, not_found, unauthorized

_DEV_TOKEN = re.compile(r"^dev:([^:\s@]+@[^:\s@]+\.[^:\s@]+)(?::(.+))?$")

# URLs that do not need a session: logging in, the health check and the dev reset.
PUBLIC = {("POST", "/api/sessions"), ("GET", "/api/health"), ("POST", "/api/dev/reset")}


# Authentication Gateway -----------------------------------------------------------

def verify_identity_token(id_token):
    """Returns {"provider", "sub", "email", "first_name", "last_name"} or raises 401."""
    if config.AUTH_MODE == "google":
        return _verify_google(id_token)
    return _verify_dev(id_token)


def _verify_dev(id_token):
    """Test identity tokens: "dev:<email>" or "dev:<email>:<First Last>"."""
    match = _DEV_TOKEN.match(id_token.strip())
    if not match:
        raise unauthorized('The identity token is not valid. In test mode use "dev:<email>:<First Last>".', "INVALID_IDENTITY_TOKEN")
    email = match.group(1).lower()
    name = (match.group(2) or email.split("@")[0]).strip().split()
    return {"provider": "google", "sub": f"dev|{email}", "email": email, "first_name": name[0], "last_name": " ".join(name[1:])}


def _verify_google(id_token):
    """Checks the token's signature, issuer, audience and expiry with Google's library."""
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token

    if not config.GOOGLE_CLIENT_ID:
        raise RuntimeError("GOOGLE_CLIENT_ID must be set when AUTH_MODE=google.")
    try:
        claims = google_id_token.verify_oauth2_token(id_token, google_requests.Request(), config.GOOGLE_CLIENT_ID)
    except ValueError:
        raise unauthorized("The Google identity token could not be verified.", "INVALID_IDENTITY_TOKEN")
    if not claims.get("email") or not claims.get("email_verified"):
        raise unauthorized("The Google account has no verified email address.", "INVALID_IDENTITY_TOKEN")
    return {
        "provider": "google",
        "sub": claims["sub"],
        "email": claims["email"].lower(),
        "first_name": claims.get("given_name") or claims["email"].split("@")[0],
        "last_name": claims.get("family_name", ""),
    }


# Sessions -----------------------------------------------------------------------

def _iso(moment):
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def create_session(user_id):
    """Issues a signed session JWT. Claims: sub (User ID), jti (token ID), iat, exp, iss."""
    issued = datetime.now(timezone.utc)
    expires = issued + timedelta(hours=config.SESSION_HOURS)
    claims = {"sub": str(user_id), "jti": secrets.token_urlsafe(16), "iat": issued, "exp": expires, "iss": config.JWT_ISSUER}
    token = jwt.encode(claims, config.JWT_SECRET, algorithm="HS256")
    return token, _iso(expires)


def authenticate_request():
    """
    Runs before every request. Public URLs pass; everything else needs a session JWT whose
    signature, issuer and expiry are valid and that has not been logged out. The signed-in User
    is stored in g.user (401 otherwise).
    """
    if (request.method, request.path.rstrip("/")) in PUBLIC or not request.path.startswith("/api/"):
        return
    if request.url_rule is None:
        return  # unknown URL or unsupported method: answer 404/405 rather than asking for a token
    header = request.headers.get("Authorization", "")
    match = re.match(r"^Bearer\s+(\S+)$", header, re.IGNORECASE)
    if not match:
        raise unauthorized("Sign in first: send the session token as \"Authorization: Bearer <token>\".", "MISSING_TOKEN")
    try:
        claims = jwt.decode(
            match.group(1), config.JWT_SECRET, algorithms=["HS256"], issuer=config.JWT_ISSUER,
            options={"require": ["sub", "jti", "exp", "iat", "iss"]},
        )
    except jwt.ExpiredSignatureError:
        raise unauthorized("The session token has expired. Sign in again.", "TOKEN_EXPIRED")
    except jwt.InvalidTokenError:
        raise unauthorized("The session token is invalid. Sign in again.", "INVALID_TOKEN")
    user = next((u for u in store.users if str(u["user_id"]) == claims["sub"]), None)
    if claims["jti"] in store.revoked_token_ids or user is None:
        raise unauthorized("The session token is no longer valid. Sign in again.", "INVALID_TOKEN")
    g.user = user
    g.token_id = claims["jti"]


# Trip Member Authorization -------------------------------------------------------

def trip_access(trip_id, hide_as="Trip"):
    """
    The signed-in User's active membership in a live Trip. A Trip the User does not belong to is
    reported as 404 (named after the resource asked for) so its existence is not revealed.
    """
    trip = store.active_trip(trip_id)
    member = store.membership(trip_id, g.user["user_id"]) if trip else None
    if member is None:
        raise not_found(hide_as)
    return trip, member


def require_organizer(member, action):
    if member["role"] != "Organizer":
        raise forbidden(f"Only the Trip Organizer can {action}.", "ORGANIZER_ONLY")


def is_organizer(member):
    return member["role"] == "Organizer"
