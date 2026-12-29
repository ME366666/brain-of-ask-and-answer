"""Collect API routers once, in deterministic order."""
from importlib import import_module
from pkgutil import iter_modules
from fastapi import APIRouter


def collect():
    api_router = APIRouter()
    for info in sorted(iter_modules(__path__), key=lambda item: item.name):
        if info.ispkg or info.name.startswith("_"):
            continue
        router = getattr(import_module(f"{__name__}.{info.name}"), "router", None)
        if isinstance(router, APIRouter):
            api_router.include_router(router)
    return api_router
