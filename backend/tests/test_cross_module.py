"""跨模块集成测试：验证各模块服务增强后的联动行为正确性。

覆盖6个增强服务（check_result/fault_report/repair_order/meter_reading/safety_check/calibration）。
"""
from __future__ import annotations

import sys
import os
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _reload_all():
    """重置 seed + store 的数据表。

    通过直接替换 store._tables 实现隔离，避免 importlib.reload(app.store)
    生成新的 store 单例，导致已注册的领域服务仍绑定旧 store（跨文件测试会串数据）。
    """
    from app.seed import SEED_ROWS
    from app.store import store as fresh
    fresh._tables = {
        name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()
    }
    return fresh


# ============================================================
# check_result - 巡检记录
# ============================================================
class TestCheckResultIntegration:
    def test_review_abnormal_triggers_cross_flow(self):
        """审核异常记录触发跨模块数据流"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("check_result")
        entry, msg = svc.run_action(2, "审核结果")
        assert "跨模块" in msg
        assert entry["status"] == "审核通过"

    def test_review_normal_does_not_trigger_fault_flow(self):
        """审核正常记录不应创建故障上报（但可能触发巡检任务联动）"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("check_result")
        entry, msg = svc.run_action(3, "审核结果")
        assert entry is not None
        assert entry["status"] == "审核通过"
        # 正常记录不会创建故障上报
        fault_rows = store.rows("fault_report")
        assert len(fault_rows) == 8

    def test_review_rejected_returns_to_draft(self):
        """退回重检正确流转回草稿"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("check_result")
        entry, msg = svc.run_action(2, "退回重检")
        assert entry is not None
        assert entry["status"] == "草稿"

    def test_initiate_rework(self):
        """发起整修动作正确"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("check_result")
        entry, msg = svc.run_action(3, "发起整修")
        assert entry is not None
        assert entry["status"] == "已整改"


# ============================================================
# fault_report - 故障上报
# ============================================================
class TestFaultReportIntegration:
    def test_confirm_fault_creates_repair(self):
        """确认故障自动生成维修派单"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("fault_report")
        entry, msg = svc.run_action(3, "确认故障")
        assert "跨模块" in msg
        assert entry["status"] == "已确认"

    def test_upgrade_returns_to_pending(self):
        """升级等级回到待确认"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("fault_report")
        entry, msg = svc.run_action(3, "升级等级")
        assert entry is not None
        assert entry["status"] == "待确认"

    def test_mark_fixed(self):
        """标记修复正确流转"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("fault_report")
        entry, msg = svc.run_action(4, "标记修复")
        assert entry is not None
        assert entry["status"] == "已修复"


# ============================================================
# repair_order - 维修派单
# ============================================================
class TestRepairOrderIntegration:
    def test_finish_repair_triggers_flows(self):
        """完工汇报触发跨模块数据流"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("repair_order")
        entry, msg = svc.run_action(3, "完工汇报")
        assert "跨模块" in msg
        assert entry["status"] == "已完工"

    def test_accept_order(self):
        """接单维修正确流转"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("repair_order")
        entry, msg = svc.run_action(2, "接单维修")
        assert entry is not None
        assert entry["status"] == "维修中"


# ============================================================
# meter_reading - 仪表抄录
# ============================================================
class TestMeterReadingIntegration:
    def test_audit_abnormal_triggers_energy(self):
        """审核异常抄表触发能耗报警"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("meter_reading")
        entry, msg = svc.run_action(2, "审核抄表")
        assert "跨模块" in msg
        assert entry["status"] == "已审核"

    def test_audit_normal_no_trigger(self):
        """审核正常抄表不触发联动"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("meter_reading")
        entry, msg = svc.run_action(3, "审核抄表")
        assert "跨模块" not in msg

    def test_archive_record(self):
        """存档记录正确"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("meter_reading")
        entry, msg = svc.run_action(4, "存档记录")
        assert entry is not None
        assert entry["status"] == "已存档"


