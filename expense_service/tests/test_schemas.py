from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from marshmallow import ValidationError

from app.schemas import (
    CategoryInSchema,
    CategoryOutSchema,
    CategoryQuerySchema,
    RecordInSchema,
    RecordOutSchema,
    RecordQuerySchema,
)


def test_category_schema_trims_name():
    assert CategoryInSchema().load({"name": "  Hobby  "}) == {"name": "Hobby"}


def test_category_schema_rejects_null_owner():
    with pytest.raises(ValidationError) as error:
        CategoryInSchema().load({"name": "Hobby", "user_id": None})
    assert "user_id" in error.value.messages


def test_category_schema_rejects_unknown_fields():
    with pytest.raises(ValidationError) as error:
        CategoryInSchema().load({"name": "Hobby", "role": "admin"})
    assert "role" in error.value.messages


def test_record_schema_converts_amount_to_decimal():
    data = RecordInSchema().load({"category_id": 1, "amount": 150.5})
    assert data["amount"] == Decimal("150.5")
    assert isinstance(data["amount"], Decimal)


@pytest.mark.parametrize(
    "payload, field",
    [
        ({"amount": 10}, "category_id"),
        ({"category_id": 1}, "amount"),
        ({"category_id": 1, "amount": 0}, "amount"),
        ({"category_id": 1, "amount": "many"}, "amount"),
        ({"category_id": 1, "amount": 10000000000}, "amount"),
        ({"category_id": "1", "amount": 10}, "category_id"),
        ({"category_id": 0, "amount": 10}, "category_id"),
        ({"user_id": "1", "category_id": 1, "amount": 10}, "user_id"),
    ],
)
def test_record_schema_rejects_invalid_payloads(payload, field):
    with pytest.raises(ValidationError) as error:
        RecordInSchema().load(payload)
    assert field in error.value.messages


def test_query_schemas_ignore_unknown_parameters():
    assert CategoryQuerySchema().load({"foo": "1"}) == {}
    assert RecordQuerySchema().load({"user_id": "3", "foo": "x"}) == {"user_id": 3}


def test_query_schemas_reject_non_positive_ids():
    with pytest.raises(ValidationError):
        RecordQuerySchema().load({"user_id": "0"})
    with pytest.raises(ValidationError):
        CategoryQuerySchema().load({"user_id": "abc"})


def test_category_output_schema_allows_global_category():
    category = SimpleNamespace(id=1, name="Food", user_id=None)
    assert CategoryOutSchema().dump(category) == {
        "id": 1,
        "name": "Food",
        "user_id": None,
    }


def test_record_output_schema_serializes_amount_and_time():
    record = SimpleNamespace(
        id=1,
        user_id=1,
        category_id=2,
        created_at=datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc),
        amount=Decimal("150.50"),
    )
    data = RecordOutSchema().dump(record)
    assert data["amount"] == 150.5
    assert data["created_at"].startswith("2026-10-05T12:00:00")
