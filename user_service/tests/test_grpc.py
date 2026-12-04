from datetime import timedelta

import grpc
import jwt
import pytest
from flask_jwt_extended import create_access_token

from app.grpc_gen import auth_pb2
from app.interceptors import bearer_token


def metadata(user):
    return (("authorization", f"Bearer {user['token']}"),)


def validate(stub, token):
    return stub.ValidateToken(auth_pb2.ValidateTokenRequest(token=token))


def get_user(stub, user_id, **kwargs):
    return stub.GetUser(auth_pb2.GetUserRequest(user_id=user_id), **kwargs)


def test_bearer_token_extracts_value():
    assert bearer_token([("authorization", "Bearer abc")]) == "abc"
    assert bearer_token([("authorization", "bearer abc")]) == "abc"


def test_bearer_token_ignores_other_schemes_and_missing_header():
    assert bearer_token([("authorization", "Basic abc")]) is None
    assert bearer_token([("other", "value")]) is None
    assert bearer_token([]) is None


def test_validate_token_returns_identity(grpc_stub, ivan):
    response = validate(grpc_stub, ivan["token"])
    assert response.is_valid is True
    assert response.user_id == str(ivan["id"])
    assert list(response.roles) == ["user"]


def test_validate_token_accepts_bearer_prefix(grpc_stub, admin):
    response = validate(grpc_stub, f"Bearer {admin['token']}")
    assert response.is_valid is True
    assert list(response.roles) == ["admin"]


@pytest.mark.parametrize("token", ["garbage", ""])
def test_validate_token_rejects_invalid_tokens(grpc_stub, token):
    response = validate(grpc_stub, token)
    assert response.is_valid is False
    assert response.user_id == ""
    assert list(response.roles) == []


def test_validate_token_rejects_expired_token(grpc_stub, flask_app, ivan):
    with flask_app.app_context():
        token = create_access_token(
            identity=str(ivan["id"]),
            additional_claims={"roles": ["user"]},
            expires_delta=timedelta(seconds=-1),
        )
    assert validate(grpc_stub, token).is_valid is False


def test_validate_token_rejects_foreign_signature(grpc_stub, ivan):
    forged = jwt.encode(
        {"sub": str(ivan["id"]), "roles": ["admin"]},
        "another-secret-key-0123456789abcdef0123",
        algorithm="HS256",
    )
    assert validate(grpc_stub, forged).is_valid is False


def test_validate_token_rejects_user_that_no_longer_exists(
    grpc_stub, client, admin, ivan
):
    client.delete(f"/user/{ivan['id']}", headers=admin["headers"])
    assert validate(grpc_stub, ivan["token"]).is_valid is False


def test_validate_token_uses_current_role_from_database(
    grpc_stub, client, admin, ivan
):
    client.patch(
        f"/user/{ivan['id']}/role",
        headers=admin["headers"],
        json={"role": "auditor"},
    )
    response = validate(grpc_stub, ivan["token"])
    assert response.is_valid is True
    assert list(response.roles) == ["auditor"]


def test_get_user_returns_existing_user_to_admin(grpc_stub, admin, ivan):
    response = get_user(grpc_stub, ivan["id"], metadata=metadata(admin))
    assert response.exists is True
    assert response.user_id == ivan["id"]
    assert response.name == "ivan"
    assert response.role == "user"


def test_get_user_is_allowed_for_auditor(grpc_stub, auditor, ivan):
    response = get_user(grpc_stub, ivan["id"], metadata=metadata(auditor))
    assert response.exists is True


def test_get_user_reports_missing_user(grpc_stub, admin):
    response = get_user(grpc_stub, 999, metadata=metadata(admin))
    assert response.exists is False


def test_get_user_is_denied_for_regular_user(grpc_stub, ivan):
    with pytest.raises(grpc.RpcError) as error:
        get_user(grpc_stub, ivan["id"], metadata=metadata(ivan))
    assert error.value.code() == grpc.StatusCode.PERMISSION_DENIED


def test_get_user_requires_token(grpc_stub, ivan):
    with pytest.raises(grpc.RpcError) as error:
        get_user(grpc_stub, ivan["id"])
    assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED


def test_get_user_rejects_garbage_token(grpc_stub, ivan):
    with pytest.raises(grpc.RpcError) as error:
        get_user(
            grpc_stub,
            ivan["id"],
            metadata=(("authorization", "Bearer garbage"),),
        )
    assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED


def test_get_user_rejects_token_of_deleted_user(
    grpc_stub, client, admin, auditor, ivan
):
    client.delete(f"/user/{auditor['id']}", headers=admin["headers"])
    with pytest.raises(grpc.RpcError) as error:
        get_user(grpc_stub, ivan["id"], metadata=metadata(auditor))
    assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED
