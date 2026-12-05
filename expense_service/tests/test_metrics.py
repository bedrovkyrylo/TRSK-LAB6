import pytest

from app import metrics, user_client
from app.telemetry import AMOUNT_BUCKETS, DURATION_BUCKETS


def make_global_category(client, admin):
    response = client.post(
        "/category/global", headers=admin["headers"], json={"name": "Food"}
    )
    assert response.status_code == 201
    return response.json["id"]


def test_record_creation_updates_counter_and_amount_histogram(
    client, counter_value, histogram_stats, admin, ivan
):
    category_id = make_global_category(client, admin)
    created = counter_value("expense.records.created", role="user")
    before = histogram_stats("expense.record.amount")
    response = client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": category_id, "amount": 150.5},
    )
    assert response.status_code == 201
    assert counter_value("expense.records.created", role="user") - created == 1
    after = histogram_stats("expense.record.amount")
    assert after["count"] - before["count"] == 1
    assert after["sum"] - before["sum"] == pytest.approx(150.5)


def test_records_created_by_admin_are_counted_separately(
    client, counter_value, admin, ivan
):
    category_id = make_global_category(client, admin)
    by_admin = counter_value("expense.records.created", role="admin")
    by_user = counter_value("expense.records.created", role="user")
    response = client.post(
        "/record",
        headers=admin["headers"],
        json={"user_id": ivan["id"], "category_id": category_id, "amount": 10},
    )
    assert response.status_code == 201
    assert counter_value("expense.records.created", role="admin") - by_admin == 1
    assert counter_value("expense.records.created", role="user") == by_user


def test_rejected_record_is_not_counted(client, counter_value, ivan):
    before = counter_value("expense.records.created", role="user")
    response = client.post(
        "/record", headers=ivan["headers"], json={"category_id": 1, "amount": -5}
    )
    assert response.status_code == 400
    assert counter_value("expense.records.created", role="user") == before


def test_category_and_deletion_counters(client, counter_value, admin, ivan):
    shared = counter_value("expense.categories.created", scope="global")
    personal = counter_value("expense.categories.created", scope="personal")
    deleted = counter_value("expense.records.deleted", role="user")
    category_id = make_global_category(client, admin)
    client.post("/category", headers=ivan["headers"], json={"name": "Hobby"})
    record = client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": category_id, "amount": 10},
    )
    client.delete(f"/record/{record.json['id']}", headers=ivan["headers"])
    assert counter_value("expense.categories.created", scope="global") - shared == 1
    assert counter_value("expense.categories.created", scope="personal") - personal == 1
    assert counter_value("expense.records.deleted", role="user") - deleted == 1


def test_jsonrpc_calls_are_counted_by_method_and_outcome(
    client, counter_value, admin, ivan
):
    category_id = make_global_category(client, admin)

    def counts():
        return (
            counter_value(
                "expense.jsonrpc.requests", method="create_record", outcome="success"
            ),
            counter_value(
                "expense.jsonrpc.requests", method="get_record", outcome="error"
            ),
            counter_value(
                "expense.jsonrpc.requests", method="unknown", outcome="error"
            ),
        )

    before = counts()
    payload = [
        {
            "jsonrpc": "2.0",
            "method": "create_record",
            "params": {"category_id": category_id, "amount": 10},
            "id": 1,
        },
        {"jsonrpc": "2.0", "method": "get_record", "params": {"record_id": 999}, "id": 2},
        {"jsonrpc": "2.0", "method": "no_such_method", "id": 3},
        {"foo": "bar"},
    ]
    assert client.post("/rpc", headers=ivan["headers"], json=payload).status_code == 200
    after = counts()
    assert [a - b for a, b in zip(after, before)] == [1, 1, 1]


def test_user_service_calls_are_timed(client, histogram_stats, admin, ivan):
    category_id = make_global_category(client, admin)
    validate = histogram_stats(
        "expense.user_service.call.duration", grpc_method="ValidateToken", outcome="ok"
    )
    lookup = histogram_stats(
        "expense.user_service.call.duration", grpc_method="GetUser", outcome="ok"
    )
    response = client.post(
        "/record",
        headers=admin["headers"],
        json={"user_id": ivan["id"], "category_id": category_id, "amount": 10},
    )
    assert response.status_code == 201
    validate_after = histogram_stats(
        "expense.user_service.call.duration", grpc_method="ValidateToken", outcome="ok"
    )
    lookup_after = histogram_stats(
        "expense.user_service.call.duration", grpc_method="GetUser", outcome="ok"
    )
    assert validate_after["count"] - validate["count"] == 1
    assert lookup_after["count"] - lookup["count"] == 1
    assert validate_after["sum"] > validate["sum"]


def test_failed_user_service_calls_get_an_error_outcome(
    client, histogram_stats, ivan, monkeypatch
):
    def failures():
        return sum(
            histogram_stats(
                "expense.user_service.call.duration",
                grpc_method="ValidateToken",
                outcome=outcome,
            )["count"]
            for outcome in ("unavailable", "deadline_exceeded")
        )

    before = failures()
    monkeypatch.setattr(user_client, "_stub", None)
    monkeypatch.setenv("USER_SERVICE_GRPC_ADDR", "127.0.0.1:1")
    assert client.get("/category", headers=ivan["headers"]).status_code == 503
    assert failures() - before == 1


def test_http_request_metrics_carry_method_route_and_status(
    counter_value, histogram_stats
):
    attributes = {"method": "GET", "route": "/record", "status_code": "200"}
    count = counter_value("app.http.requests", **attributes)
    before = histogram_stats("app.http.request.duration", **attributes)
    metrics.record_request("GET", "/record", 200, 0.02)
    assert counter_value("app.http.requests", **attributes) - count == 1
    after = histogram_stats("app.http.request.duration", **attributes)
    assert after["count"] - before["count"] == 1
    assert after["sum"] - before["sum"] == pytest.approx(0.02)


def test_unmatched_route_is_recorded_under_a_fixed_label(counter_value):
    attributes = {"method": "GET", "route": "unmatched", "status_code": "404"}
    before = counter_value("app.http.requests", **attributes)
    metrics.record_request("GET", None, 404, None)
    assert counter_value("app.http.requests", **attributes) - before == 1


def test_histograms_use_configured_buckets(client, histogram_bounds, admin, ivan):
    category_id = make_global_category(client, admin)
    client.post(
        "/record",
        headers=ivan["headers"],
        json={"category_id": category_id, "amount": 10},
    )
    metrics.record_request("GET", "/buckets", 200, 0.3)
    assert histogram_bounds("expense.record.amount") == AMOUNT_BUCKETS
    assert histogram_bounds("expense.user_service.call.duration") == DURATION_BUCKETS
    assert histogram_bounds("app.http.request.duration") == DURATION_BUCKETS
