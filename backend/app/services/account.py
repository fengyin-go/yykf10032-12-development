"""账号领域服务：维护登录身份、所属区域/班组和换区交接权限。

巡检路线归属交接属于跨区域操作，只有带 `can_transfer` 的主管账号才能发起；
普通班组账号仅能在自己负责的路线上登记并确认普通计划。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.errors import DomainError
from app.store import store


class AccountService(BaseModuleService):
    MODULE = "account"
    ENTITY = "账号"
    LIST_FIELDS = ["账号编号", "姓名", "角色", "所属区域", "所属班组", "岗位说明"]
    REQUIRED_FIELDS = ["账号编号", "姓名", "角色", "所属区域"]
    STATUS_ORDER = ["启用", "停用"]
    ACTION_RULES = {"停用账号": "停用", "启用账号": "启用"}
    NEGATIVE_ACTIONS: list[str] = []

    def get_actor(self, actor_id: str | int | None) -> dict[str, Any]:
        """按账号编号解析当前操作人，缺失或停用一律拒绝后续领域动作。"""
        if actor_id is None or str(actor_id).strip() == "":
            raise DomainError("未提供操作账号，无法执行该操作")
        key = str(actor_id).strip()
        for row in store.rows(self.MODULE):
            if str(row.get("账号编号")) == key:
                if row.get("status") == "停用":
                    raise DomainError(f"账号 {key} 已停用，不能办理业务")
                return row
        raise DomainError(f"账号 {key} 不存在")

    def require_transfer_permission(
        self, actor: dict[str, Any], from_region: str
    ) -> dict[str, Any]:
        """校验移交权限：账号具备换区交接权限，且是被移交区域的主管。"""
        if not actor.get("can_transfer"):
            raise DomainError(
                f"账号 {actor.get('账号编号')} 没有路线归属交接权限，现行归属保持不变"
            )
        if str(actor.get("所属区域", "")).strip() != str(from_region).strip():
            raise DomainError(
                f"{actor.get('姓名')} 不是 {from_region} 的主管，不能把该区域的路线交出"
            )
        return actor

    def team_region(self, team: str) -> str:
        """根据班组账号登记反查班组所在区域，用于判断计划负责班组归属。"""
        for row in store.rows(self.MODULE):
            if str(row.get("所属班组", "")).strip() == str(team).strip():
                return str(row.get("所属区域", ""))
        return ""
