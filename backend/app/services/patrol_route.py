"""巡检路线领域服务：在通用骨架之上增加归属字段与交接可用动作判断。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PatrolRouteService(BaseModuleService):
    MODULE = "patrol_route"
    ENTITY = "路线"
    OPERATION_TERM = "确认路线"
    LIST_FIELDS = [
        "路线名称", "覆盖区域", "归属区域", "负责班组", "归属沿革", "最近交接",
        "巡检点位", "顺序编号", "预计耗时", "危险提示", "最近更新", "备注说明",
    ]
    REQUIRED_FIELDS = ["路线名称", "覆盖区域", "巡检点位"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已停用"]
    ACTION_RULES = {"确认路线": "已确认", "调整点位": "待确认", "停用路线": "已停用"}
    NEGATIVE_ACTIONS = ["停用路线"]

    def next_actions(self, entry: dict[str, Any], actor: dict[str, Any] | None = None) -> list[str]:
        actions = list(self.ACTION_RULES.keys())
        if actor is not None and actor.get("can_transfer"):
            from app.services import service_for
            transfer_svc = service_for("route_transfer")
            if transfer_svc.in_flight_for_route(int(entry["id"])) is None and entry.get("status") != "已停用":
                actions.append("发起交接")
        return actions
