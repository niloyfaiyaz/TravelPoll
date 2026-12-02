"""Request body validation.

Each field has a checker: a function that returns the cleaned value or raises ValueError with a
message. validate() runs the checkers, rejects unknown fields (such as system-managed IDs and
timestamps), and reports every problem at once as a 400 Bad Request.
"""

import json
import math
import re
from datetime import date

from flask import request

from .errors import ApiError, bad_request

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Invalid(ValueError):
    """Raised by a checker; `issues` lists (field path, message) pairs."""

    def __init__(self, issues):
        super().__init__("invalid")
        self.issues = issues


def get_json_body():
    """Returns the request body as a dict ({} when empty)."""
    raw = request.get_data(as_text=True)
    if not raw.strip():
        return {}
    try:
        body = json.loads(raw)
    except json.JSONDecodeError:
        raise ApiError(400, "MALFORMED_JSON", "The request body is not valid JSON.")
    if not isinstance(body, dict):
        raise bad_request("The request body must be a JSON object.")
    return body


def validate(body, fields, required=()):
    """Checks `body` against `fields` ({name: checker}). Returns the cleaned values that were sent."""
    issues = []
    cleaned = {}
    for name in body:
        if name not in fields:
            issues.append({"field": name, "issue": "is not a recognized field"})
    for name in required:
        if name not in body:
            issues.append({"field": name, "issue": "is required"})
    for name, checker in fields.items():
        if name not in body:
            continue
        try:
            cleaned[name] = checker(body[name])
        except Invalid as err:
            issues.extend({"field": f"{name}.{path}", "issue": msg} for path, msg in err.issues)
        except ValueError as err:
            issues.append({"field": name, "issue": str(err)})
    if issues:
        raise bad_request("The request body is invalid.", issues)
    return cleaned


# Checkers ---------------------------------------------------------------------

def nullable(checker):
    return lambda value: None if value is None else checker(value)


def text(max_len=120):
    def check(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("must be a non-empty string")
        if len(value.strip()) > max_len:
            raise ValueError(f"must be at most {max_len} characters")
        return value.strip()
    return check


def date_string(value):
    if not isinstance(value, str) or not _DATE.match(value):
        raise ValueError("must be a date in YYYY-MM-DD format")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("must be a real calendar date")
    return value


def positive_int(value):
    # bool is a subclass of int in Python, so it is excluded explicitly.
    if type(value) is not int or value <= 0:
        raise ValueError("must be a positive integer")
    return value


def email(value):
    if not isinstance(value, str) or len(value) > 254 or not _EMAIL.match(value):
        raise ValueError("must be a valid email address")
    return value.lower()


_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d$")


def datetime_string(value):
    """A local date-time such as 2027-03-10T15:00."""
    if not isinstance(value, str) or not _DATETIME.match(value):
        raise ValueError("must be a date-time in YYYY-MM-DDTHH:MM format")
    date_string(value[:10])
    return value


def is_number(value):
    """A real JSON number: not a bool, and not Infinity or NaN (which Python's JSON parser accepts)."""
    return type(value) in (int, float) and math.isfinite(value)


def non_negative_number(value):
    if not is_number(value) or value < 0:
        raise ValueError("must be a number that is zero or greater")
    return value


def money(value):
    """A positive amount in dollars with at most two decimal places, returned in cents."""
    if not is_number(value) or value <= 0:
        raise ValueError("must be a number greater than zero")
    return to_cents(value)


def to_cents(value):
    cents = round(value * 100)
    if abs(cents - value * 100) > 1e-6:
        raise ValueError("must have at most two decimal places")
    return cents


def boolean(value):
    if type(value) is not bool:
        raise ValueError("must be true or false")
    return value


def id_list(value):
    """A non-empty list of distinct positive integer IDs."""
    if not isinstance(value, list) or not value:
        raise ValueError("must be a non-empty list of IDs")
    for item in value:
        positive_int(item)
    if len(set(value)) != len(value):
        raise ValueError("must not contain duplicates")
    return value


def one_of(options):
    def check(value):
        if value not in options:
            raise ValueError("must be one of: " + ", ".join(options))
        return value
    return check


def string_list(value):
    if not isinstance(value, list) or len(value) > 50:
        raise ValueError("must be a list of at most 50 strings")
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > 100:
            raise ValueError("must contain non-empty strings of at most 100 characters")
    return [item.strip() for item in value]


def obj(fields, required=()):
    """A nested JSON object with its own fields."""
    def check(value):
        if not isinstance(value, dict):
            raise ValueError("must be an object")
        try:
            return validate(value, fields, required)
        except ApiError as err:
            raise Invalid([(d["field"], d["issue"]) for d in err.details])
    return check


# Planning details any Trip Member can carry ------------------------------------

TRIP_PREFERENCE_FIELDS = {
    "food_preferences": string_list,
    "activity_preferences": string_list,
    "budget_preference": one_of(["Low", "Medium", "High"]),
    "notes": text(max_len=1000),
}

MEMBER_PROFILE_FIELDS = {
    "date_of_birth": nullable(date_string),
    "dietary_restrictions": string_list,
    "allergies": string_list,
    "accessibility_needs": string_list,
    "trip_preferences": nullable(obj(TRIP_PREFERENCE_FIELDS)),
}


def check_birth_date(dob, today):
    if dob and dob > today[:10]:
        raise bad_request("date_of_birth cannot be in the future.")
