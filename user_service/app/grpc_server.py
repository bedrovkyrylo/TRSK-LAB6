import logging
import os
from concurrent import futures

import grpc
from flask_jwt_extended import decode_token
from flask_jwt_extended.exceptions import JWTExtendedException
from jwt.exceptions import PyJWTError
from opentelemetry.instrumentation.grpc import server_interceptor

from app import metrics
from app.auth import ROLE_ADMIN, ROLE_AUDITOR
from app.grpc_gen import auth_pb2, auth_pb2_grpc
from app.interceptors import RBACServerInterceptor
from app.models import UserModel, db
from app.views import app

logger = logging.getLogger(__name__)

METHOD_ROLES = {
    "/auth.AuthService/GetUser": (ROLE_ADMIN, ROLE_AUDITOR),
}

_server = None


def resolve_identity(token):
    if not token:
        return None
    with app.app_context():
        try:
            claims = decode_token(token)
            user_id = int(claims["sub"])
        except (PyJWTError, JWTExtendedException, KeyError, ValueError):
            return None
        user = db.session.get(UserModel, user_id)
        if user is None:
            return None
        return {"id": user.id, "name": user.name, "role": user.role}


class AuthServicer(auth_pb2_grpc.AuthServiceServicer):
    def ValidateToken(self, request, context):
        token = request.token.removeprefix("Bearer ").strip()
        identity = resolve_identity(token)
        if identity is None:
            metrics.record_token_validation("invalid")
            logger.warning("token validation failed")
            return auth_pb2.ValidateTokenResponse(is_valid=False)
        metrics.record_token_validation("valid")
        logger.info(
            "token validated",
            extra={"user_id": identity["id"], "role": identity["role"]},
        )
        return auth_pb2.ValidateTokenResponse(
            is_valid=True,
            user_id=str(identity["id"]),
            roles=[identity["role"]],
        )

    def GetUser(self, request, context):
        with app.app_context():
            user = db.session.get(UserModel, request.user_id)
            logger.info(
                "user lookup",
                extra={
                    "requested_user_id": request.user_id,
                    "found": user is not None,
                },
            )
            if user is None:
                return auth_pb2.GetUserResponse(exists=False)
            return auth_pb2.GetUserResponse(
                exists=True,
                user_id=user.id,
                name=user.name,
                role=user.role,
            )


def start_grpc_server():
    global _server
    port = os.environ.get("GRPC_PORT", "50051")
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=8),
        interceptors=[
            server_interceptor(),
            RBACServerInterceptor(METHOD_ROLES, resolve_identity),
        ],
    )
    auth_pb2_grpc.add_AuthServiceServicer_to_server(AuthServicer(), server)
    server.add_insecure_port(f"[::]:{port}")
    server.start()
    _server = server
    return server
