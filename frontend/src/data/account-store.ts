import { reactive, readonly } from 'vue'

/** 当前登录账号：巡检路线交接、计划确认与排班都要带账号做权限/归属判断。 */
export type Account = {
  id: number
  status: string
  账号编号: string
  姓名: string
  角色: string
  所属区域: string
  所属班组: string
  岗位说明: string
  can_transfer: boolean
}

const state = reactive<{
  accounts: Account[]
  currentId: string
  loaded: boolean
}>({
  accounts: [],
  currentId: 'SUP-WEST',
  loaded: false,
})

export function setAccounts(accounts: Account[]) {
  state.accounts = accounts
  state.loaded = true
  if (!accounts.some((item) => item.账号编号 === state.currentId)) {
    state.currentId = accounts[0]?.账号编号 ?? ''
  }
}

export function setCurrentAccount(accountId: string) {
  state.currentId = accountId
}

export function currentAccountId(): string {
  return state.currentId
}

export function currentAccount(): Account | undefined {
  return state.accounts.find((item) => item.账号编号 === state.currentId)
}

export const accountStore = readonly(state)
