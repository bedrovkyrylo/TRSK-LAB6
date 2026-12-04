from marshmallow import Schema, fields, pre_load, validate

from app.auth import ROLES


class NameInSchema(Schema):
    name = fields.Str(required=True, validate=validate.Length(min=1, max=100))

    @pre_load
    def strip_name(self, data, **kwargs):
        if isinstance(data, dict) and isinstance(data.get("name"), str):
            return {**data, "name": data["name"].strip()}
        return data


class RegisterSchema(NameInSchema):
    password = fields.Str(
        required=True, validate=validate.Length(min=8, max=128)
    )


class LoginSchema(NameInSchema):
    password = fields.Str(
        required=True, validate=validate.Length(min=1, max=128)
    )


class RoleUpdateSchema(Schema):
    role = fields.Str(required=True, validate=validate.OneOf(ROLES))


class UserOutSchema(Schema):
    id = fields.Int()
    name = fields.Str()
    role = fields.Str()
