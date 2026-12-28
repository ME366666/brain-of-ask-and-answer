from tortoise import Model, fields


class KnowledgeBase(Model):
    id = fields.CharField(max_length=32, primary_key=True)
    tenant = fields.CharField(max_length=80, db_index=True)
    name = fields.CharField(max_length=80)
    description = fields.TextField(default="")
    created_by = fields.CharField(max_length=32)
    retired_at = fields.DatetimeField(null=True)
    cleanup_pending = fields.BooleanField(default=False)
