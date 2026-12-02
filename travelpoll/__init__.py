"""TravelPoll API: authentication, Trips, Trip Options, Polls and Expenses with their sub resources."""

from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException, MethodNotAllowed, NotFound

from . import config, store
from .auth import authenticate_request
from .errors import ApiError
from .responses import no_content, send
from .routes.expenses import expenses_bp
from .routes.invitations import invitations_bp
from .routes.members import members_bp
from .routes.polls import polls_bp
from .routes.sessions import sessions_bp
from .routes.trip_options import trip_options_bp
from .routes.trips import trips_bp


FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


def create_app():
    # The web app in frontend/ is served from the same server: "/" is the page, "/static/..." its files.
    app = Flask(__name__, static_folder=str(FRONTEND), static_url_path="/static")
    app.json.sort_keys = False  # keep fields in the order they are written

    @app.get("/")
    def web_app():
        return send_from_directory(FRONTEND, "index.html")

    # Every /api URL needs a signed-in User except POST /sessions (see auth.PUBLIC).
    app.before_request(authenticate_request)

    for blueprint in (sessions_bp, trips_bp, members_bp, invitations_bp, trip_options_bp, polls_bp, expenses_bp):
        app.register_blueprint(blueprint, url_prefix="/api")

    @app.get("/api/health")
    def health():
        # Public settings the web app needs to offer the right sign-in (the client ID is not a secret).
        return send(200, {"status": "ok", "auth_mode": config.AUTH_MODE, "google_client_id": config.GOOGLE_CLIENT_ID or None})

    if config.AUTH_MODE == "dev":
        @app.post("/api/dev/reset")
        def reset():
            """Test-mode helper: clears all data so a test run can start from scratch."""
            store.reset()
            return no_content()

    @app.errorhandler(ApiError)
    def handle_api_error(err):
        return jsonify(err.to_dict()), err.status

    @app.errorhandler(MethodNotAllowed)
    def handle_405(err):
        # Reports the operations the spec leaves out: PUT everywhere, PATCH on Invitations,
        # DELETE on Votes, POST and DELETE on Expense Splits.
        allowed = [m for m in ("GET", "POST", "PATCH", "DELETE") if m in (err.valid_methods or [])]
        hint = " Full replacement is not supported; use PATCH for partial updates." if request.method == "PUT" else ""
        error = ApiError(405, "METHOD_NOT_ALLOWED", f"{request.method} is not supported on this resource.{hint}", {"allowed_methods": allowed})
        return jsonify(error.to_dict()), 405, {"Allow": ", ".join(allowed)}

    @app.errorhandler(NotFound)
    def handle_404(_err):
        error = ApiError(404, "ROUTE_NOT_FOUND", f"No route for {request.method} {request.path}.")
        return jsonify(error.to_dict()), 404

    @app.errorhandler(HTTPException)
    def handle_http_error(err):
        error = ApiError(err.code, "HTTP_ERROR", err.description)
        return jsonify(error.to_dict()), err.code

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        app.logger.exception(err)
        return jsonify(ApiError(500, "INTERNAL_ERROR", "An unexpected error occurred.").to_dict()), 500

    return app
