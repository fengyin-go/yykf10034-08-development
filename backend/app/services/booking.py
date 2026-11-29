"""场地预约领域服务：为赛程编排提供候选场馆查询、暂留与正式占用回执。

业务约束（与赛程编排、场地管理联动）：
  - 候选场馆按比赛日期 + 所需容纳人数筛选，每条结果都要说明可约/不可约原因；
  - 赛程可先对场馆办理「暂留」，暂留不是正式占用，不阻塞其他赛程提交正式预约；
  - 正式预约成功后产生一张「已确认」占用回执，同一场馆同一比赛日只允许一张已确认回执；
  - 同场馆同日第二场比赛提交正式预约时，只会收到占用冲突，赛程仍保持待确认，
    可回到同一份候选清单按原人数、日期另选场馆；
  - 只有持有正式回执的赛程才能确认比赛（见 ScheduleService 的确认门禁）。
"""
from __future__ import annotations

import threading
from typing import Any

from app.store import store

HOLD_STATUS = "暂留中"
CONFIRMED_STATUS = "已确认"
REJECTED_STATUS = "冲突驳回"


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


class VenueBookingService:
    """场地预约（暂留 + 正式回执）服务，数据保存在内存仓库的独立表中。"""

    def __init__(self) -> None:
        # 预约回执表（含暂留与正式回执），通过 store 的通用表机制持久化在内存里。
        self._table = store.rows("venue_booking")
        # 串行化暂留/正式预约的关键区间，保证并发提交时同场馆同日只出一张正式回执。
        self._lock = threading.Lock()

    # ── 基础读取 ─────────────────────────────────────────────
    def _next_id(self) -> int:
        return max((int(row.get("id", 0)) for row in self._table), default=0) + 1

    def _find_receipt(self, receipt_id: int) -> dict[str, Any] | None:
        for row in self._table:
            if int(row.get("id", 0)) == receipt_id:
                return row
        return None

    def _find_schedule(self, schedule_id: int) -> dict[str, Any] | None:
        return store.find("schedule", schedule_id)

    def _find_venue(self, venue_id: int) -> dict[str, Any] | None:
        return store.find("venue", venue_id)

    def _active_hold(self, schedule_id: int) -> dict[str, Any] | None:
        for row in self._table:
            if (int(row.get("schedule_id", 0)) == schedule_id
                    and row.get("status") == HOLD_STATUS):
                return row
        return None

    def _confirmed_receipt(self, venue_id: int, date: str) -> dict[str, Any] | None:
        for row in self._table:
            if (int(row.get("venue_id", 0)) == venue_id
                    and str(row.get("date", "")) == date
                    and row.get("status") == CONFIRMED_STATUS):
                return row
        return None

    def _active_holds(self, venue_id: int, date: str) -> list[dict[str, Any]]:
        return [
            row for row in self._table
            if int(row.get("venue_id", 0)) == venue_id
            and str(row.get("date", "")) == date
            and row.get("status") == HOLD_STATUS
        ]

    # ── 候选场馆查询 ─────────────────────────────────────────
    def candidates(
        self,
        *,
        date: str,
        capacity: int,
        schedule_id: int | None = None,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
        """按比赛日期和容纳人数给出候选场馆清单。

        返回 (schedule, candidates, blocked)：
          - candidates 仅包含当前可约的场馆，每条带所需人数、比赛日、可约原因；
          - blocked 列出被同日期正式占用/维护/容量不足挡下的场馆，供经理核对原因。
        """
        schedule: dict[str, Any] | None = None
        if schedule_id is not None:
            schedule = self._find_schedule(schedule_id)
            if schedule is None:
                return None, [], []
            date = str(schedule.get("比赛日期", "")) or date
            capacity = _to_int(schedule.get("需求容纳人数"), capacity)

        candidates: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []
        for venue in store.rows("venue"):
            venue_capacity = _to_int(venue.get("容纳人数"), 0)
            confirmed = self._confirmed_receipt(int(venue["id"]), date)
            item = {
                "venue_id": venue["id"],
                "venue_name": venue.get("场地名称", ""),
                "venue_type": venue.get("场地类型", ""),
                "capacity": venue_capacity,
                "location": venue.get("场地位置", ""),
                "required_capacity": capacity,
                "match_date": date,
                "venue_status": venue.get("status", ""),
                "confirmed_by_schedule_id": confirmed.get("schedule_id") if confirmed else None,
                "confirmed_by_schedule": confirmed.get("schedule_name") if confirmed else None,
            }
            if confirmed is not None:
                item["reason"] = (
                    f"{date} 已由赛程「{confirmed.get('schedule_name', '')}」取得正式占用回执"
                    f"（回执号 {confirmed.get('receipt_no', '')}），同场馆同日不能重复预约"
                )
                blocked.append(item)
            elif str(venue.get("status", "")) == "维护中":
                item["reason"] = "场馆处于维护中，暂不对外开放预约"
                blocked.append(item)
            elif venue_capacity < capacity:
                item["reason"] = (
                    f"容纳人数 {venue_capacity} 人，不足本场比赛所需 {capacity} 人"
                )
                blocked.append(item)
            else:
                reasons = [
                    f"容纳人数 {venue_capacity} 人，满足本场所需 {capacity} 人",
                    f"比赛日 {date} 尚无正式占用回执，日期可约",
                ]
                if str(venue.get("status", "")) == "可用":
                    reasons.append("场馆当前状态为可用，维护情况："
                                   + str(venue.get("维护情况", "正常")))
                item["reason"] = "；".join(reasons)
                candidates.append(item)
        # 容量越接近需求、编号越小的场馆排前面，方便选馆。
        candidates.sort(key=lambda row: (row["capacity"], row["venue_id"]))
        blocked.sort(key=lambda row: row["venue_id"])
        return schedule, candidates, blocked

    # ── 进入选馆：办理暂留 ───────────────────────────────────
    def hold(self, schedule_id: int, venue_id: int) -> tuple[dict[str, Any] | None, str]:
        with self._lock:
            schedule = self._find_schedule(schedule_id)
            if schedule is None:
                return None, f"赛程单 {schedule_id} 不存在或已归档"
            venue = self._find_venue(venue_id)
            if venue is None:
                return None, f"场地 {venue_id} 不存在或已归档"

            date = str(schedule.get("比赛日期", ""))
            capacity = _to_int(schedule.get("需求容纳人数"))
            if not date:
                return None, "赛程未填写比赛日期，无法办理选馆"
            if str(venue.get("status", "")) == "维护中":
                return None, f"场馆「{venue.get('场地名称', '')}」维护中，暂不能选馆"
            venue_capacity = _to_int(venue.get("容纳人数"))
            if capacity and venue_capacity < capacity:
                return None, (
                    f"场馆「{venue.get('场地名称', '')}」容纳 {venue_capacity} 人，"
                    f"不足本场所需 {capacity} 人"
                )

            confirmed = self._confirmed_receipt(venue_id, date)
            if confirmed is not None:
                return None, (
                    f"场馆「{venue.get('场地名称', '')}」{date} 已被赛程"
                    f"「{confirmed.get('schedule_name', '')}」正式占用"
                    f"（回执号 {confirmed.get('receipt_no', '')}），无法办理暂留"
                )

            existing = self._active_hold(schedule_id)
            if existing is not None:
                if int(existing.get("venue_id", 0)) == venue_id:
                    return existing, (
                        f"已在「{venue.get('场地名称', '')}」取得暂留资格"
                        f"（暂留号 {existing.get('receipt_no', '')}），可直接提交正式预约"
                    )
                # 换馆：释放旧暂留再办新暂留。
                existing["status"] = REJECTED_STATUS
                existing["result_note"] = "经理改选其他场馆，原暂留自动释放"

            receipt = {
                "id": self._next_id(),
                "receipt_no": f"HOLD-{date.replace('-', '')}-{schedule_id}-{venue_id}",
                "schedule_id": schedule_id,
                "schedule_name": str(schedule.get("对阵双方", "") or schedule.get("关联赛事", "")),
                "venue_id": venue_id,
                "venue_name": str(venue.get("场地名称", "")),
                "date": date,
                "required_capacity": capacity,
                "status": HOLD_STATUS,
                "result_note": "暂留资格已取得，尚未提交正式预约",
            }
            self._table.append(receipt)
            return receipt, (
                f"已为赛程 {schedule_id} 在「{venue.get('场地名称', '')}」"
                f"{date} 办理暂留（暂留号 {receipt['receipt_no']}）；"
                "暂留不等于正式占用，需提交正式预约后才能确认比赛"
            )

    # ── 正式预约：产生已确认占用回执 ─────────────────────────
    def submit_booking(
        self, schedule_id: int, venue_id: int
    ) -> tuple[dict[str, Any] | None, str]:
        with self._lock:
            schedule = self._find_schedule(schedule_id)
            if schedule is None:
                return None, f"赛程单 {schedule_id} 不存在或已归档"
            venue = self._find_venue(venue_id)
            if venue is None:
                return None, f"场地 {venue_id} 不存在或已归档"

            date = str(schedule.get("比赛日期", ""))
            capacity = _to_int(schedule.get("需求容纳人数"))
            if not date:
                return None, "赛程未填写比赛日期，无法提交预约"

            confirmed = self._confirmed_receipt(venue_id, date)
            if confirmed is not None:
                # 同场馆同日重复提交：登记一条冲突驳回记录，明确没有产生新回执。
                conflict = {
                    "id": self._next_id(),
                    "receipt_no": f"REJECT-{date.replace('-', '')}-{schedule_id}-{venue_id}",
                    "schedule_id": schedule_id,
                    "schedule_name": str(schedule.get("对阵双方", "") or schedule.get("关联赛事", "")),
                    "venue_id": venue_id,
                    "venue_name": str(venue.get("场地名称", "")),
                    "date": date,
                    "required_capacity": capacity,
                    "status": REJECTED_STATUS,
                    "result_note": (
                        f"同场馆同日已由赛程「{confirmed.get('schedule_name', '')}」"
                        f"取得正式回执 {confirmed.get('receipt_no', '')}，本次预约占用冲突"
                    ),
                }
                self._table.append(conflict)
                return None, (
                    f"占用冲突：场馆「{venue.get('场地名称', '')}」{date} 的正式占用回执"
                    f"（{confirmed.get('receipt_no', '')}）已发给赛程"
                    f"「{confirmed.get('schedule_name', '')}」，同场馆同日只能有一张已确认回执；"
                    "本赛程仍为待确认，请回到候选清单按原人数、日期另选场馆"
                )

            if str(venue.get("status", "")) == "维护中":
                return None, f"场馆「{venue.get('场地名称', '')}」维护中，不能提交正式预约"
            venue_capacity = _to_int(venue.get("容纳人数"))
            if capacity and venue_capacity < capacity:
                return None, (
                    f"场馆「{venue.get('场地名称', '')}」容纳 {venue_capacity} 人，"
                    f"不足本场所需 {capacity} 人"
                )

            hold = self._active_hold(schedule_id)
            receipt: dict[str, Any]
            if hold is not None and int(hold.get("venue_id", 0)) == venue_id:
                # 从暂留转正式：沿用原暂留记录，保留进入选馆的操作痕迹。
                receipt = hold
                receipt["receipt_no"] = f"OCC-{date.replace('-', '')}-{schedule_id}-{venue_id}"
                receipt["result_note"] = "暂留已转为正式占用回执"
            else:
                receipt = {
                    "id": self._next_id(),
                    "receipt_no": f"OCC-{date.replace('-', '')}-{schedule_id}-{venue_id}",
                    "schedule_id": schedule_id,
                    "schedule_name": str(schedule.get("对阵双方", "") or schedule.get("关联赛事", "")),
                    "venue_id": venue_id,
                    "venue_name": str(venue.get("场地名称", "")),
                    "date": date,
                    "required_capacity": capacity,
                    "result_note": "未经过暂留，直接提交正式预约",
                }
                self._table.append(receipt)
            receipt["status"] = CONFIRMED_STATUS

            # 同场馆同日的其他暂留全部失效：没拿到正式回执的一方要回候选清单另选。
            for other in self._active_holds(venue_id, date):
                if int(other.get("schedule_id", 0)) == schedule_id:
                    continue
                other["status"] = REJECTED_STATUS
                other["result_note"] = (
                    f"正式回执已发给赛程「{receipt.get('schedule_name', '')}」，"
                    "本暂留未取得正式占用，需按原人数、日期另选场馆"
                )
            return receipt, (
                f"正式预约成功：场馆「{venue.get('场地名称', '')}」{date} 的占用回执"
                f" {receipt['receipt_no']} 已确认给赛程 {schedule_id}，可凭此回执确认比赛"
            )

    # ── 放弃暂留（重新选馆时使用） ───────────────────────────
    def release_hold(self, schedule_id: int) -> tuple[dict[str, Any] | None, str]:
        with self._lock:
            hold = self._active_hold(schedule_id)
            if hold is None:
                return None, f"赛程 {schedule_id} 当前没有有效的选馆暂留"
            hold["status"] = REJECTED_STATUS
            hold["result_note"] = "经理主动放弃暂留，回到候选清单重新选馆"
            return hold, f"已释放「{hold.get('venue_name', '')}」的暂留资格，可重新选馆"

    # ── 赛程办理页核对视图 ───────────────────────────────────
    def schedule_booking_view(self, schedule_id: int) -> dict[str, Any] | None:
        """经理回到赛程办理页时，核对原选馆暂留是否还在、正式占用最终给了谁。"""
        schedule = self._find_schedule(schedule_id)
        if schedule is None:
            return None
        date = str(schedule.get("比赛日期", ""))
        capacity = _to_int(schedule.get("需求容纳人数"))
        hold = self._active_hold(schedule_id)
        my_receipts = [
            row for row in self._table
            if int(row.get("schedule_id", 0)) == schedule_id
        ]
        # 本赛程比赛日上，每个场馆最终的正式占用回执（可能属于别的赛程）。
        date_confirmed = [
            row for row in self._table
            if str(row.get("date", "")) == date and row.get("status") == CONFIRMED_STATUS
        ]
        blocked_by: dict[str, Any] | None = None
        if hold is None:
            for row in date_confirmed:
                blocked_by = {
                    "venue_id": row.get("venue_id"),
                    "venue_name": row.get("venue_name"),
                    "receipt_no": row.get("receipt_no"),
                    "owner_schedule_id": row.get("schedule_id"),
                    "owner_schedule": row.get("schedule_name"),
                }
                break
        return {
            "schedule_id": schedule_id,
            "schedule_name": str(schedule.get("对阵双方", "") or schedule.get("关联赛事", "")),
            "match_date": date,
            "required_capacity": capacity,
            "schedule_status": schedule.get("status", ""),
            "hold": hold,
            "has_hold": hold is not None,
            "my_receipts": my_receipts,
            "date_confirmed_receipts": date_confirmed,
            "blocked_by": blocked_by,
            "can_confirm": any(
                int(row.get("schedule_id", 0)) == schedule_id
                and row.get("status") == CONFIRMED_STATUS
                for row in self._table
            ),
        }

    # ── 确认比赛门禁：只有正式预约能用于确认比赛 ─────────────
    def ensure_can_confirm(self, schedule_id: int) -> str | None:
        """返回 None 表示允许确认；否则返回不能确认的原因。"""
        schedule = self._find_schedule(schedule_id)
        if schedule is None:
            return f"赛程单 {schedule_id} 不存在或已归档"
        for row in self._table:
            if (int(row.get("schedule_id", 0)) == schedule_id
                    and row.get("status") == CONFIRMED_STATUS):
                return None
        return (
            "该赛程还没有正式场地占用回执，暂留资格不能用于确认比赛；"
            "请先在候选场馆清单提交正式预约"
        )


booking_service = VenueBookingService()
