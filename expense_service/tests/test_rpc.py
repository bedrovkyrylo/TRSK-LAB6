import pytest

from app import rpc, user_client

FILTER_MESSAGE = (
    "At least one query parameter ('user_id' or 'category_id') "
    "is required for filtration"
)


def body(method, params=None, request_id=1):
    payload = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        payload["params"] = params
    if request_id is not None:
        payload["id"] = request_id
    return payload


def call(client, user, payload):
    return client.post("/rpc", headers=user["headers"], json=payload)


def make_global_category(client, admin, name="Food"):
    response = client.post(
        "/category/global", headers=admin["headers"], json={"name": name}
    )
    assert response.status_code == 201
    return response.json["id"]


def make_record(client, user, category_id, amount=100):
    response = client.post(
        "/record",
        headers=user["headers"],
        json={"category_id": category_id, "amount": amount},
    )
    assert response.status_code == 201
    return response.json["id"]


def test_single_request_returns_result_with_same_id(client, admin, ivan):
    category_id = make_global_category(client, admin)
    response = call(
        client,
        ivan,
        body("create_record", {"category_id": category_id, "amount": 100}, 7),
    )
    assert response.status_code == 200
    assert response.json == {
        "jsonrpc": "2.0",
        "result": {"record_id": 1, "status": "created"},
        "id": 7,
    }


def test_batch_returns_responses_in_request_order(client, admin, ivan):
    category_id = make_global_category(client, admin)
    payload = [
        body("create_record", {"category_id": category_id, "amount": 100.0}, 1),
        body("create_record", {"category_id": category_id, "amount": 45.5}, 2),
    ]
    response = call(client, ivan, payload)
    assert response.status_code == 200
    assert response.json == [
        {"jsonrpc": "2.0", "result": {"record_id": 1, "status": "created"}, "id": 1},
        {"jsonrpc": "2.0", "result": {"record_id": 2, "status": "created"}, "id": 2},
    ]


def test_batch_mixes_results_errors_and_notifications(client, admin, ivan):
    category_id = make_global_category(client, admin)
    record_id = make_record(client, ivan, category_id)
    payload = [
        body("get_record", {"record_id": record_id}, "a"),
        body("get_record", {"record_id": 999}, "b"),
        body(
            "create_record",
            {"category_id": category_id, "amount": 10},
            request_id=None,
        ),
        {"foo": "bar"},
    ]
    response = call(client, ivan, payload)
    assert response.status_code == 200
    assert len(response.json) == 3
    first, second, third = response.json
    assert first["id"] == "a"
    assert first["result"]["id"] == record_id
    assert second["id"] == "b"
    assert second["error"]["code"] == -32004
    assert third["id"] is None
    assert third["error"]["code"] == -32600
    listed = client.get(f"/record?user_id={ivan['id']}", headers=ivan["headers"])
    assert len(listed.json) == 2


def test_notification_gets_no_response(client, admin, ivan):
    category_id = make_global_category(client, admin)
    response = call(
        client,
        ivan,
        body(
            "create_record",
            {"category_id": category_id, "amount": 10},
            request_id=None,
        ),
    )
    assert response.status_code == 204
    assert response.data == b""


def test_batch_of_notifications_gets_no_response(client, ivan):
    payload = [
        body("list_categories", request_id=None),
        body("list_categories", request_id=None),
    ]
    response = call(client, ivan, payload)
    assert response.status_code == 204


def test_string_and_null_ids_are_echoed(client, ivan):
    string_id = call(client, ivan, body("list_categories", request_id="abc-1"))
    assert string_id.json["id"] == "abc-1"
    null_id = call(
        client,
        ivan,
        {"jsonrpc": "2.0", "method": "list_categories", "id": None},
    )
    assert null_id.status_code == 200
    assert null_id.json["id"] is None
    assert null_id.json["result"] == []


@pytest.mark.parametrize(
    "payload",
    [
        5,
        "text",
        {"jsonrpc": "1.0", "method": "list_categories", "id": 1},
        {"method": "list_categories", "id": 1},
        {"jsonrpc": "2.0", "method": 123, "id": 1},
        {"jsonrpc": "2.0", "method": "list_categories", "id": True},
        {"jsonrpc": "2.0", "method": "list_categories", "params": 5, "id": 1},
    ],
)
def test_invalid_requests_return_invalid_request_error(client, ivan, payload):
    response = call(client, ivan, payload)
    assert response.status_code == 200
    assert response.json["error"]["code"] == -32600
    assert response.json["id"] is None


def test_empty_batch_is_invalid_request(client, ivan):
    response = call(client, ivan, [])
    assert response.json["error"]["code"] == -32600
    assert response.json["id"] is None


def test_oversized_batch_is_invalid_request(client, ivan):
    payload = [
        body("list_categories", request_id=index)
        for index in range(rpc.MAX_BATCH_SIZE + 1)
    ]
    response = call(client, ivan, payload)
    assert response.json["error"]["code"] == -32600


