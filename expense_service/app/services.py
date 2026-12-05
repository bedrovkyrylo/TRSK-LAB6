import logging

from marshmallow import ValidationError
from sqlalchemy import or_

from app import metrics, user_client
from app.errors import ServiceError
from app.models import CategoryModel, RecordModel, db
from app.roles import ROLE_ADMIN, ROLE_USER
from app.schemas import (
    CategoryInSchema,
    CategoryQuerySchema,
    GlobalCategoryInSchema,
    RecordInSchema,
    RecordQuerySchema,
)

logger = logging.getLogger(__name__)

category_in = CategoryInSchema()
global_category_in = GlobalCategoryInSchema()
category_query = CategoryQuerySchema()
record_in = RecordInSchema()
record_query = RecordQuerySchema()


def _load(schema, data):
    try:
        return schema.load(data)
    except ValidationError as err:
        raise ServiceError(
            400, "invalid_request", "Validation failed", err.messages
        ) from None


def _forbidden():
    return ServiceError(
        403, "forbidden", "Access denied: insufficient privileges"
    )


def _require_roles(identity, *roles):
    if identity["role"] not in roles:
        raise _forbidden()


def _user_not_found(user_id):
    return ServiceError(404, "not_found", f"User {user_id} not found")


def _category_not_found(category_id):
    return ServiceError(
        404, "not_found", f"Category {category_id} not found"
    )


def _record_not_found(record_id):
    return ServiceError(404, "not_found", f"Record {record_id} not found")


def _ensure_user_exists(user_id):
    if user_client.get_user(user_id) is None:
        raise _user_not_found(user_id)


def list_categories(identity, params):
    data = _load(category_query, params)
    user_id = data.get("user_id")
    if identity["role"] == ROLE_USER:
        if user_id is not None and user_id != identity["id"]:
            raise _user_not_found(user_id)
        user_id = identity["id"]
    elif user_id is not None:
        _ensure_user_exists(user_id)

    query = CategoryModel.query
    if user_id is not None:
        query = query.filter(
            or_(CategoryModel.user_id.is_(None), CategoryModel.user_id == user_id)
        )
    return query.order_by(CategoryModel.id).all()


def create_category(identity, data):
    _require_roles(identity, ROLE_USER, ROLE_ADMIN)
    payload = _load(category_in, data)
    owner_id = payload.get("user_id", identity["id"])
    if identity["role"] != ROLE_ADMIN and owner_id != identity["id"]:
        raise _user_not_found(owner_id)
    if owner_id != identity["id"]:
        _ensure_user_exists(owner_id)

    category = CategoryModel(name=payload["name"], user_id=owner_id)
    db.session.add(category)
    db.session.commit()
    metrics.record_category_created("personal")
    logger.info(
        "category created",
        extra={
            "category_id": category.id,
            "owner_id": owner_id,
            "actor_id": identity["id"],
        },
    )
    return category


def create_global_category(identity, data):
    _require_roles(identity, ROLE_ADMIN)
    payload = _load(global_category_in, data)
    category = CategoryModel(name=payload["name"], user_id=None)
    db.session.add(category)
    db.session.commit()
    metrics.record_category_created("global")
    logger.info(
        "global category created",
        extra={"category_id": category.id, "actor_id": identity["id"]},
    )
    return category


def delete_category(identity, category_id):
    _require_roles(identity, ROLE_USER, ROLE_ADMIN)
    category = db.session.get(CategoryModel, category_id)
    if category is None:
        raise _category_not_found(category_id)
    if identity["role"] == ROLE_USER:
        if category.user_id is None:
            raise _forbidden()
        if category.user_id != identity["id"]:
            raise _category_not_found(category_id)
    db.session.delete(category)
    db.session.commit()
    logger.info(
        "category deleted",
        extra={"category_id": category_id, "actor_id": identity["id"]},
    )


def create_record(identity, data):
    _require_roles(identity, ROLE_USER, ROLE_ADMIN)
    payload = _load(record_in, data)
    user_id = payload.get("user_id", identity["id"])
    if identity["role"] != ROLE_ADMIN and user_id != identity["id"]:
        raise _user_not_found(user_id)
    if user_id != identity["id"]:
        _ensure_user_exists(user_id)

    category = db.session.get(CategoryModel, payload["category_id"])
    if category is None or category.user_id not in (None, user_id):
        raise _category_not_found(payload["category_id"])

    record = RecordModel(
        user_id=user_id,
        category_id=payload["category_id"],
        amount=payload["amount"],
    )
    db.session.add(record)
    db.session.commit()
    metrics.record_record_created(identity["role"], payload["amount"])
    logger.info(
        "record created",
        extra={
            "record_id": record.id,
            "user_id": user_id,
            "category_id": payload["category_id"],
            "amount": float(payload["amount"]),
            "actor_id": identity["id"],
        },
    )
    return record


def get_record(identity, record_id):
    record = db.session.get(RecordModel, record_id)
    if record is None or (
        identity["role"] == ROLE_USER and record.user_id != identity["id"]
    ):
        raise _record_not_found(record_id)
    return record


def delete_record(identity, record_id):
    _require_roles(identity, ROLE_USER, ROLE_ADMIN)
    record = get_record(identity, record_id)
    db.session.delete(record)
    db.session.commit()
    metrics.record_record_deleted(identity["role"])
    logger.info(
        "record deleted",
        extra={"record_id": record_id, "actor_id": identity["id"]},
    )


def list_records(identity, params):
    filters = _load(record_query, params)
    if not filters:
        raise ServiceError(
            400,
            "invalid_request",
            "At least one query parameter ('user_id' or 'category_id') "
            "is required for filtration",
        )

    if identity["role"] == ROLE_USER:
        user_id = filters.get("user_id")
        if user_id is not None and user_id != identity["id"]:
            raise _user_not_found(user_id)
        filters["user_id"] = identity["id"]

    return (
        RecordModel.query.filter_by(**filters).order_by(RecordModel.id).all()
    )
