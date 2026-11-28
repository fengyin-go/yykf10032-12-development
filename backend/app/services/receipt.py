"""办理回执领域服务：交接与计划确认的每一步都留痕，原班组事后仍能查到办理经过。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ReceiptService(BaseModuleService):
    MODULE = "receipt"
    ENTITY = "办理回执"
    LIST_FIELDS = [
        "回执编号", "回执类型", "关联路线", "关联计划", "换区凭证",
        "原负责班组", "现负责班组", "原所属区域", "现所属区域",
        "办理账号", "办理说明", "办理日期",
    ]
    REQUIRED_FIELDS = ["回执编号", "回执类型", "办理账号"]
    STATUS_ORDER = ["已留存", "已归档"]
    ACTION_RULES = {"归档回执": "已归档"}
    NEGATIVE_ACTIONS: list[str] = []
