import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  CandidateResult,
  EntryRow,
  OverviewResult,
  PageResult,
  ScheduleBookingView,
} from '@/data/types'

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
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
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

export async function fetchCrossModuleSnapshot(): Promise<any> {
  const response = await request('/api/_cross/snapshot')
  if (!response.ok) throw new Error('跨模块快照读取失败')
  return await response.json()
}

export async function executeDataFlow(
  flowName: string,
  params: string | null = null,
): Promise<any> {
  const response = await request('/api/_cross/dataflow', {
    method: 'POST',
    body: JSON.stringify({ action: flowName, remark: params || '' }),
  })
  return await response.json()
}

// ── 场地预约：候选场馆清单、暂留、正式预约、办理页核对 ──
async function bookingPost(
  path: string,
  body?: Record<string, number>,
): Promise<ActionResult & { entry: any }> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
  })
  return await response.json()
}

export async function fetchVenueCandidates(
  date: string,
  capacity: number,
  scheduleId?: number,
): Promise<CandidateResult> {
  const params = new URLSearchParams({ date, capacity: String(capacity) })
  if (scheduleId) params.set('schedule_id', String(scheduleId))
  const response = await request(`/api/venue-candidates?${params.toString()}`)
  if (!response.ok) throw new Error('候选场馆清单读取失败')
  return await response.json()
}

export async function holdVenue(
  scheduleId: number,
  venueId: number,
): Promise<ActionResult & { entry: any }> {
  return bookingPost(`/api/schedules/${scheduleId}/venue-hold`, { venue_id: venueId })
}

export async function submitVenueBooking(
  scheduleId: number,
  venueId: number,
): Promise<ActionResult & { entry: any }> {
  return bookingPost(`/api/schedules/${scheduleId}/venue-booking`, { venue_id: venueId })
}

export async function releaseVenueHold(
  scheduleId: number,
): Promise<ActionResult & { entry: any }> {
  return bookingPost(`/api/schedules/${scheduleId}/venue-hold/release`)
}

export async function fetchScheduleBookingView(
  scheduleId: number,
): Promise<ScheduleBookingView> {
  const response = await request(`/api/schedules/${scheduleId}/booking-view`)
  if (!response.ok) throw new Error('赛程预约办理情况读取失败')
  return await response.json()
}
