import pytest

FILTER_ERROR = {
    "error": "invalid_request",
    "message": (
        "At least one query parameter ('user_id' or 'category_id') "
        "is required for filtration"
    ),
}


def test_category_name_is_trimmed(client, ivan):
    response = client.post(
        "/category", headers=ivan["headers"], json={"name": "  Hobby  "}
    )
    assert response.status_code == 201
    assert response.json["name"] == "Hobby"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": ""},
        {"name": "   "},
        {"name": 123},
        {"name": "x" * 101},
        {"name": "Hobby", "role": "admin"},
    ],
)
def test_category_rejects_invalid_payloads(client, ivan, payload):
    response = client.post("/category", headers=ivan["headers"], json=payload)
    assert response.status_code == 400
    assert response.json["error"] == "invalid_request"
    assert "errors" in response.json


def test_category_rejects_non_json_body(client, ivan):
    response = client.post(
        "/category",
        headers=ivan["headers"],
        data="not json",
        content_type="application/json",
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    "payload, field",
    [
        ({"amount": 10}, "category_id"),
        ({"category_id": 1}, "amount"),
        ({"category_id": 1, "amount": -5}, "amount"),
        ({"category_id": 1, "amount": 0}, "amount"),
        ({"category_id": 1, "amount": "many"}, "amount"),
        ({"category_id": 1, "amount": 10000000000}, "amount"),
        ({"category_id": "1", "amount": 10}, "category_id"),
        ({"user_id": "1", "category_id": 1, "amount": 10}, "user_id"),
    ],
)
def test_record_rejects_invalid_payloads(client, ivan, payload, field):
    response = client.post("/record", headers=ivan["headers"], json=payload)
    assert response.status_code == 400
    assert field in response.json["errors"]


def test_record_with_missing_category_returns_not_found(client, ivan):
    response = client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": 999, "amount": 10},
    )
    assert response.status_code == 404


def test_record_amount_keeps_decimal_value(client, admin, ivan):
    category = client.post(
        "/category/global", headers=admin["headers"], json={"name": "Food"}
    )
    response = client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": category.json["id"], "amount": 150.5},
    )
    assert response.status_code == 201
    assert response.json["amount"] == 150.5


def test_record_filter_requires_a_parameter(client, ivan, auditor, admin):
    for who in (ivan, auditor, admin):
        response = client.get("/record", headers=who["headers"])
        assert response.status_code == 400
        assert response.json == FILTER_ERROR


def test_record_filter_ignores_unknown_parameters(client, ivan):
    response = client.get("/record?foo=1", headers=ivan["headers"])
    assert response.status_code == 400
    assert response.json == FILTER_ERROR


def test_record_filter_rejects_non_integer_values(client, ivan):
    response = client.get("/record?user_id=abc", headers=ivan["headers"])
    assert response.status_code == 400
    assert "user_id" in response.json["errors"]
