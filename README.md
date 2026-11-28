# 设备运维协作台

巡检员、设备主管和维修班组协同制定巡检计划、记录巡检结果、上报设备故障并跟踪维修进度。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 设备台账 | `equipment` | 设备 | 设备编号、设备名称、规格型号 |
| 巡检计划 | `patrol_plan` | 计划单 | 巡检区域、巡检周期、负责班组 |
| 巡检任务 | `patrol_task` | 任务单 | 关联计划、巡检设备、任务日期 |
| 巡检记录 | `check_result` | 巡检记录 | 关联任务、巡检项目、检查结果 |
| 故障上报 | `fault_report` | 故障单 | 故障设备、故障现象、发现时间 |
| 维修派单 | `repair_order` | 维修单 | 关联故障、维修班组、维修人员 |
| 配件管理 | `spare_part` | 配件 | 配件编号、配件名称、适用设备 |
| 巡检路线 | `patrol_route` | 路线 | 路线名称、覆盖区域、归属区域、负责班组、归属沿革 |
| 换区凭证 | `route_transfer` | 凭证 | 关联路线、原/现所属区域、原/现负责班组、消费状态 |
| 办理回执 | `receipt` | 回执 | 回执类型、关联路线/计划、换区凭证、原/现负责班组 |
| 账号与权限 | `account` | 账号 | 账号编号、所属区域、所属班组、移交权限 |
| 仪表抄录 | `meter_reading` | 抄表单 | 仪表编号、安装位置、上次读数 |
| 设备校准 | `calibration` | 校准单 | 设备编号、校准项目、标准值 |
| 安全检查 | `safety_check` | 检查单 | 检查区域、检查项目、检查结果 |
| 能耗分析 | `energy_usage` | 能耗记录 | 设备编号、用电度数、用气立方 |
| 加班管理 | `overtime_work` | 加班单 | 申请人、加班事由、加班日期 |
| 工具借用 | `tools_borrow` | 借用单 | 工具名称、工具编号、借用人员 |
| 外委修理 | `external_repair` | 委外单 | 委外设备、故障描述、委外厂商 |
| 巡检标准 | `check_standard` | 标准单 | 标准名称、适用设备、检查项目 |
| 值班日志 | `patrol_log` | 日志 | 值班日期、值班人员、本班事项 |
| 人员培训 | `training` | 培训记录 | 培训主题、培训对象、培训日期 |
| 设备调拨 | `equip_transfer` | 调拨单 | 设备编号、调出部门、调入部门 |
| 保养记录 | `maintain_record` | 保养单 | 设备编号、保养类型、保养内容 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块在 `backend/app/services/<模块>.py` 中维护领域逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 巡检路线归属交接

巡检路线按覆盖区域归属到具体班组，跨区域移交由「换区凭证」驱动，全程留「办理回执」。

- **权限**：只有带移交权限（`can_transfer`）且归属被移交区域的主管能发起/确认交接；
  无权限账号发起同样请求时现行归属保持不变。
- **在途唯一**：同一条路线同一时刻只允许一张「待生效」凭证。凭证在途时，原班组
  点击确认普通计划会被拒绝，避免「两次确认在途」。
- **凭证生效**：路线归属切到新区域/新班组；原班组尚未送完的计划转为「待跟进」，
  移交前已实际办理的计划保留原负责班组快照。
- **凭证消费**：新班组确认计划必须提交生效凭证，凭证确认时被消费且只能消费一次，
  因此同一份（如周五）计划最多只有一个负责班组能进入排班。
- **回执追溯**：发起、生效、原班计划留存、移交前办理、凭证消费、计划确认、排班
  下发都写入 `receipt`，旧班组事后仍能按原负责班组查出完整办理经过。

专用接口（账号通过 `actor_id` 传递）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/route-handovers` | 主管发起换区凭证（在途） |
| POST | `/api/route-handovers/{id}/activate` | 交接双方主管确认凭证生效 |
| POST | `/api/route-handovers/{id}/cancel` | 原区域主管作废在途凭证 |
| GET | `/api/route-handovers/routes/{route_id}/next-steps?actor_id=` | 按账号查看路线/计划下一步可办事项 |
| POST | `/api/route-handovers/plans/{plan_id}/confirm` | 凭换区凭证确认巡检计划 |

通用动作接口 `POST /api/{module}/{id}/actions` 同样支持 `actor_id` 与 `context.voucher_no`。
端到端演练脚本见 `demo/handover_demo.py`（先启动后端，再用 `python3 -I demo/handover_demo.py` 运行）。
