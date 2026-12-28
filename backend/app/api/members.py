"""Memberships for tenant knowledge bases."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from tortoise.transactions import in_transaction

from ..accounts import Account, Membership, resolve
from ..identity import security
from ..schemas import DTO
from ..services.knowledge_bases import BUILTINS, active, ensure_grantable

router = APIRouter(prefix="/api/knowledge-bases", tags=["知识库授权"])



class Grant(DTO):
    permission: Literal["read", "manage"]


async def manager(kb_id: str, auth=Depends(security)):
    actor = (await resolve(auth)).account
    if kb_id not in BUILTINS.get(actor.tenant, set()) and not await active(actor.tenant).filter(id=kb_id).exists():
        raise HTTPException(404, "知识库不存在")
    if actor.role != "admin" and not await Membership.filter(
        account_id=actor.id, tenant=actor.tenant, kb_id=kb_id, permission="manage"
    ).exists():
        raise HTTPException(403, "需要知识库管理权限")
    return actor


async def target(actor, user_id):
    user = await Account.filter(id=user_id, tenant=actor.tenant, active=True).first()
    if not user:
        raise HTTPException(404, "用户不存在")
    return user


@router.put("/{kb_id}/members/{user_id}")
async def grant(kb_id: str, user_id: str, body: Grant, actor=Depends(manager)):
    async with in_transaction():
        await ensure_grantable(actor.tenant, kb_id)
        user = await target(actor, user_id)
        await Membership.update_or_create(account_id=user.id, tenant=actor.tenant, kb_id=kb_id,
                                          defaults={"permission": body.permission})
    return {"user_id": user_id, "kb_id": kb_id, "permission": body.permission}


@router.delete("/{kb_id}/members/{user_id}", status_code=204)
async def revoke(kb_id: str, user_id: str, actor=Depends(manager)):
    await target(actor, user_id)
    await Membership.filter(account_id=user_id, tenant=actor.tenant, kb_id=kb_id).delete()
