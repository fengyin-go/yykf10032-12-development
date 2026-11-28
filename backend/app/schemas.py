"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None
    # 操作账号 ID：换区交接、计划确认等领域动作需要据此做权限与归属判断。
    actor_id: str | None = None
    # 附加上下文，例如确认计划时携带的换区凭证编号。
    context: dict[str, Any] = Field(default_factory=dict)


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    actor_id: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
