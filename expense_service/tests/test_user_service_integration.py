import pytest

from app import user_client

PROTECTED = [
    ("get", "/category"),
    ("post", "/category"),
    ("post", "/category/global"),
    ("delete", "/category/1"),
    ("post", "/record"),
    ("get", "/record/1"),
    ("delete", "/record/1"),
    ("get", "/record?user_id=1"),
]


def create_global_category(client, admin):
    response = client.post(
        "/category/global", headers=admin["headers"], json={"name": "Food"}
    )
    assert response.status_code == 201
    return response.json["id"]


@pytest.mark.parametrize("method, url", PROTECTED)
def test_endpoints_require_token(client, method, url):
    response = getattr(client, method)(url)
    assert response.status_code == 401
    assert response.json["error"] == "unauthorized"


@pytest.mark.parametrize("method, url", PROTECTED)
def test_unknown_token_is_rejected(client, method, url):
    response = getattr(client, method)(
        url, headers={"Authorization": "Bearer unknown-token"}
    )
    assert response.status_code == 401


def test_non_bearer_authorization_header_is_rejected(client, ivan):
    response = client.get(
        "/category", headers={"Authorization": f"Basic {ivan['token']}"}
    )
    assert response.status_code == 401
    assert "missing" in response.json["message"]


def test_token_is_forwarded_in_grpc_metadata(client, auth_server, admin, ivan):
    category_id = create_global_category(client, admin)
    response = client.post(
        "/record",
        headers=admin["headers"],
        json={"user_id": ivan["id"], "category_id": category_id, "amount": 10},
    )
    assert response.status_code == 201
    expected = f"Bearer {admin['token']}"
    lookups = auth_server.calls_to("GetUser")
    assert len(lookups) == 1
    assert lookups[0]["authorization"] == expected
    assert all(
        metadata["authorization"] == expected
        for metadata in auth_server.calls_to("ValidateToken")
    )


def test_regular_user_requests_do_not_look_up_users(client, auth_server, ivan):
    category = client.post(
        "/category", headers=ivan["headers"], json={"name": "Hobby"}
    )
    response = client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": category.json["id"], "amount": 10},
    )
    assert response.status_code == 201
    assert auth_server.calls_to("GetUser") == []


def test_admin_record_for_unknown_user_returns_not_found(client, admin):
    category_id = create_global_category(client, admin)
    response = client.post(
        "/record",
        headers=admin["headers"],
        json={"user_id": 999, "category_id": category_id, "amount": 10},
    )
    assert response.status_code == 404
    assert response.json["message"] == "User 999 not found"


def test_token_of_deleted_user_is_rejected(client, auth_server, ivan):
    auth_server.remove_user(ivan["id"])
    response = client.get("/category", headers=ivan["headers"])
    assert response.status_code == 401


def test_role_change_applies_immediately(client, auth_server, ivan):
    payload = {"name": "Food"}
    before = client.post("/category/global", headers=ivan["headers"], json=payload)
    assert before.status_code == 403
    auth_server.set_role(ivan["id"], "admin")
    after = client.post("/category/global", headers=ivan["headers"], json=payload)
    assert after.status_code == 201


def test_records_of_deleted_user_remain_available_to_admin(
    client, auth_server, admin, ivan
):
    category_id = create_global_category(client, admin)
    created = client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": category_id, "amount": 10},
    )
    auth_server.remove_user(ivan["id"])
    response = client.get(f"/record/{created.json['id']}", headers=admin["headers"])
    assert response.status_code == 200
    assert response.json["user_id"] == ivan["id"]


def test_unavailable_user_service_returns_503(client, ivan, monkeypatch):
    monkeypatch.setattr(user_client, "_stub", None)
    monkeypatch.setenv("USER_SERVICE_GRPC_ADDR", "127.0.0.1:1")
    response = client.get("/category", headers=ivan["headers"])
    assert response.status_code == 503
    assert response.json["error"] == "service_unavailable"
