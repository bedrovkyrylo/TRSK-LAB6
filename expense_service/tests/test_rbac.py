def create_global_category(client, admin, name="Food"):
    response = client.post(
        "/category/global", headers=admin["headers"], json={"name": name}
    )
    assert response.status_code == 201
    return response.json["id"]


def create_personal_category(client, owner, name="Hobby"):
    response = client.post(
        "/category", headers=owner["headers"], json={"name": name}
    )
    assert response.status_code == 201
    return response.json["id"]


def create_record(client, owner, category_id, amount=100):
    response = client.post(
        "/record",
        headers=owner["headers"],
        json={"category_id": category_id, "amount": amount},
    )
    assert response.status_code == 201
    return response.json["id"]


def test_user_creates_personal_category(client, ivan):
    response = client.post(
        "/category", headers=ivan["headers"], json={"name": "Hobby"}
    )
    assert response.status_code == 201
    assert response.json["user_id"] == ivan["id"]


def test_user_cannot_create_category_for_someone_else(client, ivan, olena):
    response = client.post(
        "/category",
        headers=ivan["headers"],
        json={"name": "Hobby", "user_id": olena["id"]},
    )
    assert response.status_code == 404


def test_user_cannot_create_global_category_with_null_owner(client, ivan):
    response = client.post(
        "/category",
        headers=ivan["headers"],
        json={"name": "Hobby", "user_id": None},
    )
    assert response.status_code == 400


def test_only_admin_creates_global_categories(client, ivan, auditor, admin):
    for who in (ivan, auditor):
        response = client.post(
            "/category/global", headers=who["headers"], json={"name": "Food"}
        )
        assert response.status_code == 403
    response = client.post(
        "/category/global", headers=admin["headers"], json={"name": "Food"}
    )
    assert response.status_code == 201
    assert response.json["user_id"] is None


def test_auditor_cannot_create_personal_category(client, auditor):
    response = client.post(
        "/category", headers=auditor["headers"], json={"name": "Hobby"}
    )
    assert response.status_code == 403


def test_admin_creates_category_for_any_user(client, admin, ivan):
    response = client.post(
        "/category",
        headers=admin["headers"],
        json={"name": "Hobby", "user_id": ivan["id"]},
    )
    assert response.status_code == 201
    assert response.json["user_id"] == ivan["id"]


def test_category_visibility_by_role(client, admin, ivan, olena, auditor):
    shared = create_global_category(client, admin)
    ivan_own = create_personal_category(client, ivan, "Hobby")
    olena_own = create_personal_category(client, olena, "Gifts")

    def ids(who, query=""):
        response = client.get(f"/category{query}", headers=who["headers"])
        assert response.status_code == 200
        return {item["id"] for item in response.json}

    assert ids(ivan) == {shared, ivan_own}
    assert ids(olena) == {shared, olena_own}
    assert ids(auditor) == {shared, ivan_own, olena_own}
    assert ids(admin, f"?user_id={ivan['id']}") == {shared, ivan_own}


def test_user_cannot_list_categories_of_another_user(client, ivan, olena):
    response = client.get(
        f"/category?user_id={olena['id']}", headers=ivan["headers"]
    )
    assert response.status_code == 404


def test_category_deletion_rules(client, admin, ivan, olena, auditor):
    shared = create_global_category(client, admin)
    ivan_own = create_personal_category(client, ivan)
    assert client.delete(
        f"/category/{shared}", headers=ivan["headers"]
    ).status_code == 403
    assert client.delete(
        f"/category/{ivan_own}", headers=olena["headers"]
    ).status_code == 404
    assert client.delete(
        f"/category/{ivan_own}", headers=auditor["headers"]
    ).status_code == 403
    assert client.delete(
        f"/category/{ivan_own}", headers=ivan["headers"]
    ).status_code == 204
    assert client.delete(
        f"/category/{shared}", headers=admin["headers"]
    ).status_code == 204
    assert client.delete(
        f"/category/{shared}", headers=admin["headers"]
    ).status_code == 404


def test_user_creates_record_for_self(client, admin, ivan):
    category_id = create_global_category(client, admin)
    response = client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": category_id, "amount": 100},
    )
    assert response.status_code == 201
    assert response.json["user_id"] == ivan["id"]
    assert response.json["amount"] == 100.0


def test_user_cannot_create_record_for_someone_else(client, admin, ivan, olena):
    category_id = create_global_category(client, admin)
    response = client.post(
        "/record",
        headers=ivan["headers"],
        json={"user_id": olena["id"], "category_id": category_id, "amount": 10},
    )
    assert response.status_code == 404


def test_auditor_cannot_create_record(client, admin, auditor):
    category_id = create_global_category(client, admin)
    response = client.post(
        "/record",
        headers=auditor["headers"],
        json={"category_id": category_id, "amount": 10},
    )
    assert response.status_code == 403


def test_admin_creates_record_for_any_user(client, admin, ivan):
    category_id = create_global_category(client, admin)
    response = client.post(
        "/record",
        headers=admin["headers"],
        json={"user_id": ivan["id"], "category_id": category_id, "amount": 10},
    )
    assert response.status_code == 201
    assert response.json["user_id"] == ivan["id"]


def test_record_cannot_use_foreign_personal_category(client, ivan, olena):
    ivan_own = create_personal_category(client, ivan)
    response = client.post(
        "/record",
        headers=olena["headers"],
        json={"category_id": ivan_own, "amount": 10},
    )
    assert response.status_code == 404


def test_record_access_rules(client, admin, ivan, olena, auditor):
    category_id = create_global_category(client, admin)
    record_id = create_record(client, ivan, category_id)
    url = f"/record/{record_id}"

    assert client.get(url, headers=ivan["headers"]).status_code == 200
    assert client.get(url, headers=auditor["headers"]).status_code == 200
    assert client.get(url, headers=admin["headers"]).status_code == 200
    assert client.get(url, headers=olena["headers"]).status_code == 404

    assert client.delete(url, headers=olena["headers"]).status_code == 404
    assert client.delete(url, headers=auditor["headers"]).status_code == 403
    assert client.delete(url, headers=admin["headers"]).status_code == 204
    assert client.get(url, headers=admin["headers"]).status_code == 404


def test_user_deletes_own_record(client, admin, ivan):
    category_id = create_global_category(client, admin)
    record_id = create_record(client, ivan, category_id)
    response = client.delete(f"/record/{record_id}", headers=ivan["headers"])
    assert response.status_code == 204


def test_record_filtering_by_role(client, admin, ivan, olena, auditor):
    category_id = create_global_category(client, admin)
    create_record(client, ivan, category_id, 10)
    create_record(client, olena, category_id, 20)

    def count(who, query):
        response = client.get(f"/record{query}", headers=who["headers"])
        assert response.status_code == 200
        return len(response.json)

    assert count(ivan, f"?category_id={category_id}") == 1
    assert count(ivan, f"?user_id={ivan['id']}") == 1
    assert count(auditor, f"?category_id={category_id}") == 2
    assert count(auditor, f"?user_id={olena['id']}") == 1
    assert count(admin, f"?user_id={ivan['id']}&category_id={category_id}") == 1


def test_user_cannot_filter_records_of_another_user(client, ivan, olena):
    response = client.get(f"/record?user_id={olena['id']}", headers=ivan["headers"])
    assert response.status_code == 404
