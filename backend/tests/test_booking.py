"""场地预约（候选场馆清单 / 暂留 / 正式回执 / 占用冲突）单元测试。

覆盖端到端业务剧本：
  周六 180 人半决赛，甲经理先进入东馆办理暂留但不提交正式预约，
  乙经理随后直接提交东馆正式预约；同场馆同日只产生一张已确认回执，
  甲的暂留失效、赛程仍待确认，回到同一份候选清单可按原人数日期另选西馆；
  只有持正式回执的赛程才能确认比赛。
"""
from __future__ import annotations

import threading

import pytest

from app.services import service_for
from app.services.booking import (
    CONFIRMED_STATUS,
    HOLD_STATUS,
    REJECTED_STATUS,
    booking_service,
)
from app.store import store

SATURDAY = "2026-12-05"
EAST_VENUE = 10   # 东馆，200 座
WEST_VENUE = 11   # 西馆，260 座
SOUTH_VENUE = 12  # 南馆，150 座
SCHEDULE_A = 10   # 甲经理半决赛，180 人，待确认
SCHEDULE_B = 11   # 乙经理半决赛，180 人，待确认


@pytest.fixture(autouse=True)
def reset_booking_table():
    """每个用例前后清空预约回执表，并把两条赛程恢复为待确认。"""
    table = booking_service._table
    table.clear()
    for sid in (SCHEDULE_A, SCHEDULE_B):
        row = store.find("schedule", sid)
        if row is not None:
            row["status"] = "待确认"
            row["pending"] = True
            row["abnormal"] = False
    yield
    table.clear()
    for sid in (SCHEDULE_A, SCHEDULE_B):
        row = store.find("schedule", sid)
        if row is not None:
            row["status"] = "待确认"
            row["pending"] = True


class TestCandidateList:
    """候选场馆清单：按比赛日期 + 容纳人数筛选，逐条标明可约原因。"""

    def test_filters_by_capacity_and_annotates_reasons(self):
        schedule, candidates, blocked = booking_service.candidates(
            date=SATURDAY, capacity=180, schedule_id=SCHEDULE_A,
        )
        names = [item["venue_name"] for item in candidates]
        assert "东馆" in names and "西馆" in names
        # 南馆只有 150 座，不能出现在可约清单里。
        assert "南馆" not in names
        south = next(item for item in blocked if item["venue_name"] == "南馆")
        assert "150" in south["reason"] and "180" in south["reason"]

        east = next(item for item in candidates if item["venue_name"] == "东馆")
        # 每条候选结果都要标明所需人数、比赛日以及可约原因。
        assert east["required_capacity"] == 180
        assert east["match_date"] == SATURDAY
        assert "180" in east["reason"] and SATURDAY in east["reason"]

    def test_echoes_schedule_date_and_capacity(self):
        _, candidates, _ = booking_service.candidates(
            date="", capacity=1, schedule_id=SCHEDULE_A,
        )
        east = next(item for item in candidates if item["venue_name"] == "东馆")
        assert east["match_date"] == SATURDAY
        assert east["required_capacity"] == 180

    def test_confirmed_venue_moves_to_blocked_with_owner_reason(self):
        receipt, _ = booking_service.submit_booking(SCHEDULE_B, EAST_VENUE)
        assert receipt is not None
        _, candidates, blocked = booking_service.candidates(
            date=SATURDAY, capacity=180, schedule_id=SCHEDULE_A,
        )
        assert all(item["venue_name"] != "东馆" for item in candidates)
        east = next(item for item in blocked if item["venue_name"] == "东馆")
        assert east["confirmed_by_schedule_id"] == SCHEDULE_B
        assert str(SCHEDULE_B) in east["reason"] or "半决赛" in east["reason"]


