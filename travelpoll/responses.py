"""Response envelope, URL IDs, serializers, and pagination."""

from flask import jsonify, make_response

from . import store
from .errors import bad_request


def send(status, data, **extra):
    """Success envelope: { success: true, httpStatusCode, data, ...extra }."""
    return jsonify({"success": True, "httpStatusCode": status, "data": data, **extra}), status


def no_content():
    return make_response("", 204)


def parse_id(raw, name):
    if not (raw.isascii() and raw.isdigit()) or int(raw) <= 0:
        raise bad_request(f"{name} must be a positive integer.")
    return int(raw)


# Serializers: the internal "deleted" flag and Invitation Tokens are never returned.

def trip_json(trip, viewer=None):
    """`viewer` is the signed-in User's Trip Member record; it adds their own role to the Trip."""
    data = {k: v for k, v in trip.items() if k != "deleted"}
    data["member_count"] = len(store.active_members(trip["trip_id"]))
    if viewer is not None:
        data["my_trip_member_id"] = viewer["trip_member_id"]
        data["my_role"] = viewer["role"]
    return data


SENSITIVE_MEMBER_FIELDS = ["date_of_birth", "dietary_restrictions", "allergies", "accessibility_needs", "trip_preferences"]


def member_json(member, viewer):
    """Sensitive personal fields are shown only to Organizers and to the member themself (P6A 5.1.5)."""
    data = {k: v for k, v in member.items() if k != "deleted"}
    data["is_registered_user"] = member["user_id"] is not None
    if viewer["role"] != "Organizer" and viewer["trip_member_id"] != member["trip_member_id"]:
        for field in SENSITIVE_MEMBER_FIELDS:
            data.pop(field)
        data["restricted_fields"] = SENSITIVE_MEMBER_FIELDS
    return data


def invitation_json(invitation):
    store.refresh_invitation_status(invitation)
    return {k: v for k, v in invitation.items() if k != "invitation_token"}


# Pagination and sorting ---------------------------------------------------------

def parse_list_query(args, filters, sortable, default_sort, default_order="asc"):
    """
    limit (default 20, max 100), offset (default 0), sort_by, sort_order (asc | desc) and the
    filters an endpoint supports. Anything else, or an invalid value, is a 400 Bad Request.
    """
    allowed = list(filters) + ["sort_by", "sort_order", "limit", "offset"]
    for key in args:
        if key not in allowed:
            raise bad_request(f'Unsupported query parameter "{key}".', {"supported": allowed}, "UNSUPPORTED_QUERY_PARAMETER")
        if len(args.getlist(key)) > 1:
            raise bad_request(f'Query parameter "{key}" must be given once.')

    sort_by = args.get("sort_by", default_sort)
    if sort_by not in sortable:
        raise bad_request(f'Unsupported sort_by "{sort_by}".', {"supported": sortable}, "UNSUPPORTED_SORT")
    sort_order = args.get("sort_order", default_order).lower()
    if sort_order not in ("asc", "desc"):
        raise bad_request('sort_order must be "asc" or "desc".')

    limit = _int_param(args.get("limit", "20"))
    offset = _int_param(args.get("offset", "0"))
    if limit is None or not 1 <= limit <= 100:
        raise bad_request("limit must be an integer from 1 to 100.", code="INVALID_PAGINATION")
    if offset is None or offset < 0:
        raise bad_request("offset must be a non-negative integer.", code="INVALID_PAGINATION")
    return {
        "filters": {k: args[k] for k in filters if k in args},
        "sort_by": sort_by,
        "sort_order": sort_order,
        "limit": limit,
        "offset": offset,
    }


def _int_param(raw):
    try:
        return int(raw)
    except ValueError:
        return None


# Filter values arrive as strings; these convert them or answer 400.

def filter_id(raw, name):
    if not (raw.isascii() and raw.isdigit()) or int(raw) <= 0:
        raise bad_request(f"{name} must be a positive integer.")
    return int(raw)


def filter_number(raw, name):
    try:
        return float(raw)
    except ValueError:
        raise bad_request(f"{name} must be a number.")


def filter_choice(raw, name, choices):
    if raw not in choices:
        raise bad_request(f"{name} must be one of: {', '.join(choices)}.")
    return raw


def filter_date(raw, name):
    from .validation import date_string  # imported here to avoid a circular import

    try:
        return date_string(raw)
    except ValueError:
        raise bad_request(f"{name} must be a date in YYYY-MM-DD format.")


def check_only_params(args, allowed):
    """For lists without pagination: rejects any query parameter not in `allowed`."""
    for key in args:
        if key not in allowed:
            raise bad_request(f'Unsupported query parameter "{key}".', {"supported": list(allowed)}, "UNSUPPORTED_QUERY_PARAMETER")


def cents_to_dollars(cents):
    return round(cents / 100, 2)


def paginate(records, query, id_field, sort_fields=None):
    """
    Sorts (missing values last, ties broken by ID so pages stay stable) and returns one page.
    sort_fields maps a sort_by name to the stored field when they differ (e.g. amount -> amount_cents).
    """
    key = (sort_fields or {}).get(query["sort_by"], query["sort_by"])
    descending = query["sort_order"] == "desc"
    with_value = [r for r in records if r.get(key) is not None]
    without_value = sorted((r for r in records if r.get(key) is None), key=lambda r: r[id_field])
    # Sort by ID first, then by the sort key. Python's sort is stable (also with reverse=True),
    # so records with equal values stay in ascending ID order.
    with_value.sort(key=lambda r: r[id_field])
    with_value.sort(key=lambda r: _sort_value(r[key]), reverse=descending)
    ordered = with_value + without_value
    start = query["offset"]
    return ordered[start:start + query["limit"]], {
        "limit": query["limit"],
        "offset": query["offset"],
        "total_count": len(ordered),
    }


def _sort_value(value):
    return value.lower() if isinstance(value, str) else value