def test_malformed_json_returns_parse_error(client, ivan):
    response = client.post(
        "/rpc",
        headers=ivan["headers"],
        data="{broken",
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.json["error"]["code"] == -32700
    assert response.json["id"] is None


def test_unknown_method_returns_method_not_found(client, ivan):
    response = call(client, ivan, body("nope", request_id=4))
    assert response.json["error"]["code"] == -32601
    assert response.json["id"] == 4


def test_params_must_be_an_object(client, ivan):
    response = call(client, ivan, body("create_record", [1, 2], request_id=5))
    assert response.json["error"]["code"] == -32602


def test_invalid_params_describe_each_field(client, ivan):
    response = call(client, ivan, body("create_record", {"amount": -1}, 6))
    error = response.json["error"]
    assert error["code"] == -32602
    assert set(error["data"]["errors"]) == {"category_id", "amount"}


@pytest.mark.parametrize(
    "params, message",
    [
        ({}, "Missing data for required field."),
        ({"record_id": "1"}, "Not a valid integer."),
        ({"record_id": True}, "Not a valid integer."),
    ],
)
def test_get_record_validates_record_id(client, ivan, params, message):
    response = call(client, ivan, body("get_record", params))
    error = response.json["error"]
    assert error["code"] == -32602
    assert error["data"]["errors"]["record_id"] == [message]


def test_rpc_enforces_roles(client, admin, ivan, auditor):
    category_id = make_global_category(client, admin)
    forbidden = call(client, ivan, body("create_global_category", {"name": "X"}))
    assert forbidden.json["error"]["code"] == -32003
    assert forbidden.json["error"]["data"]["error"] == "forbidden"
    auditor_write = call(
        client,
        auditor,
        body("create_record", {"category_id": category_id, "amount": 10}),
    )
    assert auditor_write.json["error"]["code"] == -32003


def test_rpc_hides_foreign_records(client, admin, ivan, olena, auditor):
    category_id = make_global_category(client, admin)
    record_id = make_record(client, ivan, category_id)
    own = call(client, ivan, body("get_record", {"record_id": record_id}))
    assert own.json["result"]["id"] == record_id
    foreign = call(client, olena, body("get_record", {"record_id": record_id}))
    assert foreign.json["error"]["code"] == -32004
    assert foreign.json["error"]["message"] == f"Record {record_id} not found"
    audited = call(client, auditor, body("get_record", {"record_id": record_id}))
    assert audited.json["result"]["id"] == record_id


def test_list_records_requires_a_filter(client, ivan):
    response = call(client, ivan, body("list_records", {}))
    error = response.json["error"]
    assert error["code"] == -32602
    assert error["message"] == FILTER_MESSAGE


def test_list_methods_return_visible_data(client, admin, ivan, olena):
    category_id = make_global_category(client, admin)
    make_record(client, ivan, category_id)
    make_record(client, olena, category_id)
    records = call(client, ivan, body("list_records", {"category_id": category_id}))
    assert len(records.json["result"]) == 1
    assert records.json["result"][0]["user_id"] == ivan["id"]
    categories = call(client, ivan, body("list_categories"))
    assert [item["id"] for item in categories.json["result"]] == [category_id]


def test_category_and_record_lifecycle_over_rpc(client, admin, ivan):
    created = call(client, admin, body("create_global_category", {"name": "Food"}))
    assert created.json["result"]["status"] == "created"
    category_id = created.json["result"]["category_id"]
    personal = call(client, ivan, body("create_category", {"name": "Hobby"}))
    assert personal.json["result"]["status"] == "created"
    record = call(
        client,
        ivan,
        body("create_record", {"category_id": category_id, "amount": 12.5}),
    )
    record_id = record.json["result"]["record_id"]
    deleted = call(client, ivan, body("delete_record", {"record_id": record_id}))
    assert deleted.json["result"] == {"status": "deleted"}
    missing = call(client, ivan, body("get_record", {"record_id": record_id}))
    assert missing.json["error"]["code"] == -32004
    removed = call(
        client, admin, body("delete_category", {"category_id": category_id})
    )
    assert removed.json["result"] == {"status": "deleted"}


def test_rpc_requires_token(client):
    response = client.post("/rpc", json=body("list_categories"))
    assert response.status_code == 401
    assert response.json["error"]["code"] == -32001
    assert response.json["id"] is None


def test_rpc_rejects_unknown_token(client):
    response = client.post(
        "/rpc",
        headers={"Authorization": "Bearer unknown"},
        json=body("list_categories"),
    )
    assert response.status_code == 401
    assert response.json["error"]["code"] == -32001


def test_rpc_reports_unavailable_user_service(client, ivan, monkeypatch):
    monkeypatch.setattr(user_client, "_stub", None)
    monkeypatch.setenv("USER_SERVICE_GRPC_ADDR", "127.0.0.1:1")
    response = call(client, ivan, body("list_categories"))
    assert response.status_code == 503
    assert response.json["error"]["code"] == -32005


def test_unexpected_errors_become_internal_error(client, ivan, monkeypatch):
    def boom(identity, params):
        raise RuntimeError("boom")

    monkeypatch.setitem(rpc.METHODS, "boom", boom)
    payload = [body("boom", request_id=1), body("list_categories", request_id=2)]
    response = call(client, ivan, payload)
    assert response.status_code == 200
    first, second = response.json
    assert first["error"]["code"] == -32603
    assert first["error"]["message"] == "Internal error"
    assert second["result"] == []
