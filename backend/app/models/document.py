from tortoise import Model, fields


class Document(Model):
    tenant = fields.CharField(max_length=80)
    kb_id = fields.CharField(max_length=80)
    doc_id = fields.CharField(max_length=256)
    name = fields.CharField(max_length=256)
    chunks = fields.JSONField(default=list)
    removed = fields.BooleanField(default=False)
    created = fields.DatetimeField(auto_now_add=True)

    class Meta:
        unique_together = (("tenant", "kb_id", "doc_id"),)


class Feedback(Model):
    request_id = fields.CharField(max_length=32, primary_key=True)
    rating = fields.CharField(max_length=4)
    comment = fields.TextField(default="")
