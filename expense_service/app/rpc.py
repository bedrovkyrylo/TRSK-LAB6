from flask import current_app
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from app import metrics, services
from app.errors import ServiceError
from app.models import db
from app.schemas import CategoryOutSchema, RecordOutSchema

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

HTTP_TO_RPC_CODE = {
    400: INVALID_PARAMS,
    401: -32001,
    403: -32003,
    404: -32004,
    503: -32005,
}
MAX_BATCH_SIZE = 50

tracer = trace.get_tracer(__name__)
category_out = CategoryOutSchema()
record_out = RecordOutSchema()


def error_response(request_id, code, message, data=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "error": error, "id": request_id}


def service_error_response(request_id, err):
    data = {"error": err.error}
    if err.errors:
        data["errors"] = err.errors
    code = HTTP_TO_RPC_CODE.get(err.status, -32000)
    return error_response(request_id, code, err.message, data)


def _int_param(params, name):
    value = params.get(name)
    if value is None:
        raise ServiceError(
            400,
            "invalid_request",
            "Validation failed",
            {name: ["Missing data for required field."]},
        )
    if isinstance(value, bool) or not isinstance(value, int):
        raise ServiceError(
            400,
            "invalid_request",
            "Validation failed",
            {name: ["Not a valid integer."]},
        )
    return value


def _list_categories(identity, params):
    items = services.list_categories(identity, params)
    return category_out.dump(items, many=True)


def _create_category(identity, params):
    category = services.create_category(identity, params)
    return {"category_id": category.id, "status": "created"}


def _create_global_category(identity, params):
    category = services.create_global_category(identity, params)
    return {"category_id": category.id, "status": "created"}


def _delete_category(identity, params):
    services.delete_category(identity, _int_param(params, "category_id"))
    return {"status": "deleted"}


def _create_record(identity, params):
    record = services.create_record(identity, params)
    return {"record_id": record.id, "status": "created"}


def _get_record(identity, params):
    record = services.get_record(identity, _int_param(params, "record_id"))
    return record_out.dump(record)


def _delete_record(identity, params):
    services.delete_record(identity, _int_param(params, "record_id"))
    return {"status": "deleted"}


def _list_records(identity, params):
    items = services.list_records(identity, params)
    return record_out.dump(items, many=True)


METHODS = {
    "list_categories": _list_categories,
    "create_category": _create_category,
    "create_global_category": _create_global_category,
    "delete_category": _delete_category,
    "create_record": _create_record,
    "get_record": _get_record,
    "delete_record": _delete_record,
    "list_records": _list_records,
}


def _is_valid_id(value):
    if value is None or isinstance(value, str):
        return True
    return isinstance(value, int) and not isinstance(value, bool)


def _is_valid_request(item):
    if not isinstance(item, dict):
        return False
    if item.get("jsonrpc") != "2.0" or not isinstance(item.get("method"), str):
        return False
    if "params" in item and not isinstance(item["params"], (dict, list)):
        return False
    return "id" not in item or _is_valid_id(item["id"])


def _dispatch(item, identity, span):
    request_id = item.get("id")
    handler = METHODS.get(item["method"])
    if handler is None:
        span.set_attribute("rpc.jsonrpc.error_code", METHOD_NOT_FOUND)
        return error_response(request_id, METHOD_NOT_FOUND, "Method not found")

    params = item.get("params", {})
    if not isinstance(params, dict):
        span.set_attribute("rpc.jsonrpc.error_code", INVALID_PARAMS)
        return error_response(
            request_id, INVALID_PARAMS, "Params must be an object"
        )

    try:
        result = handler(identity, params)
    except ServiceError as err:
        response = service_error_response(request_id, err)
        span.set_attribute("rpc.jsonrpc.error_code", response["error"]["code"])
        return response
    except Exception as exc:
        db.session.rollback()
        span.record_exception(exc)
        span.set_status(Status(StatusCode.ERROR))
        current_app.logger.exception("Unhandled error in JSON-RPC method")
        return error_response(request_id, INTERNAL_ERROR, "Internal error")
    return {"jsonrpc": "2.0", "result": result, "id": request_id}


def _execute(item, identity):
    method = item["method"]
    label = method if method in METHODS else "unknown"
    with tracer.start_as_current_span(f"jsonrpc {label}") as span:
        span.set_attribute("rpc.system", "jsonrpc")
        span.set_attribute("rpc.method", method[:64])
        response = _dispatch(item, identity, span)
    outcome = "error" if "error" in response else "success"
    metrics.record_jsonrpc(label, outcome)
    return response


def _process_one(item, identity):
    if not _is_valid_request(item):
        return error_response(None, INVALID_REQUEST, "Invalid Request")
    response = _execute(item, identity)
    if "id" not in item:
        return None
    return response


def process(payload, identity):
    if isinstance(payload, list):
        if not payload or len(payload) > MAX_BATCH_SIZE:
            return error_response(None, INVALID_REQUEST, "Invalid Request")
        responses = [
            response
            for response in (_process_one(item, identity) for item in payload)
            if response is not None
        ]
        return responses or None
    return _process_one(payload, identity)
