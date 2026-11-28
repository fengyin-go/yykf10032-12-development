<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.key === 'patrol_route'"
              class="link"
              type="button"
              data-testid="open-handover"
              @click="openHandover(row)"
            >
              发起交接
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <!-- 巡检路线：按当前账号查看下一步可办事项，含换区交接入口 -->
    <section v-if="meta.key === 'patrol_route'" class="data-flow-panel" data-testid="handover-panel">
      <h3>路线归属交接与下一步</h3>
      <form class="filter-bar" @submit.prevent="loadNextSteps">
        <label class="filter-item">
          <span>查看路线 ID</span>
          <input v-model="nextStepsRouteId" data-testid="next-steps-route-id" placeholder="例如 7" />
        </label>
        <button class="btn" type="submit" data-testid="load-next-steps">查看下一步</button>
      </form>
      <div v-if="nextSteps" class="next-steps">
        <p>
          当前账号：{{ nextSteps.actor['姓名'] }}（{{ nextSteps.actor['所属区域'] }}
          <template v-if="nextSteps.actor['所属班组']"> / {{ nextSteps.actor['所属班组'] }}</template>）
          <em v-if="nextSteps.actor['can_transfer']"> · 具备移交权限</em>
        </p>
        <p>
          路线「{{ nextSteps.route['路线名称'] }}」现行归属：
          <strong>{{ nextSteps.route['归属区域'] }} / {{ nextSteps.route['负责班组'] }}</strong>
        </p>
        <p class="page-desc">归属沿革：{{ nextSteps.route['归属沿革'] }}</p>
        <ul v-if="nextSteps.actions.length" class="flow-list">
          <li v-for="item in nextSteps.actions" :key="item.action" class="flow-item">
            <button
              v-if="item.action === '凭证生效'"
              class="btn primary"
              type="button"
              @click="activateVoucher(Number(item.voucher_id))"
            >
              凭证生效
            </button>
            <button
              v-else-if="item.action === '作废凭证'"
              class="btn"
              type="button"
              @click="cancelVoucher(Number(item.voucher_id))"
            >
              作废凭证
            </button>
            <span v-else>{{ item.action }}</span>
            <span class="flow-desc">{{ item.hint }}</span>
          </li>
        </ul>
        <p v-else class="page-desc">该账号对此路线暂无可直接办理的交接动作。</p>
        <table class="data-table">
          <thead>
            <tr><th>计划</th><th>状态</th><th>负责班组</th><th>原负责班组</th><th>下一步</th></tr>
          </thead>
          <tbody>
            <tr v-for="plan in nextSteps.plans" :key="plan.plan_id">
              <td>{{ plan.计划名称 }}</td>
              <td>{{ plan.status }}</td>
              <td>{{ plan.负责班组 }}</td>
              <td>{{ plan.原负责班组 }}</td>
              <td>
                <span v-for="a in plan.actions" :key="a.action" class="legend-item">{{ a.hint }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 发起换区交接弹窗 -->
    <div v-if="showHandover" class="modal-backdrop" data-testid="handover-modal">
      <form class="modal" @submit.prevent="submitHandover">
        <h3>发起路线归属交接</h3>
        <p class="page-desc">路线：{{ handoverForm.routeName }}（现行 {{ handoverForm.fromRegion }} / {{ handoverForm.fromTeam }}）</p>
        <label class="create-field">
          <span>目标区域</span>
          <input v-model="handoverForm.targetRegion" data-testid="handover-region" placeholder="例如 东区" required />
        </label>
        <label class="create-field">
          <span>接收班组</span>
          <input v-model="handoverForm.targetTeam" data-testid="handover-team" placeholder="例如 巡检四组" required />
        </label>
        <label class="create-field">
          <span>交接说明</span>
          <input v-model="handoverForm.remark" data-testid="handover-remark" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showHandover = false">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-handover">生成换区凭证</button>
        </div>
      </form>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 跨模块数据流联动展示 -->
    <details v-if="dataFlows.length" class="data-flow-panel">
      <summary>
        跨模块数据流联动
        <span class="flow-badge">{{ dataFlows.length }}条</span>
      </summary>
      <ul class="flow-list">
        <li v-for="flow in dataFlows" :key="flow.key" class="flow-item">
          <span class="flow-direction">
            {{ flow.sourceLabel }} &#10132; {{ flow.targetLabel }}
          </span>
          <span class="flow-desc">{{ flow.desc }}</span>
        </li>
      </ul>
    </details>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  activateHandover,
  cancelHandover,
  confirmPlanWithVoucher,
  createEntry,
  downloadEntries,
  fetchRouteNextSteps,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  startHandover,
  type NextSteps,
} from '@/api/backend-service'
import { MODULES } from '@/data/modules'
import type { EntryRow } from '@/data/types'
import { accountStore, currentAccountId } from '@/data/account-store'

