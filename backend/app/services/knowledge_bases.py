"""Tenant-scoped catalog. Retired ids are never reused."""
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from tortoise.transactions import in_transaction

from ..accounts import Membership
from ..identity import LABELS
from ..models.knowledge_base import KnowledgeBase

BUILTINS = {"demo": {"hr", "fixture", "enterprise"}, "other": {"sandbox"}}


def active(tenant):
    return KnowledgeBase.filter(tenant=tenant, retired_at__isnull=True)


async def visible(actor):
    rows = await active(actor.tenant_id).filter(id__in=actor.kb_ids).values("id", "name", "description")
    catalog = {row["id"]: row for row in rows}
    for key in BUILTINS.get(actor.tenant_id, set()):
        catalog[key] = {"id": key, "name": LABELS[key], "description": ""}
    return [catalog[key] for key in actor.kb_ids if key in catalog]


async def managed(tenant):
    return await active(tenant).order_by("name", "id").values("id", "name", "description")


async def create(actor, data):
    async with in_transaction():
        row = await KnowledgeBase.create(id=uuid4().hex, tenant=actor.tenant,
                                         created_by=actor.id, **data)
        await Membership.create(account_id=actor.id, tenant=actor.tenant,
                                kb_id=row.id, permission="manage")
        return row


async def locked(tenant, kb_id):
    row = await active(tenant).filter(id=kb_id).select_for_update().first()
    if not row:
        raise HTTPException(404, "知识库不存在或已停用")
    return row


async def ensure_grantable(tenant, kb_id):
    if kb_id not in BUILTINS.get(tenant, set()):
        await locked(tenant, kb_id)


async def edit(tenant, kb_id, changes):
    async with in_transaction():
        row = await locked(tenant, kb_id)
        row.update_from_dict(changes)
        await row.save(update_fields=list(changes))
        return row


async def retire(tenant, kb_id):
    async with in_transaction():
        row = await locked(tenant, kb_id)
        row.retired_at = datetime.now(timezone.utc)
        row.cleanup_pending = True
        await row.save(update_fields=["retired_at", "cleanup_pending"])
        await Membership.filter(tenant=tenant, kb_id=row.id).delete()
        from ..models.document import Document, DocumentJob
        await DocumentJob.filter(tenant=tenant, kb_id=kb_id).delete()
        await Document.filter(tenant=tenant, kb_id=row.id).delete()
