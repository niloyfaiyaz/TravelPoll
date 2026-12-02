"""Settings, read from environment variables.

AUTH_MODE
    "dev" (default): POST /sessions accepts test identity tokens of the form
        dev:<email>            or    dev:<email>:<First Last>
    standing in for a Google ID token, so the API can be tested from Postman without a browser.
    "google": POST /sessions verifies a real Google ID token issued for GOOGLE_CLIENT_ID.

JWT_SECRET
    Key that signs session JWTs (HS256). If unset, a random key is made at startup, so tokens
    stop working when the server restarts (the in-memory data is reset then anyway).
"""

import os
import secrets

AUTH_MODE = os.environ.get("AUTH_MODE", "dev")
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
SESSION_HOURS = int(os.environ.get("SESSION_HOURS", "24"))
JWT_SECRET = os.environ.get("JWT_SECRET") or secrets.token_urlsafe(48)
JWT_ISSUER = "travelpoll"
