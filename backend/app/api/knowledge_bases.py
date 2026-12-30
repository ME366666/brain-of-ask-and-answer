from fastapi import APIRouter, Depends

from .. import config
from ..identity import current
from ..schemas import BaseCreate, BaseEdit, BaseInfo
from ..services import knowledge_bases as catalog
from .users import admin

router = APIRouter(prefix="/api/knowledge-bases", tags=["知识库"])


@router.get("")
async def bases(actor=Depends(current)) -> list[BaseInfo]:
    return await catalog.visible(actor)


class ManagedBase(BaseInfo):
    from_hub: bool = False


@router.get("/managed")
async def managed(actor=Depends(admin)) -> list[ManagedBase]:
    items = await catalog.managed(actor.tenant)
    for item in items:
        item["from_hub"] = bool(config.course_hub_id(actor.tenant, item["id"]))
    return items


@router.post("", status_code=201)
async def create(body: BaseCreate, actor=Depends(admin)) -> BaseInfo:
    return await catalog.create(actor, body.model_dump())


@router.patch("/{kb_id}")
async def edit(kb_id: str, body: BaseEdit, actor=Depends(admin)) -> BaseInfo:
    return await catalog.edit(actor.tenant, kb_id, body.model_dump(exclude_unset=True))


@router.delete("/{kb_id}", status_code=204)
async def retire(kb_id: str, actor=Depends(admin)):
    await catalog.retire(actor.tenant, kb_id)
