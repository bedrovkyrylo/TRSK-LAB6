import json
import logging

from app.grpc_gen import auth_pb2


def view_events(caplog):
    return [
        (record.levelname, record.getMessage())
        for record in caplog.records
        if record.name == "app.views"
    ]


def test_registration_and_login_events_are_logged(client, caplog):
    caplog.set_level(logging.INFO, logger="app")
    client.post("/register", json={"name": "ivan", "password": "StrongPass123"})
    client.post("/login", json={"name": "ivan", "password": "StrongPass123"})
    client.post("/login", json={"name": "ivan", "password": "wrong-password"})
    assert view_events(caplog) == [
        ("INFO", "user registered"),
        ("INFO", "login succeeded"),
        ("WARNING", "login failed"),
    ]
    failed = [r for r in caplog.records if r.getMessage() == "login failed"][0]
    assert failed.user_name == "ivan"


def test_duplicate_registration_is_logged_as_warning(client, caplog):
    client.post("/register", json={"name": "ivan", "password": "StrongPass123"})
    caplog.set_level(logging.INFO, logger="app")
    client.post("/register", json={"name": "ivan", "password": "StrongPass123"})
    assert view_events(caplog) == [
        ("WARNING", "registration rejected: name already taken")
    ]


def test_admin_actions_are_logged_with_actor(client, caplog, admin, ivan):
    caplog.set_level(logging.INFO, logger="app")
    client.patch(
        f"/user/{ivan['id']}/role",
        headers=admin["headers"],
        json={"role": "auditor"},
    )
    client.delete(f"/user/{ivan['id']}", headers=admin["headers"])
    changed, deleted = [r for r in caplog.records if r.name == "app.views"]
    assert changed.getMessage() == "user role changed"
    assert (changed.user_id, changed.role, changed.actor_id) == (
        ivan["id"],
        "auditor",
        admin["id"],
    )
    assert deleted.getMessage() == "user deleted"
    assert (deleted.user_id, deleted.actor_id) == (ivan["id"], admin["id"])


def test_token_validation_is_logged(grpc_stub, caplog, ivan):
    caplog.set_level(logging.INFO, logger="app")
    grpc_stub.ValidateToken(auth_pb2.ValidateTokenRequest(token=ivan["token"]))
    grpc_stub.ValidateToken(auth_pb2.ValidateTokenRequest(token="garbage"))
    events = [
        (record.levelname, record.getMessage())
        for record in caplog.records
        if record.name == "app.grpc_server"
    ]
    assert events == [
        ("INFO", "token validated"),
        ("WARNING", "token validation failed"),
    ]
    validated = [r for r in caplog.records if r.getMessage() == "token validated"][0]
    assert (validated.user_id, validated.role) == (ivan["id"], "user")


def test_credentials_never_reach_the_logs(client, grpc_stub, caplog):
    caplog.set_level(logging.INFO)
    client.post("/register", json={"name": "ivan", "password": "StrongPass123"})
    login = client.post("/login", json={"name": "ivan", "password": "StrongPass123"})
    token = login.json["access_token"]
    client.post("/login", json={"name": "ivan", "password": "wrong-password"})
    grpc_stub.ValidateToken(auth_pb2.ValidateTokenRequest(token=token))
    rendered = " ".join(
        json.dumps(record.__dict__, default=str) for record in caplog.records
    )
    for secret in ("StrongPass123", "wrong-password", token, "$argon2"):
        assert secret not in rendered
