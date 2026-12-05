import logging
import os
from datetime import datetime, timedelta, timezone

import click
from flask import Flask, jsonify, request
from flask_jwt_extended import JWTManager, create_access_token
from flask_migrate import Migrate
from marshmallow import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app import metrics
from app.auth import (
    ROLE_ADMIN,
    ROLE_AUDITOR,
    ROLE_USER,
    ROLES,
    current_role,
    current_user_id,
    hash_password,
    roles_required,
    verify_password,
)
from app.models import UserModel, db
from app.schemas import (
    LoginSchema,
    RegisterSchema,
    RoleUpdateSchema,
    UserOutSchema,
)

logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ["DATABASE_URL"]
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["JWT_SECRET_KEY"] = os.environ["JWT_SECRET_KEY"]
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=1)

db.init_app(app)
migrate = Migrate(app, db)
jwt = JWTManager(app)

register_in = RegisterSchema()
login_in = LoginSchema()
role_in = RoleUpdateSchema()
user_out = UserOutSchema()


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


def error_response(error, message, status):
    return jsonify({"error": error, "message": message}), status


def validation_error(messages):
    return jsonify({
        "error": "invalid_request",
        "message": "Validation failed",
        "errors": messages,
    }), 400


@jwt.unauthorized_loader
def missing_token(reason):
    return error_response("unauthorized", "Authorization token is missing", 401)


@jwt.invalid_token_loader
def invalid_token(reason):
    return error_response("unauthorized", "Authorization token is invalid", 401)


@jwt.expired_token_loader
def expired_token(jwt_header, jwt_payload):
    return error_response("unauthorized", "Authorization token has expired", 401)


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


@app.route("/register", methods=["POST"])
def register():
    try:
        data = register_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user = UserModel(
        name=data["name"],
        password_hash=hash_password(data["password"]),
        role=ROLE_USER,
    )
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        metrics.record_registration("conflict")
        logger.warning(
            "registration rejected: name already taken",
            extra={"user_name": data["name"]},
        )
        return error_response(
            "conflict", f"User '{data['name']}' already exists", 409
        )
    metrics.record_registration("created")
    logger.info("user registered", extra={"user_id": user.id})
    return jsonify(user_out.dump(user)), 201


@app.route("/login", methods=["POST"])
def login():
    try:
        data = login_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user = UserModel.query.filter_by(name=data["name"]).first()
    if user is None or not verify_password(data["password"], user.password_hash):
        metrics.record_login("failure")
        logger.warning("login failed", extra={"user_name": data["name"]})
        return error_response("unauthorized", "Invalid name or password", 401)

    metrics.record_login("success")
    logger.info("login succeeded", extra={"user_id": user.id})
    token = create_access_token(
        identity=str(user.id), additional_claims={"roles": [user.role]}
    )
    return jsonify({"access_token": token, "token_type": "Bearer"}), 200


@app.route("/users", methods=["GET"])
@roles_required(ROLE_AUDITOR, ROLE_ADMIN)
def get_users():
    items = UserModel.query.order_by(UserModel.id).all()
    return jsonify(user_out.dump(items, many=True)), 200


@app.route("/user/<int:user_id>", methods=["GET"])
@roles_required(*ROLES)
def get_user(user_id):
    if current_role() == ROLE_USER and user_id != current_user_id():
        return error_response("not_found", f"User {user_id} not found", 404)
    user = db.session.get(UserModel, user_id)
    if user is None:
        return error_response("not_found", f"User {user_id} not found", 404)
    return jsonify(user_out.dump(user)), 200


@app.route("/user/<int:user_id>", methods=["DELETE"])
@roles_required(ROLE_ADMIN)
def delete_user(user_id):
    user = db.session.get(UserModel, user_id)
    if user is None:
        return error_response("not_found", f"User {user_id} not found", 404)
    db.session.delete(user)
    db.session.commit()
    logger.info(
        "user deleted",
        extra={"user_id": user_id, "actor_id": current_user_id()},
    )
    return "", 204


@app.route("/user/<int:user_id>/role", methods=["PATCH"])
@roles_required(ROLE_ADMIN)
def update_user_role(user_id):
    try:
        data = role_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user = db.session.get(UserModel, user_id)
    if user is None:
        return error_response("not_found", f"User {user_id} not found", 404)
    user.role = data["role"]
    db.session.commit()
    metrics.record_role_change(data["role"])
    logger.info(
        "user role changed",
        extra={
            "user_id": user_id,
            "role": data["role"],
            "actor_id": current_user_id(),
        },
    )
    return jsonify(user_out.dump(user)), 200


@app.cli.command("create-admin")
@click.option("--name", required=True)
@click.option("--password", prompt=True, hide_input=True)
def create_admin(name, password):
    if len(password) < 8:
        raise click.ClickException("Password must be at least 8 characters")
    if UserModel.query.filter_by(name=name).first() is not None:
        raise click.ClickException(f"User '{name}' already exists")
    user = UserModel(
        name=name, password_hash=hash_password(password), role=ROLE_ADMIN
    )
    db.session.add(user)
    db.session.commit()
    click.echo(f"Admin '{name}' created with id {user.id}")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8081)
