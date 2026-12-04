import json
import os
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, g, jsonify, request
from flask_migrate import Migrate
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import rpc as jsonrpc
from app import services
from app.auth import authenticate_request
from app.errors import ServiceError
from app.models import db
from app.schemas import CategoryOutSchema, RecordOutSchema

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ["DATABASE_URL"]
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
migrate = Migrate(app, db)

category_out = CategoryOutSchema()
record_out = RecordOutSchema()


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


def authenticated(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        g.identity = authenticate_request()
        return fn(*args, **kwargs)

    return wrapper


@app.errorhandler(ServiceError)
def handle_service_error(err):
    body = {"error": err.error, "message": err.message}
    if err.errors:
        body["errors"] = err.errors
    return jsonify(body), err.status


@app.route("/healthz/live", methods=["GET"])
def liveness_check():
    return jsonify({
        "status": "alive",
        "timestamp": utc_now_iso(),
    }), 200


@app.route("/healthz/ready", methods=["GET"])
def readiness_check():
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({
            "status": "not_ready",
            "database": "unavailable",
            "timestamp": utc_now_iso(),
        }), 503
    return jsonify({
        "status": "ready",
        "database": "connected",
        "timestamp": utc_now_iso(),
    }), 200


@app.route("/category", methods=["GET"])
@authenticated
def get_categories():
    items = services.list_categories(g.identity, request.args.to_dict())
    return jsonify(category_out.dump(items, many=True)), 200


@app.route("/category", methods=["POST"])
@authenticated
def create_category():
    category = services.create_category(
        g.identity, request.get_json(silent=True)
    )
    return jsonify(category_out.dump(category)), 201


@app.route("/category/global", methods=["POST"])
@authenticated
def create_global_category():
    category = services.create_global_category(
        g.identity, request.get_json(silent=True)
    )
    return jsonify(category_out.dump(category)), 201


@app.route("/category/<int:category_id>", methods=["DELETE"])
@authenticated
def delete_category(category_id):
    services.delete_category(g.identity, category_id)
    return "", 204


@app.route("/record", methods=["POST"])
@authenticated
def create_record():
    record = services.create_record(g.identity, request.get_json(silent=True))
    return jsonify(record_out.dump(record)), 201


@app.route("/record/<int:record_id>", methods=["GET"])
@authenticated
def get_record(record_id):
    record = services.get_record(g.identity, record_id)
    return jsonify(record_out.dump(record)), 200


@app.route("/record/<int:record_id>", methods=["DELETE"])
@authenticated
def delete_record(record_id):
    services.delete_record(g.identity, record_id)
    return "", 204


@app.route("/record", methods=["GET"])
@authenticated
def get_records():
    items = services.list_records(g.identity, request.args.to_dict())
    return jsonify(record_out.dump(items, many=True)), 200


@app.route("/rpc", methods=["POST"])
def json_rpc():
    try:
        identity = authenticate_request()
    except ServiceError as err:
        return jsonify(jsonrpc.service_error_response(None, err)), err.status

    try:
        payload = json.loads(request.get_data(as_text=True))
    except ValueError:
        error = jsonrpc.error_response(None, jsonrpc.PARSE_ERROR, "Parse error")
        return jsonify(error), 200

    response = jsonrpc.process(payload, identity)
    if response is None:
        return "", 204
    return jsonify(response), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
