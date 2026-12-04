import os

import grpc
from opentelemetry.instrumentation.grpc import client_interceptor

from app.errors import ServiceError
from app.grpc_gen import auth_pb2, auth_pb2_grpc
from app.interceptors import AuthMetadataClientInterceptor

TIMEOUT_SECONDS = 3

_stub = None


def _get_stub():
    global _stub
    if _stub is None:
        channel = grpc.insecure_channel(os.environ["USER_SERVICE_GRPC_ADDR"])
        channel = grpc.intercept_channel(
            channel, client_interceptor(), AuthMetadataClientInterceptor()
        )
        _stub = auth_pb2_grpc.AuthServiceStub(channel)
    return _stub


def _unavailable():
    return ServiceError(
        503, "service_unavailable", "User service is unavailable"
    )


def validate_token(token):
    try:
        response = _get_stub().ValidateToken(
            auth_pb2.ValidateTokenRequest(token=token),
            timeout=TIMEOUT_SECONDS,
        )
    except grpc.RpcError:
        raise _unavailable() from None
    if not response.is_valid:
        return None
    return {"id": int(response.user_id), "role": response.roles[0]}


def get_user(user_id):
    try:
        response = _get_stub().GetUser(
            auth_pb2.GetUserRequest(user_id=user_id),
            timeout=TIMEOUT_SECONDS,
        )
    except grpc.RpcError as error:
        code = error.code()
        if code == grpc.StatusCode.PERMISSION_DENIED:
            raise ServiceError(
                403, "forbidden", "Access denied: insufficient privileges"
            ) from None
        if code == grpc.StatusCode.UNAUTHENTICATED:
            raise ServiceError(
                401, "unauthorized", "Authorization token is invalid"
            ) from None
        raise _unavailable() from None
    if not response.exists:
        return None
    return {"id": response.user_id, "name": response.name, "role": response.role}
