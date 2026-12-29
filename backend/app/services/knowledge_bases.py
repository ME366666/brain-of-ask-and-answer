"""Tenant-scoped catalog. Retired ids are never reused."""
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from tortoise.transactions import in_transaction

from .. import config
from . import course
from ..accounts import Membership
from ..identity import LABELS
from ..models.knowledge_base import KnowledgeBase

BUILTINS = {} if config.COURSE else {"demo": {"hr", "fixture", "enterprise"}, "other": {"sandbox"}}


def active(tenant):
    return KnowledgeBase.filter(tenant=tenant, retired_at__isnull=True)


async def visible(actor):
    rows = await active(actor.tenant_id).filter(id__in=actor.kb_ids).values("id", "name", "description")
    catalog = {row["id"]: row for row in rows}
    for key in BUILTINS.get(actor.tenant_id, set()):
        catalog[key] = {"id": key, "name": LABELS[key], "description": ""}
    for key, item in catalog.items():
        if (key == config.ENTERPRISE_ID or config.BGE_COURSE) and not config.online_for(key):
            item["local_only"] = True
        if key == config.ENTERPRISE_ID and config.online_for(key):
            item["description"] = item["description"].removesuffix(" · 限本地处理")
    return [catalog[key] for key in actor.kb_ids if key in catalog]


async def managed(tenant):
    return await active(tenant).order_by("name", "id").values("id", "name", "description")


async def create(actor, data):
    async with in_transaction():
        key = await course.new_base(actor, data) if config.COURSE else uuid4().hex
        row = await KnowledgeBase.create(id=key, tenant=actor.tenant,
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
        if config.COURSE:
            await course.write("UPDATE knowledge_base SET name=%s,description=%s WHERE id=%s",
                               row.name, row.description, row.id)
        await row.save(update_fields=list(changes))
        return row


async def retire(tenant, kb_id):
    async with in_transaction():
        row = await locked(tenant, kb_id)
        if config.COURSE:
            await course.write("UPDATE knowledge_base SET status='停用' WHERE id=%s", row.id)
            if config.BGE_COURSE:
                from .enterprise import refresh
                await refresh(row.id)
        row.retired_at = datetime.now(timezone.utc)
        row.cleanup_pending = True
        await row.save(update_fields=["retired_at", "cleanup_pending"])
        await Membership.filter(tenant=tenant, kb_id=row.id).delete()
        from ..models.document import Document, DocumentJob
        await DocumentJob.filter(tenant=tenant, kb_id=kb_id).delete()
        await Document.filter(tenant=tenant, kb_id=row.id).delete()
