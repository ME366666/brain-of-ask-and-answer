"""US33: tenant-scoped account administration."""
from typing import Literal
from pydantic import field_validator

from fastapi import APIRouter, Depends, HTTPException, Query
from tortoise.transactions import in_transaction

from .. import config
from ..services import course
from ..accounts import Account, resolve
from ..identity import security
from ..schemas import DTO
from .auth import Profile

router = APIRouter(prefix="/api/users", tags=["角色管理"])


class RoleChange(DTO):
    role: Literal["employee", "admin"]

    @field_validator("role", mode="before")
    @classmethod
    def course_role(cls, value):
        if config.COURSE and isinstance(value, str):
            return {"ADMIN": "admin", "USER": "employee"}.get(value, value)
        return value


class Page(DTO):
    items: list[Profile]
    total: int


async def admin(auth=Depends(security)):
    actor = (await resolve(auth)).account
    if actor.role != "admin":
        raise HTTPException(403, "需要租户管理员权限")
    return actor


@router.get("")
async def users(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                actor=Depends(admin)) -> Page:
    rows = Account.filter(tenant=actor.tenant, active=True)
    items = await rows.order_by("username", "id").offset((page - 1) * size).limit(size).values(
        "id", "username", "role")
    return Page(items=items, total=await rows.count())


@router.patch("/{id}/role")
async def change_role(id: str, body: RoleChange, actor=Depends(admin)) -> Profile:
    if config.COURSE and id.isascii() and id.isdecimal() and len(id) == 6:
        id = str(int(id))
    async with in_transaction():
        # Serialize admin changes and recheck the caller after acquiring the locks.
        admins = await Account.filter(tenant=actor.tenant, active=True, role="admin").order_by(
            "id").select_for_update().values_list("id", flat=True)
        if actor.id not in admins:
            raise HTTPException(403, "需要租户管理员权限")
        user = await Account.filter(tenant=actor.tenant, active=True, id=id).select_for_update().first()
        if user is None:
            raise HTTPException(404, "用户不存在")
        if user.role == "admin" and body.role == "employee" and len(admins) == 1:
            raise HTTPException(409, "至少保留一名在用管理员")
        if config.COURSE:
            await course.role(user.id, body.role)
        user.role = body.role
        await user.save(update_fields=["role"])
        return Profile.model_validate(user, from_attributes=True)
