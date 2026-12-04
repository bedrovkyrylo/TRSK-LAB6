from flask import request
from opentelemetry import trace

from app import user_client
from app.errors import ServiceError
from app.interceptors import current_token


def authenticate_request():
    header = request.headers.get("Authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    if not token:
        raise ServiceError(401, "unauthorized", "Authorization token is missing")
    current_token.set(token)
    identity = user_client.validate_token(token)
    if identity is None:
        raise ServiceError(401, "unauthorized", "Authorization token is invalid")
    span = trace.get_current_span()
    span.set_attribute("enduser.id", str(identity["id"]))
    span.set_attribute("enduser.role", identity["role"])
    return identity
