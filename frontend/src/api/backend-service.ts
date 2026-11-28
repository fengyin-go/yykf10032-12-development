import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
  actorId?: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values, actor_id: actorId }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  actorId?: string,
  context: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, actor_id: actorId, context }),
  })
  return await response.json()
}

export type NextSteps = {
  ok: boolean
  message: string
  actor: Record<string, string | boolean>
  route: Record<string, string | number>
  in_flight_voucher: Record<string, unknown> | null
  effective_voucher: Record<string, unknown> | null
  actions: { action: string; hint: string; voucher_id?: number }[]
  plans: {
    plan_id: number
    计划名称: string
    status: string
    负责班组: string
    原负责班组: string
    换区凭证: string
    actions: { action: string; hint: string }[]
  }[]
}

export async function startHandover(
  routeId: number,
  targetRegion: string,
  targetTeam: string,
  actorId: string,
  remark = '',
): Promise<ActionResult> {
  const response = await request('/api/route-handovers', {
    method: 'POST',
    body: JSON.stringify({
      route_id: routeId,
      target_region: targetRegion,
      target_team: targetTeam,
      actor_id: actorId,
      remark,
    }),
  })
  return await response.json()
}

export async function activateHandover(voucherId: number, actorId: string): Promise<ActionResult> {
  const response = await request(`/api/route-handovers/${voucherId}/activate`, {
    method: 'POST',
    body: JSON.stringify({ actor_id: actorId }),
  })
  return await response.json()
}

export async function cancelHandover(voucherId: number, actorId: string): Promise<ActionResult> {
  const response = await request(`/api/route-handovers/${voucherId}/cancel`, {
    method: 'POST',
    body: JSON.stringify({ actor_id: actorId }),
  })
  return await response.json()
}

export async function fetchRouteNextSteps(routeId: number, actorId: string): Promise<NextSteps> {
  const query = new URLSearchParams({ actor_id: actorId }).toString()
  const response = await request(`/api/route-handovers/routes/${routeId}/next-steps?${query}`)
  if (!response.ok) throw new Error('下一步可办事项读取失败')
  return await response.json()
}

export async function confirmPlanWithVoucher(
  planId: number,
  actorId: string,
  voucherNo = '',
): Promise<ActionResult> {
  const response = await request(`/api/route-handovers/plans/${planId}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ actor_id: actorId, voucher_no: voucherNo }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
