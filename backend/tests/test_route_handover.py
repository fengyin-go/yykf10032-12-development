"""路线归属交接领域测试。

覆盖需求中的关键规则：
1. 换区凭证的发起权限：只有移交区域、具备移交权限的主管能发起。
2. 同一路线只允许一张在途凭证；在途窗口内原班组确认普通计划被拒。
3. 凭证生效切换路线归属，原班组未送完计划转「待跟进」并留存回执，
   移交前已办计划保留原负责班组且可查回执。
4. 已交接路线原班组不能再新建/确认普通计划。
5. 新班组确认计划必须消费生效凭证；凭证只能消费一次，周五计划最终只有
   一个负责班组能进入排班。
6. 无移交权限的另一区账号发起同样请求，现行归属不发生变化。
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.seed import SEED_ROWS as _ORIGINAL_SEED
from app.store import store
from app.services import service_for
from app.services.errors import DomainError

PACK_ROUTE_ID = 7
FRIDAY_PLAN_ID = 9
QUARTER_PLAN_ID = 7


def _reset_store():
    store._tables = {
        name: [dict(row) for row in rows] for name, rows in _ORIGINAL_SEED.items()
    }


def _actor(account_no: str):
    return service_for("account").get_actor(account_no)


@pytest.fixture(autouse=True)
def reset():
    _reset_store()
    yield
    _reset_store()


class TestHandoverPermission:
    def test_unprivileged_account_cannot_start_handover(self):
        """无移交权限的另一区账号发起同样请求，现行归属不变。"""
        route_before = dict(store.find("patrol_route", PACK_ROUTE_ID))
        svc = service_for("route_transfer")
        with pytest.raises(DomainError):
            svc.create_transfer(PACK_ROUTE_ID, "东区", "巡检四组", _actor("OPS-NORTH"))
        route_after = store.find("patrol_route", PACK_ROUTE_ID)
        assert route_after["归属区域"] == route_before["归属区域"] == "西区"
        assert route_after["负责班组"] == route_before["负责班组"] == "巡检三组"
        assert store.rows("route_transfer") == []

    def test_other_region_supervisor_cannot_handover_west_route(self):
        """北区主管虽有移交权限，但不归属西区，不能交出西区路线。"""
        svc = service_for("route_transfer")
        with pytest.raises(DomainError):
            svc.create_transfer(PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-NORTH"))
        assert store.find("patrol_route", PACK_ROUTE_ID)["归属区域"] == "西区"

    def test_wrong_target_team_region_rejected(self):
        svc = service_for("route_transfer")
        with pytest.raises(DomainError):
            svc.create_transfer(PACK_ROUTE_ID, "东区", "巡检三组", _actor("SUP-WEST"))

    def test_qualified_supervisor_starts_in_flight_voucher(self):
        svc = service_for("route_transfer")
        voucher = svc.create_transfer(
            PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"), "包装线换区")
        assert voucher["status"] == "待生效"
        assert voucher["原所属区域"] == "西区"
        assert voucher["现所属区域"] == "东区"
        # 发起即留存一张交接发起回执。
        receipts = store.rows("receipt")
        assert any(r["回执类型"] == "交接发起" for r in receipts)

    def test_only_one_in_flight_voucher_per_route(self):
        svc = service_for("route_transfer")
        svc.create_transfer(PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        with pytest.raises(DomainError):
            svc.create_transfer(PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))


class TestInFlightConflict:
    def test_old_team_confirm_blocked_while_handover_in_flight(self):
        """两次确认在途：原班组点确认计划时主管正在把路线交给另一区域，必须拒绝。"""
        transfer_svc = service_for("route_transfer")
        transfer_svc.create_transfer(PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        plan_svc = service_for("patrol_plan")
        entry, message = plan_svc.run_action(
            FRIDAY_PLAN_ID, "确认计划", actor=_actor("LEAD-WEST-G3"))
        assert entry is None
        assert "在途换区凭证" in message
        # 计划仍是待确认，归属没有变化。
        assert store.find("patrol_plan", FRIDAY_PLAN_ID)["status"] == "待确认"

    def test_old_team_cannot_create_new_plan_while_in_flight(self):
        transfer_svc = service_for("route_transfer")
        transfer_svc.create_transfer(PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        plan_svc = service_for("patrol_plan")
        with pytest.raises(DomainError):
            plan_svc.create_entry(
                {"关联路线": "7", "巡检区域": "G区包装车间", "巡检周期": "单次",
                 "负责班组": "巡检三组", "计划开始": "2026-12-05"},
                actor=_actor("LEAD-WEST-G3"),
            )


class TestVoucherActivation:
    def _activated_voucher(self):
        svc = service_for("route_transfer")
        voucher = svc.create_transfer(
            PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        return svc.activate(voucher["id"], _actor("SUP-EAST"))

    def test_activation_switches_ownership_and_keeps_history(self):
        voucher = self._activated_voucher()
        assert voucher["status"] == "已生效"
        route = store.find("patrol_route", PACK_ROUTE_ID)
        assert route["归属区域"] == "东区"
        assert route["负责班组"] == "巡检四组"
        assert "西区/巡检三组→东区/巡检四组" in route["归属沿革"]
        assert route["最近交接"]

    def test_unfinished_old_team_plan_moves_to_follow_up_with_receipt(self):
        self._activated_voucher()
        friday = store.find("patrol_plan", FRIDAY_PLAN_ID)
        assert friday["status"] == "待跟进"
        assert friday["负责班组"] == "巡检三组"  # 负责班组字段先保留，待新班组凭证确认时切换
        receipts = store.rows("receipt")
        assert any(r["回执类型"] == "原班计划留存"
                   and r["关联计划"] == f"计划单#{FRIDAY_PLAN_ID}" for r in receipts)

    def test_pre_handover_executed_plan_keeps_original_team_and_receipt(self):
        self._activated_voucher()
        quarter = store.find("patrol_plan", QUARTER_PLAN_ID)
        # 移交前已确认并实际办过的计划，归属快照仍是原班组。
        assert quarter["原负责班组"] == "巡检三组"
        assert quarter["负责班组"] == "巡检三组"
        assert quarter["status"] == "已确认"
        receipts = store.rows("receipt")
        matched = [r for r in receipts
                   if r["回执类型"] == "移交前办理" and r["关联计划"] == f"计划单#{QUARTER_PLAN_ID}"]
        assert matched and matched[0]["原负责班组"] == "巡检三组"

    def test_unprivileged_activation_rejected(self):
        svc = service_for("route_transfer")
        voucher = svc.create_transfer(
            PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        with pytest.raises(DomainError):
            svc.activate(voucher["id"], _actor("OPS-NORTH"))
        assert store.find("patrol_route", PACK_ROUTE_ID)["归属区域"] == "西区"


class TestPostHandoverPlanRules:
    def _handover_done(self):
        svc = service_for("route_transfer")
        voucher = svc.create_transfer(
            PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        svc.activate(voucher["id"], _actor("SUP-EAST"))
        return store.rows("route_transfer")[0]

    def test_old_team_cannot_confirm_or_create_after_handover(self):
        self._handover_done()
        plan_svc = service_for("patrol_plan")
        entry, message = plan_svc.run_action(
            FRIDAY_PLAN_ID, "确认计划", actor=_actor("LEAD-WEST-G3"))
        assert entry is None
        assert "原班组" in message
        with pytest.raises(DomainError):
            plan_svc.create_entry(
                {"关联路线": "7", "巡检区域": "G区包装车间", "巡检周期": "单次",
                 "负责班组": "巡检三组", "计划开始": "2026-12-05"},
                actor=_actor("LEAD-WEST-G3"),
            )

    def test_new_team_confirm_requires_voucher_number(self):
        self._handover_done()
        plan_svc = service_for("patrol_plan")
        entry, message = plan_svc.run_action(
            FRIDAY_PLAN_ID, "确认计划", actor=_actor("LEAD-EAST-G4"))
        assert entry is None
        assert "换区凭证" in message

    def test_new_team_consumes_voucher_and_takes_friday_plan(self):
        voucher = self._handover_done()
        plan_svc = service_for("patrol_plan")
        entry, message = plan_svc.run_action(
            FRIDAY_PLAN_ID, "确认计划", actor=_actor("LEAD-EAST-G4"),
            context={"voucher_no": voucher["凭证编号"]})
        assert entry is not None and entry["status"] == "已确认"
        assert entry["负责班组"] == "巡检四组"
        assert entry["换区凭证"] == voucher["凭证编号"]
        refreshed = store.find("route_transfer", voucher["id"])
        assert refreshed["已消费"] is True
        assert any(r["回执类型"] == "凭证消费" for r in store.rows("receipt"))
        assert "消费换区凭证" in message

    def test_voucher_consumed_only_once_second_confirm_rejected(self):
        """同一份周五计划最多一个负责班组能用于排班：凭证二次使用被拒。"""
        voucher = self._handover_done()
        plan_svc = service_for("patrol_plan")
        plan_svc.run_action(
            FRIDAY_PLAN_ID, "确认计划", actor=_actor("LEAD-EAST-G4"),
            context={"voucher_no": voucher["凭证编号"]})
        # 新班组再登记一张同路线计划，试图再次用同一张凭证确认。
        second, missing = plan_svc.create_entry(
            {"关联路线": "7", "巡检区域": "G区包装车间", "巡检周期": "单次",
             "负责班组": "巡检四组", "计划开始": "2026-12-05",
             "计划名称": "包装线补检计划"},
            actor=_actor("LEAD-EAST-G4"))
        assert missing == [] and second is not None
        with pytest.raises(DomainError):
            plan_svc.run_action(
                second["id"], "确认计划", actor=_actor("LEAD-EAST-G4"),
                context={"voucher_no": voucher["凭证编号"]})

    def test_only_responsible_team_can_schedule_friday_shift(self):
        voucher = self._handover_done()
        plan_svc = service_for("patrol_plan")
        # 旧班组尝试排班：计划还没被新班组确认，直接拒绝。
        entry, message = plan_svc.run_action(
            FRIDAY_PLAN_ID, "排班下发", actor=_actor("LEAD-WEST-G3"))
        assert entry is None
        # 新班组消费凭证确认计划，再排班。
        plan_svc.run_action(
            FRIDAY_PLAN_ID, "确认计划", actor=_actor("LEAD-EAST-G4"),
            context={"voucher_no": voucher["凭证编号"]})
        entry, message = plan_svc.run_action(
            FRIDAY_PLAN_ID, "排班下发", actor=_actor("LEAD-EAST-G4"))
        assert entry is not None and entry["status"] == "已排班"
        tasks = [t for t in store.rows("patrol_task") if t["关联计划"] == f"PLAN-{FRIDAY_PLAN_ID:03d}"]
        assert len(tasks) == 1 and tasks[0]["执行人员"] == "巡检四组"
        # 已排班不能重复排班。
        again, _ = plan_svc.run_action(
            FRIDAY_PLAN_ID, "排班下发", actor=_actor("LEAD-EAST-G4"))
        assert again is None

    def test_old_team_still_can_trace_original_application_via_receipts(self):
        self._handover_done()
        # 旧班组视角：按原负责班组过滤办理回执，能查到周五计划的留存经过。
        receipts = [
            r for r in store.rows("receipt")
            if r["原负责班组"] == "巡检三组" and r["关联计划"] == f"计划单#{FRIDAY_PLAN_ID}"
        ]
        assert receipts
        assert all(r["现所属区域"] == "东区" for r in receipts)


class TestGenericActionEntry:
    def test_generic_action_routes_through_domain_logic(self):
        """通用动作入口触发凭证生效，也必须完成归属切换和回执留痕。"""
        svc = service_for("route_transfer")
        voucher = svc.create_transfer(
            PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        entry, message = svc.run_action(
            voucher["id"], "凭证生效", actor=_actor("SUP-EAST"))
        assert entry is not None and entry["status"] == "已生效"
        assert "已生效" in message
        assert store.find("patrol_route", PACK_ROUTE_ID)["负责班组"] == "巡检四组"

    def test_generic_action_without_actor_rejected(self):
        svc = service_for("route_transfer")
        voucher = svc.create_transfer(
            PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        with pytest.raises(DomainError):
            svc.run_action(voucher["id"], "凭证生效")

    def test_unprivileged_cancel_keeps_ownership(self):
        svc = service_for("route_transfer")
        voucher = svc.create_transfer(
            PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        with pytest.raises(DomainError):
            svc.cancel(voucher["id"], _actor("OPS-NORTH"))
        assert store.find("route_transfer", voucher["id"])["status"] == "待生效"
        assert store.find("patrol_route", PACK_ROUTE_ID)["归属区域"] == "西区"


class TestNextStepsView:
    def test_two_sides_see_different_next_steps(self):
        _reset_store()
        transfer_svc = service_for("route_transfer")
        voucher = transfer_svc.create_transfer(
            PACK_ROUTE_ID, "东区", "巡检四组", _actor("SUP-WEST"))
        transfer_svc.activate(voucher["id"], _actor("SUP-EAST"))

        from app.routers.handover import route_next_steps
        west = route_next_steps(PACK_ROUTE_ID, "LEAD-WEST-G3")
        east = route_next_steps(PACK_ROUTE_ID, "LEAD-EAST-G4")
        assert west["route"]["负责班组"] == "巡检四组"
        west_plan = next(p for p in west["plans"] if p["plan_id"] == FRIDAY_PLAN_ID)
        east_plan = next(p for p in east["plans"] if p["plan_id"] == FRIDAY_PLAN_ID)
        # 西区旧班组对周五计划没有可执行动作，只能看回执。
        assert [a["action"] for a in west_plan["actions"]] == ["查看回执"]
        # 移交前已办的季度计划，旧班组同样只剩只读，不能再排班下发。
        west_quarter = next(p for p in west["plans"] if p["plan_id"] == QUARTER_PLAN_ID)
        assert west_quarter["actions"] == []
        # 东区新班组看到的下一步是带凭证的确认计划。
        assert any(a["action"] == "确认计划" for a in east_plan["actions"])
        # 用唯一凭证编号而不是自增 id 定位，避免跨测试内存态污染。
        assert east["effective_voucher"]["凭证编号"] == voucher["凭证编号"]
