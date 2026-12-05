import logging
import os
import time

import grpc

from app import metrics
from app.errors import ServiceError
from app.grpc_gen import auth_pb2, auth_pb2_grpc
from app.interceptors import AuthMetadataClientInterceptor, TracingClientInterceptor

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 3

_stub = None


def _get_stub():
    global _stub
    if _stub is None:
        channel = grpc.insecure_channel(os.environ["USER_SERVICE_GRPC_ADDR"])
        channel = grpc.intercept_channel(
            channel, TracingClientInterceptor(), AuthMetadataClientInterceptor()
        )
        _stub = auth_pb2_grpc.AuthServiceStub(channel)
    return _stub


def _unavailable():
    return ServiceError(
        503, "service_unavailable", "User service is unavailable"
    )


def _observe(grpc_method, started, outcome):
    metrics.record_user_service_call(
        grpc_method, outcome, time.perf_counter() - started
    )


def validate_token(token):
    started = time.perf_counter()
    try:
        response = _get_stub().ValidateToken(
            auth_pb2.ValidateTokenRequest(token=token),
            timeout=TIMEOUT_SECONDS,
        )
    except grpc.RpcError as error:
        _observe("ValidateToken", started, error.code().name.lower())
        logger.warning(
            "user service call failed",
            extra={"grpc_method": "ValidateToken", "grpc_code": error.code().name},
        )
        raise _unavailable() from None
    _observe("ValidateToken", started, "ok")
    if not response.is_valid:
        return None
    return {"id": int(response.user_id), "role": response.roles[0]}


def get_user(user_id):
    started = time.perf_counter()
    try:
        response = _get_stub().GetUser(
            auth_pb2.GetUserRequest(user_id=user_id),
            timeout=TIMEOUT_SECONDS,
        )
    except grpc.RpcError as error:
        code = error.code()
        _observe("GetUser", started, code.name.lower())
        if code == grpc.StatusCode.PERMISSION_DENIED:
            raise ServiceError(
                403, "forbidden", "Access denied: insufficient privileges"
            ) from None
        if code == grpc.StatusCode.UNAUTHENTICATED:
            raise ServiceError(
                401, "unauthorized", "Authorization token is invalid"
            ) from None
        logger.warning(
            "user service call failed",
            extra={"grpc_method": "GetUser", "grpc_code": code.name},
        )
        raise _unavailable() from None
    _observe("GetUser", started, "ok")
    if not response.exists:
        return None
    return {"id": response.user_id, "name": response.name, "role": response.role}
