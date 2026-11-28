"""巡检计划领域服务：计划归属跟随巡检路线，确认与排班都受换区交接约束。

规则要点：
- 路线已有在途换区凭证时，原班组的普通计划确认会被拒绝（两次确认在途的冲突场景）。
- 已交接路线不再接受原班组新建/确认普通计划；新班组确认计划必须消费生效凭证。
- 生效凭证只能被消费一次，因此同一份周五计划最多一个负责班组能进入排班。
- 移交前原班组实际办过的计划保留归属快照，并通过办理回执可追溯原负责班组。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.errors import DomainError
from app.store import store

HANDOFF_PENDING = "待跟进"
SCHEDULED = "已排班"


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


class PatrolPlanService(BaseModuleService):
    MODULE = "patrol_plan"
    ENTITY = "计划单"
    OPERATION_TERM = "确认计划"
    LIST_FIELDS = [
        "关联路线", "巡检区域", "归属区域", "负责班组", "原负责班组", "换区凭证",
        "巡检周期", "计划开始", "计划结束", "计划名称", "巡检内容", "标准要求",
        "交接备注", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联路线", "巡检区域", "巡检周期", "负责班组"]
    STATUS_ORDER = ["草稿", "待确认", "待跟进", "已确认", "已排班", "已终止"]
    ACTION_RULES = {
        "确认计划": "已确认",
        "调整周期": "待确认",
        "终止计划": "已终止",
        "排班下发": "已排班",
    }
    NEGATIVE_ACTIONS: list[str] = []

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    def _route_for_plan(self, plan: dict[str, Any]) -> dict[str, Any] | None:
        route_id = plan.get("关联路线ID")
        if route_id is None:
            return None
        return store.find("patrol_route", int(route_id))

    def _next_receipt_no(self) -> str:
        rows = store.rows("receipt")
        seq = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        return f"BLHZ-{datetime.now().year}-{seq:04d}"

    def _write_receipt(self, values: dict[str, Any]) -> dict[str, Any]:
        rows = store.rows("receipt")
        receipt = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "status": "已留存",
            "pending": False,
            "abnormal": False,
            "办理日期": _today(),
        }
        receipt.update(values)
        receipt.setdefault("回执编号", self._next_receipt_no())
        rows.append(receipt)
        return receipt

    def _resolve_route(self, values: dict[str, Any]) -> dict[str, Any]:
        raw = str(values.get("关联路线", "")).strip()
        if not raw:
            raise DomainError("登记计划必须填写关联路线")
        route: dict[str, Any] | None = None
        if raw.isdigit():
            route = store.find("patrol_route", int(raw))
        if route is None:
            for row in store.rows("patrol_route"):
                label = f"路线#{row.get('id')} {row.get('路线名称', '')}".strip()
                if str(row.get("路线名称", "")) == raw or label == raw:
                    route = row
                    break
        if route is None:
            raise DomainError(f"关联路线「{raw}」不存在")
        return route

    def _require_team_actor(self, actor: dict[str, Any]) -> str:
        team = str(actor.get("所属班组", "")).strip()
        if not team:
            raise DomainError(f"账号 {actor.get('账号编号')} 不属于任何巡检班组，不能办理班组计划")
        return team

    # ------------------------------------------------------------------
    # 登记计划：已交接路线不允许原班组再新建普通计划
    # ------------------------------------------------------------------
    def create_entry(
        self,
        values: dict[str, Any],
        *,
        actor: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, list[str]]:
        if actor is None:
            return None, ["操作账号"]
        team = str(actor.get("所属班组", "")).strip()
        if not team:
            raise DomainError(f"账号 {actor.get('账号编号')} 不属于巡检班组，不能登记巡检计划")
        route = self._resolve_route(values)
        from app.services import service_for
        transfer_svc = service_for("route_transfer")
        current_team = str(route.get("负责班组", "")).strip()

        if current_team != team:
            # 路线已经不在该班组名下（含已交接给其他区域的情况）。
            raise DomainError(
                f"路线「{route.get('路线名称')}」现归属 {current_team}，"
                f"{team} 不能再以原班组身份新建普通计划"
            )
        if transfer_svc.in_flight_for_route(int(route["id"])) is not None:
            raise DomainError("该路线有在途换区凭证，归属尚未落定，暂不接收新的普通计划")

        filled = dict(values)
        filled["关联路线"] = f"路线#{route['id']} {route.get('路线名称', '')}"
        filled.setdefault("巡检区域", route.get("覆盖区域", ""))
        filled["归属区域"] = route.get("归属区域", route.get("覆盖区域", ""))
        filled["负责班组"] = team
        filled["原负责班组"] = team
        filled.setdefault("计划名称", f"{route.get('路线名称', '')}-{_today()}计划")
        entry, missing = super().create_entry(filled)
        if entry is not None:
            entry["关联路线ID"] = int(route["id"])
            entry["换区凭证"] = ""
        return entry, missing

    # ------------------------------------------------------------------
    # 动作分派：在通用状态流转前做权限与归属校验
    # ------------------------------------------------------------------
    def run_action(
        self,
        entry_id: int,
        action: str,
        *,
        actor: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if actor is None:
            return None, "未提供操作账号，无法执行该操作"
        plan = store.find(self.MODULE, entry_id)
        if plan is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        context = context or {}

        if action == "确认计划":
            return self._confirm_plan(plan, actor, context)
        if action == "排班下发":
            return self._schedule(plan, actor)
        if action in ("调整周期", "终止计划"):
            team = self._require_team_actor(actor)
            if str(plan.get("负责班组", "")) != team:
                return None, f"只有当前负责班组 {plan.get('负责班组')} 才能{action}"
            if plan.get("status") == HANDOFF_PENDING:
                return None, "该计划已随路线交接转入待跟进，原班组不能再调整或终止"
        return super().run_action(entry_id, action)

    def _confirm_plan(self, plan: dict[str, Any], actor: dict[str, Any], context: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        from app.services import service_for

        team = self._require_team_actor(actor)
        if plan.get("status") == "已确认":
            return None, "计划已经确认，不能重复确认"
        if plan.get("status") == "已排班":
            return None, "计划已经排班下发，不能重复确认"
        if plan.get("status") == "已终止":
            return None, "计划已终止，不能确认"

        route = self._route_for_plan(plan)
        if route is None:
            return None, "计划关联的路线不存在，无法确认"
        transfer_svc = service_for("route_transfer")
        current_team = str(route.get("负责班组", "")).strip()
        plan_team = str(plan.get("负责班组", "")).strip()

        in_flight = transfer_svc.in_flight_for_route(int(route["id"]))

        # 场景一：交接在途。原班组点击确认计划，而主管正在把路线交给另一区域——拒绝。
        if in_flight is not None and team == str(in_flight.get("原负责班组", "")):
            return None, (
                f"路线「{route.get('路线名称')}」有在途换区凭证 {in_flight.get('凭证编号')}，"
                "归属交接未完成，原班组不能确认普通计划"
            )

        # 该路线发生过交接：只要存在生效凭证，任何确认都必须走凭证消费，
        # 已被消费的凭证会在 consume_voucher 处被拒绝（保证一张凭证只排一次班）。
        effective_voucher = transfer_svc.effective_voucher_for_route(int(route["id"]))
        route_has_handover = effective_voucher is not None or any(
            int(r.get("关联路线ID", 0)) == int(route["id"])
            for r in store.rows("route_transfer")
        )

        # 场景二：路线已交接，原班组确认被拒；新班组必须凭生效凭证确认。
        if current_team != plan_team or route_has_handover:
            if team == plan_team and team != current_team:
                return None, (
                    f"路线已移交 {current_team}，原班组 {team} 不能再确认该计划；"
                    "旧班组的办理回执仍可在办理回执中查询"
                )
            if team != current_team:
                return None, f"只有当前负责班组 {current_team} 才能确认该计划"
            voucher_no = str(context.get("voucher_no") or plan.get("换区凭证") or "").strip()
            if not voucher_no:
                return None, "该路线已交接，确认计划必须提交生效的换区凭证编号"
            # 消费凭证：凭证不存在/已消费/状态不对都会抛 DomainError。
            voucher = transfer_svc.consume_voucher(voucher_no, plan, actor)
            plan["负责班组"] = current_team
            plan["归属区域"] = route.get("归属区域", "")
            plan["原归属区域"] = voucher.get("原所属区域", "")
            message_tail = f"，已消费换区凭证 {voucher_no} 并发送给 {current_team} 继续排班"
        else:
            # 场景三：从未交接的普通确认，仍要拦住在途交接窗口。
            if in_flight is not None:
                return None, (
                    f"路线存在在途换区凭证 {in_flight.get('凭证编号')}，"
                    "须等交接生效或作废后才能确认计划"
                )
            if team != plan_team:
                return None, f"只有负责班组 {plan_team} 才能确认该计划"
            message_tail = ""

        plan["status"] = "已确认"
        plan["pending"] = False
        plan["abnormal"] = False
        self._write_receipt({
            "回执类型": "计划确认",
            "关联路线": plan.get("关联路线", ""),
            "关联计划": f"计划单#{plan.get('id')}",
            "换区凭证": str(plan.get("换区凭证", "")),
            "原负责班组": str(plan.get("原负责班组", plan_team)),
            "现负责班组": str(plan.get("负责班组", plan_team)),
            "原所属区域": str(route.get("覆盖区域", "")),
            "现所属区域": str(plan.get("归属区域", "")),
            "办理账号": str(actor.get("账号编号")),
            "办理说明": f"{actor.get('姓名')} 确认计划，计划进入可排班状态{message_tail}",
        })
        return plan, f"计划单已确认{message_tail}"

    def _schedule(self, plan: dict[str, Any], actor: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        team = self._require_team_actor(actor)
        if str(plan.get("负责班组", "")) != team:
            return None, f"只有当前负责班组 {plan.get('负责班组')} 才能排班下发"
        if plan.get("status") != "已确认":
            return None, f"计划当前状态为「{plan.get('status')}」，只有已确认计划才能排班下发"

        plan["status"] = SCHEDULED
        plan["pending"] = False
        # 排班即向巡检任务模块下发一张可执行任务单。
        task_rows = store.rows("patrol_task")
        task = {
            "id": max((int(row.get("id", 0)) for row in task_rows), default=0) + 1,
            "status": "待签到",
            "pending": True,
            "abnormal": False,
            "关联计划": f"PLAN-{int(plan['id']):03d}",
            "巡检设备": str(plan.get("关联路线", "")),
            "任务日期": str(plan.get("计划开始", _today())),
            "执行人员": team,
            "开始时间": "08:00",
            "结束时间": "12:00",
            "任务状态": "待执行",
            "备注说明": f"由计划单#{plan['id']} 排班下发，负责班组 {team}",
        }
        task_rows.append(task)
        self._write_receipt({
            "回执类型": "排班下发",
            "关联路线": plan.get("关联路线", ""),
            "关联计划": f"计划单#{plan.get('id')}",
            "换区凭证": str(plan.get("换区凭证", "")),
            "原负责班组": str(plan.get("原负责班组", plan.get("负责班组"))),
            "现负责班组": team,
            "原所属区域": str(plan.get("原归属区域", "")),
            "现所属区域": str(plan.get("归属区域", "")),
            "办理账号": str(actor.get("账号编号")),
            "办理说明": f"{team} 已将计划排入班次，生成巡检任务 PLAT-{task['id']:04d}",
        })
        return plan, f"计划已由 {team} 排班下发，并生成巡检任务 PLAT-{task['id']:04d}"

    def next_actions(self, entry: dict[str, Any], actor: dict[str, Any] | None = None) -> list[dict[str, str]]:
        if actor is None:
            return []
        team = str(actor.get("所属班组", "")).strip()
        actions: list[dict[str, str]] = []
        status = entry.get("status")
        route = self._route_for_plan(entry)
        current_team = str(route.get("负责班组", "")) if route else str(entry.get("负责班组", ""))
        is_current_owner = team == current_team
        # 待跟进计划：只有接走路线的现负责班组能凭凭证确认；原班组只能查回执。
        if status == HANDOFF_PENDING:
            if is_current_owner:
                actions.append({"action": "确认计划", "hint": "确认时需提交生效换区凭证编号"})
            return actions
        # 路线已交接给其他班组后，原班组在任何遗留计划上都不再有动作权限，只能查回执。
        if not is_current_owner:
            return actions
        if status in ("草稿", "待确认") and str(entry.get("负责班组", "")) == team:
            actions.append({"action": "确认计划"})
        if status == "已确认" and str(entry.get("负责班组", "")) == team:
            actions.append({"action": "排班下发"})
        if status in ("草稿", "待确认") and str(entry.get("负责班组", "")) == team:
            actions.extend([{"action": "调整周期"}, {"action": "终止计划"}])
        return actions
