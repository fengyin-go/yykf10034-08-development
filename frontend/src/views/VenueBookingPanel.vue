<template>
  <section class="cross-panel booking-panel" data-testid="venue-booking-panel">
    <summary class="booking-summary">候选场馆清单 · 按比赛日期和容纳人数筛选并发起预约</summary>

    <form class="filter-bar booking-filter" @submit.prevent="queryCandidates">
      <label class="filter-item">
        <span>比赛日期</span>
        <input v-model="queryDate" data-testid="booking-date" type="date" required />
      </label>
      <label class="filter-item">
        <span>所需容纳人数</span>
        <input v-model.number="queryCapacity" data-testid="booking-capacity" type="number" min="1" required />
      </label>
      <button class="btn primary" data-testid="booking-query" type="submit">查询候选场馆</button>
      <button class="btn ghost" type="button" @click="useSelectedSchedule">带入所选赛程</button>
    </form>

    <div v-if="selectedSchedule" class="booking-context" data-testid="booking-context">
      <span>当前办理赛程：#{{ selectedSchedule.id }} {{ selectedSchedule['对阵双方'] }}（{{ selectedSchedule['轮次'] }}）</span>
      <span class="muted">比赛日 {{ selectedSchedule['比赛日期'] }} · 需 {{ selectedSchedule['需求容纳人数'] || '—' }} 人 · 状态 {{ selectedSchedule.status }}</span>
      <button class="link" type="button" data-testid="booking-reload-view" @click="loadBookingView">核对办理情况</button>
    </div>

    <p v-if="bookingError" class="error-text" data-testid="booking-error">{{ bookingError }}</p>
    <p v-if="bookingMessage" class="flow-result" data-testid="booking-message">{{ bookingMessage }}</p>

    <div v-if="bookingView" class="booking-status" data-testid="booking-view">
      <template v-if="bookingView.has_hold && bookingView.hold">
        <span class="badge badge-hold">暂留资格有效：{{ bookingView.hold.venue_name }}（{{ bookingView.hold.receipt_no }}），尚未正式占用</span>
        <button class="btn" type="button" data-testid="release-hold" @click="onReleaseHold">放弃暂留重选</button>
      </template>
      <template v-else-if="bookingView.blocked_by">
        <span class="badge badge-conflict">
          原选馆已被正式占用：{{ bookingView.blocked_by.venue_name }} 回执 {{ bookingView.blocked_by.receipt_no }}
          归属赛程 #{{ bookingView.blocked_by.owner_schedule_id }}（{{ bookingView.blocked_by.owner_schedule }}）
        </span>
      </template>
      <template v-else>
        <span class="badge badge-muted">当前没有有效暂留，请在下方候选清单选馆办理</span>
      </template>
      <span v-if="bookingView.can_confirm" class="badge badge-ok" data-testid="can-confirm">已取得正式占用回执，可确认比赛</span>
      <span v-else class="badge badge-muted">暂无正式回执，暂留不能用于确认比赛</span>
    </div>

    <table v-if="bookingView && bookingView.my_receipts.length" class="data-table" data-testid="my-receipts">
      <thead>
        <tr>
          <th>回执号</th>
          <th>场馆</th>
          <th>比赛日</th>
          <th>所需人数</th>
          <th>回执状态</th>
          <th>办理说明</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="receipt in bookingView.my_receipts" :key="receipt.id">
          <td>{{ receipt.receipt_no }}</td>
          <td>{{ receipt.venue_name }}</td>
          <td>{{ receipt.date }}</td>
          <td>{{ receipt.required_capacity }} 人</td>
          <td>{{ receipt.status }}</td>
          <td class="reason-cell">{{ receipt.result_note }}</td>
        </tr>
      </tbody>
    </table>

    <template v-if="candidateResult">
      <h4 class="booking-title">可约场馆（{{ candidateResult.items.length }}）— 每条标注所需人数、比赛日与可约原因</h4>
      <table class="data-table">
        <thead>
          <tr>
            <th>场地名称</th>
            <th>所需容纳人数</th>
            <th>场馆容量</th>
            <th>比赛日</th>
            <th>可约原因</th>
            <th>预约操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in candidateResult.items" :key="item.venue_id" :data-testid="`candidate-${item.venue_id}`">
            <td>{{ item.venue_name }}（{{ item.location }}）</td>
            <td>{{ item.required_capacity }} 人</td>
            <td>{{ item.capacity }} 人</td>
            <td>{{ item.match_date }}</td>
            <td class="reason-cell">{{ item.reason }}</td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`hold-${item.venue_id}`" @click="onHold(item)">进入选馆（暂留）</button>
              <button class="link" type="button" :data-testid="`book-${item.venue_id}`" @click="onBook(item)">提交正式预约</button>
            </td>
          </tr>
          <tr v-if="!candidateResult.items.length">
            <td colspan="6" class="empty-state">该日期与人数下暂无可约场馆，请调整条件或查看下方不可约原因</td>
          </tr>
        </tbody>
      </table>

      <template v-if="candidateResult.blocked.length">
        <h4 class="booking-title">不可约场馆（{{ candidateResult.blocked.length }}）</h4>
        <table class="data-table">
          <thead>
            <tr>
              <th>场地名称</th>
              <th>所需容纳人数</th>
              <th>比赛日</th>
              <th>不可约原因</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in candidateResult.blocked" :key="`blocked-${item.venue_id}`" :data-testid="`blocked-${item.venue_id}`">
              <td>{{ item.venue_name }}</td>
              <td>{{ item.required_capacity }} 人</td>
              <td>{{ item.match_date }}</td>
              <td class="reason-cell">{{ item.reason }}</td>
            </tr>
          </tbody>
        </table>
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import {
  fetchScheduleBookingView,
  fetchVenueCandidates,
  holdVenue,
  releaseVenueHold,
  submitVenueBooking,
} from '@/api/backend-service'
import type { CandidateResult, EntryRow, ScheduleBookingView, VenueCandidate } from '@/data/types'

