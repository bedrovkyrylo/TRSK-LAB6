from decimal import Decimal

from marshmallow import EXCLUDE, Schema, fields, pre_load, validate

MIN_AMOUNT = Decimal("0.01")
MAX_AMOUNT = Decimal("9999999999.99")


class NameInSchema(Schema):
    name = fields.Str(required=True, validate=validate.Length(min=1, max=100))

    @pre_load
    def strip_name(self, data, **kwargs):
        if isinstance(data, dict) and isinstance(data.get("name"), str):
            return {**data, "name": data["name"].strip()}
        return data


class CategoryInSchema(NameInSchema):
    user_id = fields.Int(strict=True, validate=validate.Range(min=1))


class GlobalCategoryInSchema(NameInSchema):
    pass


class CategoryQuerySchema(Schema):
    class Meta:
        unknown = EXCLUDE

    user_id = fields.Int(validate=validate.Range(min=1))


class RecordInSchema(Schema):
    user_id = fields.Int(strict=True, validate=validate.Range(min=1))
    category_id = fields.Int(
        required=True, strict=True, validate=validate.Range(min=1)
    )
    amount = fields.Decimal(
        required=True,
        places=2,
        validate=validate.Range(min=MIN_AMOUNT, max=MAX_AMOUNT),
    )


class RecordQuerySchema(Schema):
    class Meta:
        unknown = EXCLUDE

    user_id = fields.Int(validate=validate.Range(min=1))
    category_id = fields.Int(validate=validate.Range(min=1))


class CategoryOutSchema(Schema):
    id = fields.Int()
    name = fields.Str()
    user_id = fields.Int(allow_none=True)


class RecordOutSchema(Schema):
    id = fields.Int()
    user_id = fields.Int()
    category_id = fields.Int()
    created_at = fields.DateTime()
    amount = fields.Float()
