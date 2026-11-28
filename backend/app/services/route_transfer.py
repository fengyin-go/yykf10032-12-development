"""换区凭证领域服务：实现巡检路线按覆盖区域的归属交接。

一条路线同一时刻只允许存在一张在途（待生效）凭证；凭证生效后路线归属切到
新区域/新班组，原班组尚未送完的计划转入「待跟进」并逐张留存办理回执。
生效凭证在新班组确认计划时被消费，消费后同一张凭证不能再用于第二次确认，
从而保证同一份周五计划只有一个负责班组能拿去排班。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.errors import DomainError
from app.store import store

# 在途 = 还没有结论的交接凭证，同一路线只允许一张。
IN_FLIGHT_STATUS = "待生效"
# 移交前原班组尚未送完、需要交接后继续跟进的计划状态。
PENDING_HANDOFF_STATUS = "待跟进"


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


class RouteTransferService(BaseModuleService):
    MODULE = "route_transfer"
    ENTITY = "换区凭证"
    LIST_FIELDS = [
        "凭证编号", "关联路线", "路线名称", "原所属区域", "现所属区域",
        "原负责班组", "现负责班组", "发起账号", "生效账号", "发起日期",
        "生效日期", "交接说明",
    ]
    REQUIRED_FIELDS = ["关联路线", "原所属区域", "现所属区域", "原负责班组", "现负责班组"]
    STATUS_ORDER = ["待生效", "已生效", "已作废"]
    ACTION_RULES = {"凭证生效": "已生效", "作废凭证": "已作废"}
    NEGATIVE_ACTIONS = ["作废凭证"]

    # ------------------------------------------------------------------
    # 查询辅助
    # ------------------------------------------------------------------
    def in_flight_for_route(self, route_id: int) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if int(row.get("关联路线ID", 0)) == route_id and row.get("status") == IN_FLIGHT_STATUS:
                return row
        return None

    def effective_voucher_for_route(self, route_id: int) -> dict[str, Any] | None:
        """返回路线当前仍可使用的生效凭证（已被消费的凭证不再可用）。"""
        for row in store.rows(self.MODULE):
            if (
                int(row.get("关联路线ID", 0)) == route_id
                and row.get("status") == "已生效"
                and not row.get("已消费")
            ):
                return row
        return None

    def _next_voucher_no(self) -> str:
        seq = max((int(row.get("id", 0)) for row in store.rows(self.MODULE)), default=0) + 1
        return f"HQPZ-{datetime.now().year}-{seq:04d}"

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

    # ------------------------------------------------------------------
    # 发起交接：生成在途换区凭证
    # ------------------------------------------------------------------
    def create_transfer(
        self,
        route_id: int,
        target_region: str,
        target_team: str,
        actor: dict[str, Any],
        remark: str = "",
    ) -> dict[str, Any]:
        from app.services import service_for

        route = store.find("patrol_route", route_id)
        if route is None:
            raise DomainError(f"路线 {route_id} 不存在或已归档")
        if route.get("status") == "已停用":
            raise DomainError("已停用路线不能发起归属交接")

        from_region = str(route.get("归属区域", "")).strip()
        from_team = str(route.get("负责班组", "")).strip()
        target_region = str(target_region).strip()
        target_team = str(target_team).strip()
        if not target_region or not target_team:
            raise DomainError("交接必须指明目标区域和接收班组")
        if target_region == from_region:
            raise DomainError("目标区域与现行归属区域相同，无需交接")

        account_svc = service_for("account")
        account_svc.require_transfer_permission(actor, from_region)
        team_region = account_svc.team_region(target_team)
        if team_region and team_region != target_region:
            raise DomainError(f"班组 {target_team} 不属于 {target_region}，不能作为接收班组")

        if self.in_flight_for_route(route_id) is not None:
            raise DomainError("该路线已有在途换区凭证，须先生效或作废后才能再次发起")

        rows = store.rows(self.MODULE)
        voucher: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "status": IN_FLIGHT_STATUS,
            "pending": True,
            "abnormal": False,
            "凭证编号": self._next_voucher_no(),
            "关联路线ID": route_id,
            "关联路线": f"路线#{route_id} {route.get('路线名称', '')}",
            "路线名称": route.get("路线名称", ""),
            "原所属区域": from_region,
            "现所属区域": target_region,
            "原负责班组": from_team,
            "现负责班组": target_team,
            "发起账号": str(actor.get("账号编号")),
            "生效账号": "",
            "发起日期": _today(),
            "生效日期": "",
            "交接说明": remark,
            "已消费": False,
            "消费计划": "",
        }
        rows.append(voucher)
        self._write_receipt({
            "回执类型": "交接发起",
            "关联路线": voucher["关联路线"],
            "关联计划": "",
            "换区凭证": voucher["凭证编号"],
            "原负责班组": from_team,
            "现负责班组": target_team,
            "原所属区域": from_region,
            "现所属区域": target_region,
            "办理账号": str(actor.get("账号编号")),
            "办理说明": f"发起 {from_region}→{target_region} 路线归属交接，凭证待生效",
        })
        return voucher

    # ------------------------------------------------------------------
    # 凭证生效：切换路线归属并处理原班组在途计划
    # ------------------------------------------------------------------
    def activate(self, voucher_id: int, actor: dict[str, Any]) -> dict[str, Any]:
        from app.services import service_for

        voucher = store.find(self.MODULE, voucher_id)
        if voucher is None:
            raise DomainError(f"换区凭证 {voucher_id} 不存在")
        if voucher.get("status") != IN_FLIGHT_STATUS:
            raise DomainError(f"凭证当前状态为「{voucher.get('status')}」，不能生效")
        if not actor.get("can_transfer"):
            raise DomainError(
                f"账号 {actor.get('账号编号')} 没有路线归属交接权限，现行归属保持不变"
            )
        if str(actor.get("所属区域", "")) not in (
            str(voucher.get("原所属区域", "")), str(voucher.get("现所属区域", ""))
        ):
            raise DomainError("只有交接双方区域的主管才能确认凭证生效")

        route_id = int(voucher["关联路线ID"])
        route = store.find("patrol_route", route_id)
        if route is None:
            raise DomainError("凭证关联的路线已不存在，无法生效")
        old_team = str(voucher["原负责班组"])
        new_team = str(voucher["现负责班组"])
        old_region = str(voucher["原所属区域"])
        new_region = str(voucher["现所属区域"])

        # 1) 切换路线现行归属，同时保留归属沿革。
        route["负责班组"] = new_team
        route["归属区域"] = new_region
        route["最近交接"] = _today()
        history = str(route.get("归属沿革", "")).strip()
        route["归属沿革"] = (
            f"{history}；{_today()} {old_region}/{old_team}→{new_region}/{new_team}"
            f"（凭证{voucher['凭证编号']}）"
        ).lstrip("；")

        # 2) 处理原班组还没送完的计划，并给移交前办过的计划补齐回执。
        plan_rows = store.rows("patrol_plan")
        retained = 0
        for plan in plan_rows:
            if int(plan.get("关联路线ID", 0)) != route_id:
                continue
            original_team = str(plan.get("负责班组", ""))
            if plan.get("status") in ("草稿", "待确认") and original_team == old_team:
                plan["status"] = PENDING_HANDOFF_STATUS
                plan["pending"] = True
                plan["交接备注"] = (
                    f"路线已凭{voucher['凭证编号']}移交 {new_region}/{new_team}，"
                    "原班组不得再确认，待新班组按凭证接手"
                )
                receipt_type = "原班计划留存"
                retained += 1
                explanation = "原班组未送完计划随交接留存，等待新班组按凭证接手排班"
            else:
                receipt_type = "移交前办理"
                explanation = f"移交前由 {original_team} 实际办理，归属快照保留原负责班组"
            self._write_receipt({
                "回执类型": receipt_type,
                "关联路线": voucher["关联路线"],
                "关联计划": f"计划单#{plan.get('id')}",
                "换区凭证": voucher["凭证编号"],
                "原负责班组": original_team,
                "现负责班组": new_team,
                "原所属区域": old_region,
                "现所属区域": new_region,
                "办理账号": str(actor.get("账号编号")),
                "办理说明": explanation,
            })

        # 3) 凭证本身生效，等待新班组确认计划时消费。
        voucher["status"] = "已生效"
        voucher["pending"] = False
        voucher["生效日期"] = _today()
        voucher["生效账号"] = str(actor.get("账号编号"))
        voucher["已消费"] = False
        self._write_receipt({
            "回执类型": "交接生效",
            "关联路线": voucher["关联路线"],
            "关联计划": "",
            "换区凭证": voucher["凭证编号"],
            "原负责班组": old_team,
            "现负责班组": new_team,
            "原所属区域": old_region,
            "现所属区域": new_region,
            "办理账号": str(actor.get("账号编号")),
            "办理说明": f"路线归属已切换，{retained} 张原班组在途计划转入待跟进",
        })
        return voucher

    def cancel(self, voucher_id: int, actor: dict[str, Any]) -> dict[str, Any]:
        voucher = store.find(self.MODULE, voucher_id)
        if voucher is None:
            raise DomainError(f"换区凭证 {voucher_id} 不存在")
        if voucher.get("status") != IN_FLIGHT_STATUS:
            raise DomainError(f"凭证当前状态为「{voucher.get('status')}」，不能作废")
        if not actor.get("can_transfer"):
            raise DomainError(
                f"账号 {actor.get('账号编号')} 没有路线归属交接权限，现行归属保持不变"
            )
        if str(actor.get("所属区域", "")) != str(voucher.get("原所属区域", "")):
            raise DomainError("只有原归属区域的主管才能作废交接凭证")
        voucher["status"] = "已作废"
        voucher["pending"] = False
        self._write_receipt({
            "回执类型": "凭证作废",
            "关联路线": voucher["关联路线"],
            "关联计划": "",
            "换区凭证": voucher["凭证编号"],
            "原负责班组": voucher["原负责班组"],
            "现负责班组": voucher["现负责班组"],
            "原所属区域": voucher["原所属区域"],
            "现所属区域": voucher["现所属区域"],
            "办理账号": str(actor.get("账号编号")),
            "办理说明": "交接凭证作废，路线归属维持原样",
        })
        return voucher

    # ------------------------------------------------------------------
    # 供巡检计划服务调用：消费生效凭证
    # ------------------------------------------------------------------
    def consume_voucher(self, voucher_no: str, plan: dict[str, Any], actor: dict[str, Any]) -> dict[str, Any]:
        voucher_no = str(voucher_no).strip()
        matched = None
        for row in store.rows(self.MODULE):
            if str(row.get("凭证编号")) == voucher_no:
                matched = row
                break
        if matched is None:
            raise DomainError(f"换区凭证 {voucher_no} 不存在")
        if matched.get("status") != "已生效":
            raise DomainError(f"换区凭证 {voucher_no} 状态为「{matched.get('status')}」，不能用于确认计划")
        if matched.get("已消费"):
            raise DomainError(
                f"换区凭证 {voucher_no} 已被计划单 {matched.get('消费计划')} 消费，"
                "同一路线同一交接只允许一个负责班组排班"
            )
        route_id = int(matched["关联路线ID"])
        if int(plan.get("关联路线ID", 0)) != route_id:
            raise DomainError("换区凭证与计划所属路线不一致")
        # 计划在交接生效时仍保留原班组快照，因此按操作账号所属班组校验接收方。
        if str(actor.get("所属班组", "")) != str(matched.get("现负责班组", "")):
            raise DomainError("只有凭证上的接收班组才能凭该凭证确认计划")
        matched["已消费"] = True
        matched["消费计划"] = f"计划单#{plan.get('id')}"
        plan["换区凭证"] = voucher_no
        plan["凭证消费日期"] = _today()
        self._write_receipt({
            "回执类型": "凭证消费",
            "关联路线": matched["关联路线"],
            "关联计划": f"计划单#{plan.get('id')}",
            "换区凭证": voucher_no,
            "原负责班组": matched["原负责班组"],
            "现负责班组": matched["现负责班组"],
            "原所属区域": matched["原所属区域"],
            "现所属区域": matched["现所属区域"],
            "办理账号": str(actor.get("账号编号")),
            "办理说明": "新班组确认计划时消费换区凭证，计划可继续排班",
        })
        return matched

    def next_actions(self, entry: dict[str, Any], actor: dict[str, Any] | None = None) -> list[str]:
        if entry.get("status") != IN_FLIGHT_STATUS or actor is None:
            return []
        if not actor.get("can_transfer"):
            return []
        regions = {str(entry.get("原所属区域", "")), str(entry.get("现所属区域", ""))}
        if str(actor.get("所属区域", "")) in regions:
            return ["凭证生效", "作废凭证"]
        return []

    def run_action(
        self,
        entry_id: int,
        action: str,
        *,
        actor: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        # 通用动作入口也必须走交接领域逻辑，避免直接改状态而跳过归属切换和回执。
        if action == "凭证生效":
            if actor is None:
                raise DomainError("未提供操作账号，无法确认凭证生效")
            voucher = self.activate(entry_id, actor)
            return voucher, f"换区凭证 {voucher['凭证编号']} 已生效，路线归属完成切换"
        if action == "作废凭证":
            if actor is None:
                raise DomainError("未提供操作账号，无法作废凭证")
            voucher = self.cancel(entry_id, actor)
            return voucher, f"换区凭证 {voucher['凭证编号']} 已作废"
        return super().run_action(entry_id, action, actor=actor, context=context)