const props = defineProps<{
  schedules: EntryRow[]
  selectedScheduleId: number | null
}>()

const queryDate = ref('2026-12-05')
const queryCapacity = ref<number>(180)
const candidateResult = ref<CandidateResult | null>(null)
const bookingView = ref<ScheduleBookingView | null>(null)
const bookingError = ref('')
const bookingMessage = ref('')

const selectedSchedule = ref<EntryRow | null>(null)

function syncSelectedSchedule() {
  const id = props.selectedScheduleId
  selectedSchedule.value = id ? props.schedules.find((row) => Number(row.id) === id) ?? null : null
  if (selectedSchedule.value) {
    queryDate.value = String(selectedSchedule.value['比赛日期'] || queryDate.value)
    const capacity = Number(selectedSchedule.value['需求容纳人数'])
    if (capacity > 0) queryCapacity.value = capacity
  }
}

function useSelectedSchedule() {
  syncSelectedSchedule()
  if (!selectedSchedule.value) {
    bookingError.value = '请先在上方赛程清单选择一条待确认赛程'
    return
  }
  bookingError.value = ''
  void queryCandidates()
  void loadBookingView()
}

async function queryCandidates() {
  bookingError.value = ''
  if (!queryDate.value || !queryCapacity.value) {
    bookingError.value = '请填写比赛日期和所需容纳人数'
    return
  }
  try {
    candidateResult.value = await fetchVenueCandidates(
      queryDate.value,
      Number(queryCapacity.value),
      props.selectedScheduleId ?? undefined,
    )
  } catch (error) {
    bookingError.value = error instanceof Error ? error.message : '候选场馆查询失败'
  }
}

async function loadBookingView() {
  syncSelectedSchedule()
  if (!selectedSchedule.value) return
  try {
    bookingView.value = await fetchScheduleBookingView(Number(selectedSchedule.value.id))
  } catch (error) {
    bookingError.value = error instanceof Error ? error.message : '办理情况读取失败'
  }
}

async function handleResult(ok: boolean, message: string) {
  bookingMessage.value = message
  bookingError.value = ok ? '' : message
  await queryCandidates()
  await loadBookingView()
}

async function onHold(item: VenueCandidate) {
  syncSelectedSchedule()
  if (!selectedSchedule.value) {
    bookingError.value = '请先选择一条赛程再进入选馆'
    return
  }
  const result = await holdVenue(Number(selectedSchedule.value.id), item.venue_id)
  await handleResult(result.ok, result.message)
}

async function onBook(item: VenueCandidate) {
  syncSelectedSchedule()
  if (!selectedSchedule.value) {
    bookingError.value = '请先选择一条赛程再提交正式预约'
    return
  }
  const result = await submitVenueBooking(Number(selectedSchedule.value.id), item.venue_id)
  await handleResult(result.ok, result.message)
}

async function onReleaseHold() {
  if (!selectedSchedule.value) return
  const result = await releaseVenueHold(Number(selectedSchedule.value.id))
  await handleResult(result.ok, result.message)
}

watch(
  () => props.selectedScheduleId,
  (id) => {
    if (id === null) {
      selectedSchedule.value = null
      bookingView.value = null
      return
    }
    syncSelectedSchedule()
    void loadBookingView()
  },
)

defineExpose({ queryCandidates, loadBookingView, syncSelectedSchedule })
</script>