# ============================================================
# safety_check - 安全检查
# ============================================================
class TestSafetyCheckIntegration:
    def test_confirm_hazard_creates_maintain(self):
        """确认隐患创建整修保养任务"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("safety_check")
        entry, msg = svc.run_action(7, "确认隐患")
        assert "跨模块" in msg
        assert entry["status"] == "已确认"

    def test_accept_rectification(self):
        """验收整改正确流转"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("safety_check")
        entry, msg = svc.run_action(4, "验收整改")
        assert entry is not None
        assert entry["status"] == "已消除"


# ============================================================
# calibration - 设备校准
# ============================================================
class TestCalibrationIntegration:
    def test_mark_expired_updates_maintain(self):
        """标记过期更新保养记录"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("calibration")
        entry, msg = svc.run_action(8, "标记过期")
        assert "跨模块" in msg
        assert entry["status"] == "已过期"

    def test_schedule_recalibration(self):
        """安排复校回到待确认"""
        store = _reload_all()
        from app.services import service_for
        svc = service_for("calibration")
        entry, msg = svc.run_action(4, "安排复校")
        assert entry is not None
        assert entry["status"] == "待确认"


# ============================================================
# 其他模块基础测试
# ============================================================
class TestOtherModules:
    def test_equipment_confirm(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("equipment")
        entry, msg = svc.run_action(2, "确认台账")
        assert entry is not None
        assert entry["status"] == "已确认"

    def test_patrol_plan_confirm(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("patrol_plan")
        actor = service_for("account").get_actor("LEAD-G2")
        entry, msg = svc.run_action(2, "确认计划", actor=actor)
        assert entry is not None
        assert entry["status"] == "已确认"

    def test_patrol_task_check_in(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("patrol_task")
        entry, msg = svc.run_action(2, "签到巡检")
        assert entry is not None
        assert entry["status"] == "巡检中"

    def test_spare_part_borrow(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("spare_part")
        entry, msg = svc.run_action(2, "领用配件")
        assert entry is not None
        assert entry["status"] == "正常"

    def test_patrol_route_confirm(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("patrol_route")
        entry, msg = svc.run_action(2, "确认路线")
        assert entry is not None
        assert entry["status"] == "已确认"

    def test_energy_usage_sign(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("energy_usage")
        entry, msg = svc.run_action(2, "签认能耗")
        assert entry is not None
        assert entry["status"] == "已签认"

    def test_overtime_approve(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("overtime_work")
        entry, msg = svc.run_action(2, "批准加班")
        assert entry is not None
        assert entry["status"] == "已批准"

    def test_tools_approve(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("tools_borrow")
        entry, msg = svc.run_action(2, "批准借用")
        assert entry is not None
        assert entry["status"] == "已借出"

    def test_external_repair_accept(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("external_repair")
        entry, msg = svc.run_action(2, "验收修理")
        assert entry is not None
        assert entry["status"] == "验收通过"

    def test_check_standard_confirm(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("check_standard")
        entry, msg = svc.run_action(2, "确认标准")
        assert entry is not None
        assert entry["status"] == "已发布"

    def test_patrol_log_sign(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("patrol_log")
        entry, msg = svc.run_action(2, "签认日志")
        assert entry is not None
        assert entry["status"] == "已签认"

    def test_training_sign(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("training")
        entry, msg = svc.run_action(2, "签认培训")
        assert entry is not None
        assert entry["status"] == "已签认"

    def test_equip_transfer_accept(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("equip_transfer")
        entry, msg = svc.run_action(2, "确认接收")
        assert entry is not None
        assert entry["status"] == "已接收"

    def test_maintain_record_confirm(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("maintain_record")
        entry, msg = svc.run_action(2, "确认保养")
        assert entry is not None
        assert entry["status"] == "已确认"


# ============================================================
# 基础模块CRUD测试
# ============================================================
class TestBasicCRUD:
    def test_get_entry(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("equipment")
        entry = svc.get_entry(1)
        assert entry is not None
        assert entry["设备编号"] == "EQUI-0001"

    def test_list_entries(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("equipment")
        items, total = svc.list_entries(page=1, size=5)
        assert len(items) <= 5
        assert total >= 8

    def test_domain_snapshot(self):
        store = _reload_all()
        from app.services import service_for
        svc = service_for("equipment")
        snapshot = svc.domain_snapshot()
        assert snapshot["module"] == "equipment"
        assert snapshot["count"] >= 8