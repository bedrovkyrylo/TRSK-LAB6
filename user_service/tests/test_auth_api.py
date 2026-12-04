from datetime import timedelta

import jwt
from flask_jwt_extended import create_access_token, decode_token

from app.models import UserModel


def register(client, name="ivan", password="StrongPass123", **extra):
    return client.post(
        "/register", json={"name": name, "password": password, **extra}
    )


def test_register_creates_user_with_default_role(client):
    response = register(client)
    assert response.status_code == 201
    assert response.json["name"] == "ivan"
    assert response.json["role"] == "user"
    assert "password" not in response.json
    assert "password_hash" not in response.json


def test_register_stores_argon2_hash(client, flask_app):
    register(client)
    with flask_app.app_context():
        user = UserModel.query.filter_by(name="ivan").one()
        assert user.password_hash.startswith("$argon2id$")
        assert "StrongPass123" not in user.password_hash


def test_register_rejects_duplicate_name(client):
    register(client)
    response = register(client)
    assert response.status_code == 409
    assert response.json["error"] == "conflict"


def test_register_cannot_choose_role(client):
    response = register(client, role="admin")
    assert response.status_code == 400
    assert "role" in response.json["errors"]


def test_register_validates_fields(client):
    empty = client.post("/register", json={})
    assert empty.status_code == 400
    assert set(empty.json["errors"]) == {"name", "password"}
    short = register(client, password="short")
    assert short.status_code == 400
    assert "password" in short.json["errors"]


def test_login_returns_token_with_role_claims(client, flask_app):
    registered = register(client)
    response = client.post(
        "/login", json={"name": "ivan", "password": "StrongPass123"}
    )
    assert response.status_code == 200
    assert response.json["token_type"] == "Bearer"
    with flask_app.app_context():
        claims = decode_token(response.json["access_token"])
    assert claims["sub"] == str(registered.json["id"])
    assert claims["roles"] == ["user"]


def test_login_does_not_reveal_which_credential_is_wrong(client):
    register(client)
    wrong = client.post(
        "/login", json={"name": "ivan", "password": "wrong-password"}
    )
    unknown = client.post(
        "/login", json={"name": "nobody", "password": "StrongPass123"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json == unknown.json


def test_login_validates_body(client):
    response = client.post("/login", json={})
    assert response.status_code == 400


def test_protected_endpoint_requires_token(client):
    response = client.get("/users")
    assert response.status_code == 401
    assert response.json["error"] == "unauthorized"


def test_malformed_token_is_rejected(client):
    response = client.get("/users", headers={"Authorization": "Bearer not-a-token"})
    assert response.status_code == 401


def test_expired_token_is_rejected(client, flask_app, ivan):
    with flask_app.app_context():
        token = create_access_token(
            identity=str(ivan["id"]),
            additional_claims={"roles": ["user"]},
            expires_delta=timedelta(seconds=-1),
        )
    response = client.get("/users", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert "expired" in response.json["message"]


def test_token_signed_with_foreign_key_is_rejected(client):
    forged = jwt.encode(
        {"sub": "1", "roles": ["admin"]},
        "another-secret-key-0123456789abcdef0123",
        algorithm="HS256",
    )
    response = client.get("/users", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