// 跨模块数据流定义
const DATA_FLOW_DEFS: Record<string, { key: string, name: string, desc: string, source: string, target: string }> = {
  'check_result_to_fault_report': { key: 'check_result_to_fault_report', name: '巡检记录→故障上报', desc: '审核通过且异常时自动创建故障上报草稿', source: 'check_result', target: 'fault_report' },
  'fault_to_repair_order': { key: 'fault_to_repair_order', name: '故障上报→维修派单', desc: '确认故障后自动生成维修派单草稿', source: 'fault_report', target: 'repair_order' },
  'repair_to_spare_part': { key: 'repair_to_spare_part', name: '维修派单→配件管理', desc: '完工时自动扣减配件数量', source: 'repair_order', target: 'spare_part' },
  'meter_to_energy_alarm': { key: 'meter_to_energy_alarm', name: '仪表抄录→能耗分析', desc: '异常标记自动联动能耗分析报警', source: 'meter_reading', target: 'energy_usage' },
  'safety_to_maintain_task': { key: 'safety_to_maintain_task', name: '安全检查→保养记录', desc: '隐患确认后自动创建整修保养任务', source: 'safety_check', target: 'maintain_record' },
  'calibration_to_maintain_status': { key: 'calibration_to_maintain_status', name: '设备校准→保养记录', desc: '校准过期时自动更新保养状态', source: 'calibration', target: 'maintain_record' },
  'check_result_to_patrol_task': { key: 'check_result_to_patrol_task', name: '巡检记录→巡检任务', desc: '审核通过后更新关联任务为已完成', source: 'check_result', target: 'patrol_task' },
  'repair_to_fault_fixed': { key: 'repair_to_fault_fixed', name: '维修派单→故障上报', desc: '完工后标记关联故障为已修复', source: 'repair_order', target: 'fault_report' },
}

const MODULE_NAME_MAP: Record<string, string> = Object.fromEntries(
  MODULES.map((m) => [m.key, m.name])
)

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const showHandover = ref(false)
const handoverForm = ref({
  routeId: 0,
  routeName: '',
  fromRegion: '',
  fromTeam: '',
  targetRegion: '',
  targetTeam: '',
  remark: '',
})
const nextStepsRouteId = ref('7')
const nextSteps = ref<NextSteps | null>(null)
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)
const dataFlows = computed(() =>
  Object.values(DATA_FLOW_DEFS)
    .filter((f) => f.source === meta.key || f.target === meta.key)
    .map((f) => ({
      ...f,
      sourceLabel: MODULE_NAME_MAP[f.source] || f.source,
      targetLabel: MODULE_NAME_MAP[f.target] || f.target,
    })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value, currentAccountId())
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    let voucherNo = ''
    // 确认巡检计划时统一询问换区凭证：普通计划留空即可，已交接路线必须填写生效凭证。
    if (meta.key === 'patrol_plan' && action === '确认计划') {
      const input = window.prompt('如该路线已交接，请输入生效的换区凭证编号；普通计划直接留空。')
      if (input === null) return
      voucherNo = input.trim()
    }
    const result = voucherNo
      ? await confirmPlanWithVoucher(Number(row.id), currentAccountId(), voucherNo)
      : await applyAction(meta.key, Number(row.id), action, currentAccountId())
    if (!result.ok) throw new Error(result.message)
    await reload()
    if (meta.key === 'patrol_route') await loadNextSteps()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

function openHandover(row: EntryRow) {
  handoverForm.value = {
    routeId: Number(row.id),
    routeName: String(row['路线名称'] ?? ''),
    fromRegion: String(row['归属区域'] ?? row['覆盖区域'] ?? ''),
    fromTeam: String(row['负责班组'] ?? ''),
    targetRegion: '',
    targetTeam: '',
    remark: '',
  }
  errorMessage.value = ''
  showHandover.value = true
}

async function submitHandover() {
  errorMessage.value = ''
  try {
    const result = await startHandover(
      handoverForm.value.routeId,
      handoverForm.value.targetRegion,
      handoverForm.value.targetTeam,
      currentAccountId(),
      handoverForm.value.remark,
    )
    if (!result.ok) throw new Error(result.message)
    showHandover.value = false
    nextStepsRouteId.value = String(handoverForm.value.routeId)
    await Promise.all([reload(), loadNextSteps()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '交接发起失败'
  }
}

async function activateVoucher(voucherId: number) {
  errorMessage.value = ''
  try {
    const result = await activateHandover(voucherId, currentAccountId())
    if (!result.ok) throw new Error(result.message)
    await Promise.all([reload(), loadNextSteps()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '凭证生效失败'
  }
}

async function cancelVoucher(voucherId: number) {
  errorMessage.value = ''
  try {
    const result = await cancelHandover(voucherId, currentAccountId())
    if (!result.ok) throw new Error(result.message)
    await Promise.all([reload(), loadNextSteps()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '凭证作废失败'
  }
}

async function loadNextSteps() {
  errorMessage.value = ''
  const routeId = Number(nextStepsRouteId.value)
  if (!routeId) {
    errorMessage.value = '请输入有效的路线 ID'
    return
  }
  try {
    nextSteps.value = await fetchRouteNextSteps(routeId, currentAccountId())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '下一步可办事项读取失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
