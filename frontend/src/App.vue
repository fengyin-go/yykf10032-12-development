<template>
  <div class="app-shell">
    <aside class="app-side">
      <h1 class="app-title">设备运维协作台</h1>
      <nav class="nav-list">
        <RouterLink v-for="item in navItems" :key="item.path" :to="item.path" class="nav-item">
          {{ item.label }}
        </RouterLink>
      </nav>
    </aside>
    <main class="app-main">
      <header class="app-head">
        <span class="head-desc">巡检员、设备主管和维修班组协同制定巡检计划、记录巡检结果、上报设备故障并跟踪维修进度。</span>
        <span class="head-user">
          <label class="account-switch">
            当前账号：
            <select
              :value="currentId"
              data-testid="account-switch"
              @change="onSwitch(($event.target as HTMLSelectElement).value)"
            >
              <option v-for="account in accounts" :key="account.账号编号" :value="account.账号编号">
                {{ account.姓名 }}（{{ account.角色 }}/{{ account.所属区域 }}<template v-if="account.can_transfer">·可移交</template>）
              </option>
            </select>
          </label>
        </span>
      </header>
      <RouterView />
    </main>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import { accountStore, setAccounts, setCurrentAccount } from '@/data/account-store'
import type { Account } from '@/data/account-store'

const navItems = [
  { label: "运营概览", path: "/" },
  { label: "账号与权限", path: "/account" },
  { label: "设备台账", path: "/equipment" },
  { label: "巡检计划", path: "/patrol_plan" },
  { label: "巡检任务", path: "/patrol_task" },
  { label: "巡检记录", path: "/check_result" },
  { label: "故障上报", path: "/fault_report" },
  { label: "维修派单", path: "/repair_order" },
  { label: "配件管理", path: "/spare_part" },
  { label: "巡检路线", path: "/patrol_route" },
  { label: "换区凭证", path: "/route_transfer" },
  { label: "办理回执", path: "/receipt" },
  { label: "仪表抄录", path: "/meter_reading" },
  { label: "设备校准", path: "/calibration" },
  { label: "安全检查", path: "/safety_check" },
  { label: "能耗分析", path: "/energy_usage" },
  { label: "加班管理", path: "/overtime_work" },
  { label: "工具借用", path: "/tools_borrow" },
  { label: "外委修理", path: "/external_repair" },
  { label: "巡检标准", path: "/check_standard" },
  { label: "值班日志", path: "/patrol_log" },
  { label: "人员培训", path: "/training" },
  { label: "设备调拨", path: "/equip_transfer" },
  { label: "保养记录", path: "/maintain_record" },
]

const accounts = ref<Account[]>([])
const currentId = ref(accountStore.currentId)

onMounted(async () => {
  try {
    const page = await listEntries('account')
    accounts.value = page.items as unknown as Account[]
    setAccounts(accounts.value)
    currentId.value = accountStore.currentId
  } catch {
    // 后端不可用时账号下拉为空，工作台仍可展示错误信息。
  }
})

function onSwitch(accountId: string) {
  setCurrentAccount(accountId)
  currentId.value = accountId
}
</script>
