import pytest


@pytest.mark.parametrize(
    "method, url",
    [
        ("get", "/users"),
        ("get", "/user/1"),
        ("delete", "/user/1"),
        ("patch", "/user/1/role"),
    ],
)
def test_user_endpoints_require_token(client, method, url):
    response = getattr(client, method)(url)
    assert response.status_code == 401
    assert response.json["error"] == "unauthorized"


def test_user_cannot_list_users(client, ivan):
    assert client.get("/users", headers=ivan["headers"]).status_code == 403


def test_auditor_and_admin_can_list_users(client, auditor, admin, ivan):
    for who in (auditor, admin):
        response = client.get("/users", headers=who["headers"])
        assert response.status_code == 200
        assert len(response.json) == 3
        assert all("password_hash" not in item for item in response.json)


def test_user_sees_only_own_profile(client, ivan, olena):
    own = client.get(f"/user/{ivan['id']}", headers=ivan["headers"])
    other = client.get(f"/user/{olena['id']}", headers=ivan["headers"])
    assert own.status_code == 200
    assert other.status_code == 404


def test_auditor_and_admin_see_any_profile(client, auditor, admin, ivan):
    for who in (auditor, admin):
        response = client.get(f"/user/{ivan['id']}", headers=who["headers"])
        assert response.status_code == 200


def test_only_admin_deletes_users(client, ivan, olena, auditor, admin):
    for who in (ivan, auditor):
        response = client.delete(f"/user/{olena['id']}", headers=who["headers"])
        assert response.status_code == 403
    deleted = client.delete(f"/user/{olena['id']}", headers=admin["headers"])
    assert deleted.status_code == 204
    gone = client.get(f"/user/{olena['id']}", headers=admin["headers"])
    assert gone.status_code == 404


def test_only_admin_changes_roles(client, ivan, olena, auditor, admin):
    for who in (ivan, auditor):
        response = client.patch(
            f"/user/{olena['id']}/role",
            headers=who["headers"],
            json={"role": "auditor"},
        )
        assert response.status_code == 403
    response = client.patch(
        f"/user/{olena['id']}/role",
        headers=admin["headers"],
        json={"role": "auditor"},
    )
    assert response.status_code == 200
    assert response.json["role"] == "auditor"


def test_role_change_validates_input(client, admin, ivan):
    invalid = client.patch(
        f"/user/{ivan['id']}/role",
        headers=admin["headers"],
        json={"role": "superuser"},
    )
    assert invalid.status_code == 400
    assert "role" in invalid.json["errors"]
    missing = client.patch(
        "/user/99999/role", headers=admin["headers"], json={"role": "user"}
    )
    assert missing.status_code == 404


def test_new_role_applies_after_login(client, admin, ivan, password):
    client.patch(
        f"/user/{ivan['id']}/role",
        headers=admin["headers"],
        json={"role": "auditor"},
    )
    login = client.post("/login", json={"name": "ivan", "password": password})
    token = login.json["access_token"]
    response = client.get("/users", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
