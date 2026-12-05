import pytest

from app import metrics
from app.grpc_gen import auth_pb2
from app.telemetry import DURATION_BUCKETS


def register(client, name="ivan", password="StrongPass123"):
    return client.post("/register", json={"name": name, "password": password})


def test_registration_outcomes_are_counted(client, counter_value):
    created = counter_value("user.registrations", outcome="created")
    conflict = counter_value("user.registrations", outcome="conflict")
    register(client)
    register(client)
    assert counter_value("user.registrations", outcome="created") - created == 1
    assert counter_value("user.registrations", outcome="conflict") - conflict == 1


def test_login_outcomes_are_counted(client, counter_value):
    register(client)
    success = counter_value("user.logins", outcome="success")
    failure = counter_value("user.logins", outcome="failure")
    client.post("/login", json={"name": "ivan", "password": "StrongPass123"})
    client.post("/login", json={"name": "ivan", "password": "wrong-password"})
    client.post("/login", json={"name": "nobody", "password": "StrongPass123"})
    assert counter_value("user.logins", outcome="success") - success == 1
    assert counter_value("user.logins", outcome="failure") - failure == 2


def test_rejected_payloads_are_not_counted_as_logins(client, counter_value):
    success = counter_value("user.logins", outcome="success")
    failure = counter_value("user.logins", outcome="failure")
    assert client.post("/login", json={}).status_code == 400
    assert counter_value("user.logins", outcome="success") == success
    assert counter_value("user.logins", outcome="failure") == failure


def test_role_changes_are_counted_by_new_role(client, counter_value, admin, ivan):
    before = counter_value("user.role.changes", role="auditor")
    response = client.patch(
        f"/user/{ivan['id']}/role",
        headers=admin["headers"],
        json={"role": "auditor"},
    )
    assert response.status_code == 200
    assert counter_value("user.role.changes", role="auditor") - before == 1


def test_token_validations_are_counted_by_outcome(grpc_stub, counter_value, ivan):
    valid = counter_value("user.token.validations", outcome="valid")
    invalid = counter_value("user.token.validations", outcome="invalid")
    grpc_stub.ValidateToken(auth_pb2.ValidateTokenRequest(token=ivan["token"]))
    grpc_stub.ValidateToken(auth_pb2.ValidateTokenRequest(token="garbage"))
    assert counter_value("user.token.validations", outcome="valid") - valid == 1
    assert counter_value("user.token.validations", outcome="invalid") - invalid == 1


def test_http_request_metrics_carry_method_route_and_status(
    counter_value, histogram_stats
):
    attributes = {"method": "GET", "route": "/users", "status_code": "200"}
    count = counter_value("app.http.requests", **attributes)
    before = histogram_stats("app.http.request.duration", **attributes)
    metrics.record_request("GET", "/users", 200, 0.02)
    assert counter_value("app.http.requests", **attributes) - count == 1
    after = histogram_stats("app.http.request.duration", **attributes)
    assert after["count"] - before["count"] == 1
    assert after["sum"] - before["sum"] == pytest.approx(0.02)


def test_unmatched_route_is_recorded_under_a_fixed_label(counter_value):
    attributes = {"method": "GET", "route": "unmatched", "status_code": "404"}
    before = counter_value("app.http.requests", **attributes)
    metrics.record_request("GET", None, 404, None)
    assert counter_value("app.http.requests", **attributes) - before == 1


def test_missing_duration_is_not_recorded_in_the_histogram(histogram_stats):
    attributes = {"method": "GET", "route": "/probe", "status_code": "200"}
    before = histogram_stats("app.http.request.duration", **attributes)
    metrics.record_request("GET", "/probe", 200, None)
    assert histogram_stats("app.http.request.duration", **attributes) == before


def test_duration_histogram_uses_configured_buckets(histogram_bounds):
    metrics.record_request("GET", "/buckets", 200, 0.3)
    assert histogram_bounds("app.http.request.duration") == DURATION_BUCKETS