class TestHoldAndBooking:
    """暂留（进入选馆）与正式预约的状态语义。"""

    def test_hold_is_not_confirmed_and_does_not_block_other_booking(self):
        hold, message = booking_service.hold(SCHEDULE_A, EAST_VENUE)
        assert hold is not None and hold["status"] == HOLD_STATUS
        assert "暂留" in message

        view = booking_service.schedule_booking_view(SCHEDULE_A)
        assert view["has_hold"] is True
        assert view["can_confirm"] is False  # 暂留不能用于确认比赛

        # 甲的暂留不应阻塞乙直接提交正式预约。
        receipt, _ = booking_service.submit_booking(SCHEDULE_B, EAST_VENUE)
        assert receipt is not None and receipt["status"] == CONFIRMED_STATUS

    def test_only_one_confirmed_receipt_for_same_venue_and_date(self):
        booking_service.hold(SCHEDULE_A, EAST_VENUE)
        first, _ = booking_service.submit_booking(SCHEDULE_B, EAST_VENUE)
        second, conflict_msg = booking_service.submit_booking(SCHEDULE_A, EAST_VENUE)

        assert first is not None and second is None
        assert "冲突" in conflict_msg
        confirmed = [
            row for row in booking_service._table
            if row["venue_id"] == EAST_VENUE
            and row["date"] == SATURDAY
            and row["status"] == CONFIRMED_STATUS
        ]
        assert len(confirmed) == 1
        assert confirmed[0]["schedule_id"] == SCHEDULE_B
        # 冲突尝试也要留痕，且明确是驳回而非确认。
        rejected = [row for row in booking_service._table if row["status"] == REJECTED_STATUS]
        assert any(row["schedule_id"] == SCHEDULE_A for row in rejected)

    def test_losing_hold_is_invalidated_and_schedule_stays_pending(self):
        booking_service.hold(SCHEDULE_A, EAST_VENUE)
        booking_service.submit_booking(SCHEDULE_B, EAST_VENUE)

        view_a = booking_service.schedule_booking_view(SCHEDULE_A)
        assert view_a["has_hold"] is False  # 原选馆暂留已失效
        assert view_a["can_confirm"] is False
        assert view_a["blocked_by"] is not None
        assert view_a["blocked_by"]["venue_name"] == "东馆"
        assert view_a["blocked_by"]["owner_schedule_id"] == SCHEDULE_B
        # 没拿到预约结果的比赛仍待确认。
        assert store.find("schedule", SCHEDULE_A)["status"] == "待确认"

        view_b = booking_service.schedule_booking_view(SCHEDULE_B)
        assert view_b["can_confirm"] is True

    def test_loser_can_repick_same_capacity_and_date_from_same_list(self):
        booking_service.hold(SCHEDULE_A, EAST_VENUE)
        booking_service.submit_booking(SCHEDULE_B, EAST_VENUE)

        # 回到同一份候选清单：东馆已不可约，西馆仍可按原 180 人、原日期预约。
        _, candidates, blocked = booking_service.candidates(
            date=SATURDAY, capacity=180, schedule_id=SCHEDULE_A,
        )
        assert all(item["venue_name"] != "东馆" for item in candidates)
        west = next(item for item in candidates if item["venue_name"] == "西馆")
        assert west["required_capacity"] == 180 and west["match_date"] == SATURDAY

        receipt, _ = booking_service.submit_booking(SCHEDULE_A, WEST_VENUE)
        assert receipt is not None and receipt["status"] == CONFIRMED_STATUS
        assert booking_service.schedule_booking_view(SCHEDULE_A)["can_confirm"] is True

    def test_hold_converts_to_confirmed_receipt_on_submit(self):
        hold, _ = booking_service.hold(SCHEDULE_A, WEST_VENUE)
        assert hold["status"] == HOLD_STATUS
        receipt, _ = booking_service.submit_booking(SCHEDULE_A, WEST_VENUE)
        assert receipt is not None
        assert receipt["id"] == hold["id"]  # 沿用同一条记录，保留进入选馆的痕迹
        assert receipt["status"] == CONFIRMED_STATUS
        assert receipt["receipt_no"].startswith("OCC-")

    def test_release_hold_allows_repick(self):
        booking_service.hold(SCHEDULE_A, EAST_VENUE)
        released, _ = booking_service.release_hold(SCHEDULE_A)
        assert released is not None and released["status"] == REJECTED_STATUS
        assert booking_service.schedule_booking_view(SCHEDULE_A)["has_hold"] is False
        # 释放后可在别的馆重新暂留。
        hold, _ = booking_service.hold(SCHEDULE_A, WEST_VENUE)
        assert hold is not None and hold["status"] == HOLD_STATUS

    def test_rehold_replaces_previous_hold(self):
        first, _ = booking_service.hold(SCHEDULE_A, EAST_VENUE)
        second, _ = booking_service.hold(SCHEDULE_A, WEST_VENUE)
        assert second is not None and second["venue_id"] == WEST_VENUE
        assert first["status"] == REJECTED_STATUS
        assert booking_service.schedule_booking_view(SCHEDULE_A)["hold"]["venue_id"] == WEST_VENUE

    def test_hold_rejected_when_venue_already_confirmed(self):
        booking_service.submit_booking(SCHEDULE_B, EAST_VENUE)
        hold, message = booking_service.hold(SCHEDULE_A, EAST_VENUE)
        assert hold is None
        assert "正式占用" in message


class TestScheduleConfirmGuard:
    """只有正式预约能用于确认比赛。"""

    def test_confirm_blocked_without_confirmed_receipt(self):
        schedule_service = service_for("schedule")
        entry, message = schedule_service.run_action(SCHEDULE_A, "确认赛程")
        assert entry is None
        assert "正式场地占用回执" in message
        assert store.find("schedule", SCHEDULE_A)["status"] == "待确认"

    def test_hold_alone_cannot_confirm(self):
        booking_service.hold(SCHEDULE_A, EAST_VENUE)
        schedule_service = service_for("schedule")
        entry, _ = schedule_service.run_action(SCHEDULE_A, "确认赛程")
        assert entry is None
        assert store.find("schedule", SCHEDULE_A)["status"] == "待确认"

    def test_confirm_allowed_with_confirmed_receipt(self):
        booking_service.submit_booking(SCHEDULE_B, EAST_VENUE)
        schedule_service = service_for("schedule")
        entry, _ = schedule_service.run_action(SCHEDULE_B, "确认赛程")
        assert entry is not None and entry["status"] == "已确认"


class TestConcurrentSubmission:
    """同场馆同日两场比赛并发提交，只能产生一张已确认回执。"""

    def test_concurrent_submits_yield_single_confirmed_receipt(self):
        barrier = threading.Barrier(2)
        outcomes: dict[int, object] = {}

        def submit(sid: int) -> None:
            barrier.wait()
            outcomes[sid] = booking_service.submit_booking(sid, EAST_VENUE)

        t1 = threading.Thread(target=submit, args=(SCHEDULE_A,))
        t2 = threading.Thread(target=submit, args=(SCHEDULE_B,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        winners = [sid for sid, (entry, _) in outcomes.items() if entry is not None]
        assert len(winners) == 1
        confirmed = [
            row for row in booking_service._table
            if row["venue_id"] == EAST_VENUE
            and row["date"] == SATURDAY
            and row["status"] == CONFIRMED_STATUS
        ]
        assert len(confirmed) == 1
        loser = SCHEDULE_B if winners[0] == SCHEDULE_A else SCHEDULE_A
        assert store.find("schedule", loser)["status"] == "待确认"
