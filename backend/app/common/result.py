from datetime import datetime
from typing import Any, List
from pydantic import BaseModel, Field

from .times import CST


class PageInfo(BaseModel):
    total: int
    list: List[Any] = Field(default_factory=list)


class Result(BaseModel):
    code: str
    msg: str
    data: Any = None

    @classmethod
    def success(cls, value):
        if isinstance(value, dict) and set(value) == {"items", "total"}:
            value = PageInfo(total=value["total"], list=value["items"]).model_dump()
        return cls(code="200", msg="请求成功", data=format_fields(value))

    @classmethod
    def error(cls, msg="请求失败", code="500"):
        return cls(code=str(code), msg=msg)


def format_fields(data):
    if isinstance(data, list):
        return [format_fields(item) for item in data]
    if not isinstance(data, dict):
        return data
    data = {key: format_fields(value) for key, value in data.items()}
    if "username" in data and data.get("role") in ("admin", "employee"):
        data["role"] = "ADMIN" if data["role"] == "admin" else "USER"
    for key in ("created", "create_time", "update_time"):
        if isinstance(data.get(key), str):
            stamp = datetime.fromisoformat(data[key])
            if stamp.tzinfo:
                stamp = stamp.astimezone(CST)
            data[key] = stamp.strftime("%Y-%m-%d %H:%M:%S")
    return data
