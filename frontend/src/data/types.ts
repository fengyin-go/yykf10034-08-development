/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type VenueCandidate = {
  venue_id: number
  venue_name: string
  venue_type: string
  capacity: number
  location: string
  required_capacity: number
  match_date: string
  venue_status: string
  reason: string
  confirmed_by_schedule_id?: number | null
  confirmed_by_schedule?: string | null
}

export type BookingReceipt = {
  id: number
  receipt_no: string
  schedule_id: number
  schedule_name: string
  venue_id: number
  venue_name: string
  date: string
  required_capacity: number
  status: string
  result_note: string
}

export type CandidateResult = {
  match_date: string
  required_capacity: number
  schedule_id: number | null
  items: VenueCandidate[]
  blocked: VenueCandidate[]
  total: number
}

export type ScheduleBookingView = {
  schedule_id: number
  schedule_name: string
  match_date: string
  required_capacity: number
  schedule_status: string
  hold: BookingReceipt | null
  has_hold: boolean
  my_receipts: BookingReceipt[]
  date_confirmed_receipts: BookingReceipt[]
  blocked_by: {
    venue_id: number
    venue_name: string
    receipt_no: string
    owner_schedule_id: number
    owner_schedule: string
  } | null
  can_confirm: boolean
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
