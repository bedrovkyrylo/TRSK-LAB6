from types import SimpleNamespace

import pytest
from marshmallow import ValidationError

from app.schemas import (
    LoginSchema,
    RegisterSchema,
    RoleUpdateSchema,
    UserOutSchema,
)


def test_register_schema_trims_name():
    data = RegisterSchema().load({"name": "  ivan  ", "password": "StrongPass123"})
    assert data["name"] == "ivan"


def test_register_schema_rejects_unknown_role_field():
    with pytest.raises(ValidationError) as error:
        RegisterSchema().load(
            {"name": "ivan", "password": "StrongPass123", "role": "admin"}
        )
    assert "role" in error.value.messages


@pytest.mark.parametrize(
    "payload, field",
    [
        ({"password": "StrongPass123"}, "name"),
        ({"name": "", "password": "StrongPass123"}, "name"),
        ({"name": "   ", "password": "StrongPass123"}, "name"),
        ({"name": "x" * 101, "password": "StrongPass123"}, "name"),
        ({"name": 123, "password": "StrongPass123"}, "name"),
        ({"name": "ivan"}, "password"),
        ({"name": "ivan", "password": "short"}, "password"),
        ({"name": "ivan", "password": "p" * 129}, "password"),
        ({"name": "ivan", "password": 12345678}, "password"),
    ],
)
def test_register_schema_rejects_invalid_payloads(payload, field):
    with pytest.raises(ValidationError) as error:
        RegisterSchema().load(payload)
    assert field in error.value.messages


def test_login_schema_requires_both_fields():
    with pytest.raises(ValidationError) as error:
        LoginSchema().load({})
    assert set(error.value.messages) == {"name", "password"}


def test_role_schema_accepts_only_known_roles():
    assert RoleUpdateSchema().load({"role": "auditor"}) == {"role": "auditor"}
    with pytest.raises(ValidationError):
        RoleUpdateSchema().load({"role": "superuser"})


def test_user_output_schema_hides_password_hash():
    user = SimpleNamespace(id=1, name="ivan", role="user", password_hash="secret")
    assert UserOutSchema().dump(user) == {"id": 1, "name": "ivan", "role": "user"}
