"""路线归属交接接口：发起/生效/作废换区凭证，以及按账号查询下一步可办事项。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services import service_for
from app.services.errors import DomainError
from app.store import store

router = APIRouter(prefix="/api/route-handovers", tags=["路线归属交接"])


class HandoverCreatePayload(BaseModel):
    route_id: int
    target_region: str
    target_team: str
    actor_id: str
    remark: str | None = None


class HandoverActionPayload(BaseModel):
    actor_id: str
    remark: str | None = None


class PlanContextPayload(BaseModel):
    actor_id: str
    voucher_no: str | None = None


def _actor(actor_id: str) -> dict[str, Any]:
    return service_for("account").get_actor(actor_id)


@router.post("", response_model=ActionResult)
def create_handover(payload: HandoverCreatePayload) -> ActionResult:
    """具备移交权限的主管为指定路线发起换区凭证（在途）。"""
    try:
        actor = _actor(payload.actor_id)
        voucher = service_for("route_transfer").create_transfer(
            payload.route_id,
            payload.target_region,
            payload.target_team,
            actor,
            payload.remark or "",
        )
    except DomainError as exc:
        return ActionResult(ok=False, message=exc.message)
    return ActionResult(ok=True, message=f"换区凭证 {voucher['凭证编号']} 已发起，等待生效", entry=voucher)


@router.post("/{voucher_id}/activate", response_model=ActionResult)
def activate_handover(voucher_id: int, payload: HandoverActionPayload) -> ActionResult:
    """交接双方主管确认凭证生效：切换路线归属并处理原班组在途计划。"""
    try:
        actor = _actor(payload.actor_id)
        voucher = service_for("route_transfer").activate(voucher_id, actor)
    except DomainError as exc:
        return ActionResult(ok=False, message=exc.message)
    return ActionResult(ok=True, message=f"换区凭证 {voucher['凭证编号']} 已生效，路线归属完成切换", entry=voucher)


@router.post("/{voucher_id}/cancel", response_model=ActionResult)
def cancel_handover(voucher_id: int, payload: HandoverActionPayload) -> ActionResult:
    try:
        actor = _actor(payload.actor_id)
        voucher = service_for("route_transfer").cancel(voucher_id, actor)
    except DomainError as exc:
        return ActionResult(ok=False, message=exc.message)
    return ActionResult(ok=True, message=f"换区凭证 {voucher['凭证编号']} 已作废", entry=voucher)


@router.get("/routes/{route_id}/next-steps")
def route_next_steps(route_id: int, actor_id: str) -> dict[str, Any]:
    """从某个账号视角，查看指定路线及其计划当前可以办理的下一步。"""
    try:
        actor = _actor(actor_id)
    except DomainError as exc:
        return {"ok": False, "message": exc.message, "route": None, "actions": [], "plans": []}

    route = store.find("patrol_route", route_id)
    if route is None:
        return {"ok": False, "message": f"路线 {route_id} 不存在", "route": None, "actions": [], "plans": []}

    transfer_svc = service_for("route_transfer")
    plan_svc = service_for("patrol_plan")
    in_flight = transfer_svc.in_flight_for_route(route_id)
    effective = transfer_svc.effective_voucher_for_route(route_id)

    route_actions: list[dict[str, str]] = []
    if actor.get("can_transfer") and str(actor.get("所属区域")) == str(route.get("归属区域")):
        if in_flight is None and route.get("status") != "已停用":
            route_actions.append({"action": "发起交接", "hint": "生成在途换区凭证，把路线交给另一区域"})
    if in_flight is not None and actor.get("can_transfer") and str(actor.get("所属区域")) in (
        str(in_flight.get("原所属区域")), str(in_flight.get("现所属区域"))
    ):
        route_actions.append({"action": "凭证生效", "voucher_id": in_flight["id"],
                              "hint": f"确认 {in_flight['凭证编号']} 生效并切换归属"})
        route_actions.append({"action": "作废凭证", "voucher_id": in_flight["id"], "hint": "放弃本次交接"})

    plans_payload: list[dict[str, Any]] = []
    for plan in store.rows("patrol_plan"):
        if int(plan.get("关联路线ID", 0)) != route_id:
            continue
        hints: list[dict[str, str]] = []
        for item in plan_svc.next_actions(plan, actor):
            action = item["action"]
            hint = item.get("hint", action)
            if action == "确认计划" and effective is not None and "凭证" not in hint:
                hint = f"确认计划（需消费换区凭证 {effective['凭证编号']}）"
            hints.append({"action": action, "hint": hint})
        if plan.get("status") == "待跟进":
            hints.append({"action": "查看回执", "hint": "原班组计划已留存，可在办理回执中查询办理经过"})
        plans_payload.append({
            "plan_id": plan["id"],
            "计划名称": plan.get("计划名称", ""),
            "status": plan.get("status"),
            "负责班组": plan.get("负责班组"),
            "原负责班组": plan.get("原负责班组"),
            "换区凭证": plan.get("换区凭证", ""),
            "actions": hints,
        })

    return {
        "ok": True,
        "message": "ok",
        "actor": {"账号编号": actor.get("账号编号"), "姓名": actor.get("姓名"),
                  "所属区域": actor.get("所属区域"), "所属班组": actor.get("所属班组"),
                  "can_transfer": bool(actor.get("can_transfer"))},
        "route": {"id": route["id"], "路线名称": route.get("路线名称"),
                  "归属区域": route.get("归属区域"), "负责班组": route.get("负责班组"),
                  "归属沿革": route.get("归属沿革")},
        "in_flight_voucher": in_flight,
        "effective_voucher": effective,
        "actions": route_actions,
        "plans": plans_payload,
    }


@router.post("/plans/{plan_id}/confirm", response_model=ActionResult)
def confirm_plan_with_voucher(plan_id: int, payload: PlanContextPayload) -> ActionResult:
    """确认巡检计划；已交接路线必须随请求提交换区凭证，由服务层消费凭证。"""
    try:
        actor = _actor(payload.actor_id)
        entry, message = service_for("patrol_plan").run_action(
            plan_id, "确认计划", actor=actor,
            context={"voucher_no": payload.voucher_no} if payload.voucher_no else {},
        )
    except DomainError as exc:
        return ActionResult(ok=False, message=exc.message)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
