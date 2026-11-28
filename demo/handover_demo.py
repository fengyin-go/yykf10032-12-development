#!/usr/bin/env python3
"""路线归属交接端到端演练（仅用标准库，通过真实 HTTP 接口驱动后端）。

叙事顺序严格对应需求：
1. 西区主管把包装线路线（路线#7）从西区/巡检三组交给东区/巡检四组。
2. 在途窗口内，西区旧班组点确认周五计划，应被拒绝。
3. 东区主管让换区凭证生效；查看西区、东区各自的下一步。
4. 东区新班组凭凭证确认周五计划并真正排班；西区仍能查到原申请的办理经过。
5. 无移交权限的另一区账号发起同样交接，现行归属不变。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
ROUTE_ID = 7
FRIDAY_PLAN = 9


def call(method: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {"ok": False, "http_status": exc.code, "message": exc.read().decode("utf-8")}


def show(title: str, result: dict) -> None:
    print(f"\n=== {title} ===")
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main() -> int:
    print(">>> 健康检查：", call("GET", "/api/health"))

    # 初始归属
    route = call("GET", f"/api/patrol_route/{ROUTE_ID}")
    print(f"\n[初始] 路线#7 归属：{route['归属区域']} / {route['负责班组']}")

    # 1) 无移交权限的另一区账号先试一次——必须失败且归属不变（先做反例）。
    bad = call("POST", "/api/route-handovers", {
        "route_id": ROUTE_ID, "target_region": "东区",
        "target_team": "巡检四组", "actor_id": "OPS-NORTH",
    })
    show("反例：北区无移交权限账号发起交接", bad)
    route_after_bad = call("GET", f"/api/patrol_route/{ROUTE_ID}")
    print(f"[校验] 归属未变：{route_after_bad['归属区域']} / {route_after_bad['负责班组']}")
    if bad.get("ok") or route_after_bad["归属区域"] != "西区":
        return 1

    # 2) 具备资格的西区主管发起交接，生成在途换区凭证。
    started = call("POST", "/api/route-handovers", {
        "route_id": ROUTE_ID, "target_region": "东区",
        "target_team": "巡检四组", "actor_id": "SUP-WEST",
        "remark": "包装线随产能调整移交东区",
    })
    show("西区主管发起换区交接", started)
    if not started.get("ok"):
        return 1
    voucher_id = started["entry"]["id"]
    voucher_no = started["entry"]["凭证编号"]

    # 3) 两次确认在途：西区旧班组此时点确认周五计划，应被拦下。
    blocked = call("POST", f"/api/patrol_plan/{FRIDAY_PLAN}/actions", {
        "action": "确认计划", "actor_id": "LEAD-WEST-G3",
    })
    show("在途窗口内西区旧班组确认周五计划（应拒绝）", blocked)
    if blocked.get("ok"):
        return 1

    # 4) 东区主管确认凭证生效，路线归属切换，原班组未送完计划转待跟进。
    activated = call("POST", f"/api/route-handovers/{voucher_id}/activate",
                     {"actor_id": "SUP-EAST"})
    show("东区主管确认换区凭证生效", activated)
    if not activated.get("ok"):
        return 1
    route_now = call("GET", f"/api/patrol_route/{ROUTE_ID}")
    print(f"[校验] 路线#7 现行归属：{route_now['归属区域']} / {route_now['负责班组']}")
    print(f"[校验] 归属沿革：{route_now['归属沿革']}")

    # 5) 交接后西区旧班组再试确认/新建普通计划，仍被拒绝。
    old_confirm = call("POST", f"/api/patrol_plan/{FRIDAY_PLAN}/actions", {
        "action": "确认计划", "actor_id": "LEAD-WEST-G3",
    })
    show("交接后西区旧班组再确认周五计划（应拒绝）", old_confirm)
    if old_confirm.get("ok"):
        return 1

    # 6) 从西区、东区两个视角查看下一步。
    west_steps = call("GET", f"/api/route-handovers/routes/{ROUTE_ID}/next-steps?actor_id=LEAD-WEST-G3")
    east_steps = call("GET", f"/api/route-handovers/routes/{ROUTE_ID}/next-steps?actor_id=LEAD-EAST-G4")
    show("西区旧班组视角的下一步", west_steps)
    show("东区新班组视角的下一步", east_steps)

    # 7) 东区新班组不带凭证先确认——应被要求提交凭证。
    no_voucher = call("POST", "/api/route-handovers/plans/9/confirm",
                      {"actor_id": "LEAD-EAST-G4"})
    show("东区新班组无凭证确认（应拒绝）", no_voucher)
    if no_voucher.get("ok"):
        return 1

    # 8) 东区新班组消费换区凭证确认周五计划。
    confirmed = call("POST", "/api/route-handovers/plans/9/confirm",
                     {"actor_id": "LEAD-EAST-G4", "voucher_no": voucher_no})
    show("东区新班组凭换区凭证确认周五计划", confirmed)
    if not confirmed.get("ok"):
        return 1

    # 9) 同一张凭证不能再用于第二次确认（再登记一张同路线计划试一次）。
    second_plan = call("POST", "/api/patrol_plan", {
        "values": {
            "关联路线": "7", "巡检区域": "G区包装车间", "巡检周期": "单次",
            "计划开始": "2026-12-05", "计划名称": "包装线补检计划",
        },
        "actor_id": "LEAD-EAST-G4",
    })
    second_id = second_plan["entry"]["id"]
    reuse = call("POST", f"/api/route-handovers/plans/{second_id}/confirm",
                 {"actor_id": "LEAD-EAST-G4", "voucher_no": voucher_no})
    show("同一张凭证二次确认（应拒绝，保证周五只一个班组能排班）", reuse)
    if reuse.get("ok"):
        return 1

    # 10) 具备资格的东区班组真正排周五的班。
    scheduled = call("POST", f"/api/patrol_plan/{FRIDAY_PLAN}/actions", {
        "action": "排班下发", "actor_id": "LEAD-EAST-G4",
    })
    show("东区巡检四组排班下发周五计划", scheduled)
    if not scheduled.get("ok"):
        return 1

    # 11) 西区旧班组查看办理回执，仍能追溯原申请的处理经过和原负责班组。
    receipts = call("GET", "/api/receipt?size=200")
    west_receipts = [r for r in receipts["items"] if r.get("原负责班组") == "巡检三组"]
    show(f"西区巡检三组可查的办理回执（共 {len(west_receipts)} 条）",
         {"items": west_receipts, "total": len(west_receipts)})
    types = {r["回执类型"] for r in west_receipts}
    expected = {"交接发起", "交接生效", "原班计划留存", "移交前办理", "凭证消费", "计划确认", "排班下发"}
    print(f"[校验] 回执类型覆盖：{sorted(types)}")
    if not expected.issubset(types):
        print(f"[缺失] {expected - types}")
        return 1

    # 12) 移交前实际办过的季度计划仍能查到原负责班组。
    quarter = call("GET", "/api/patrol_plan/7")
    print(f"[校验] 移交前季度计划负责班组：{quarter['原负责班组']} / 状态 {quarter['status']}")
    if quarter["原负责班组"] != "巡检三组":
        return 1

    print("\n✅ 全部交接、权限、凭证消费与回执追溯断言通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
