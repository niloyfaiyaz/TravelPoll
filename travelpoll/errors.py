"""API errors.

Every failure is returned as:
    { "success": false, "errorCode", "errorMessage", "httpStatusCode", "httpStatusMessage", "details"? }
errorCode is for programs to check; errorMessage is for people to read.
"""

from http import HTTPStatus


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self):
        body = {
            "success": False,
            "errorCode": self.code,
            "errorMessage": self.message,
            "httpStatusCode": self.status,
            "httpStatusMessage": HTTPStatus(self.status).phrase,
        }
        if self.details is not None:
            body["details"] = self.details
        return body


def bad_request(message, details=None, code="VALIDATION_ERROR"):
    return ApiError(400, code, message, details)


def unauthorized(message, code="UNAUTHENTICATED"):
    return ApiError(401, code, message)


def forbidden(message, code="FORBIDDEN"):
    return ApiError(403, code, message)


def not_found(resource):
    """For example not_found("Trip Member") gives TRIP_MEMBER_NOT_FOUND."""
    return ApiError(404, resource.upper().replace(" ", "_") + "_NOT_FOUND", f"{resource} not found.")


def conflict(code, message, details=None):
    return ApiError(409, code, message, details)


def unprocessable(code, message, details=None):
    return ApiError(422, code, message, details)
