"""场地预约路由：候选场馆清单、暂留（进入选馆）、正式预约、办理页核对。

这些接口服务于「赛程编排 → 候选场馆清单 → 发起预约」的端到端流程，
与通用资源路由 /api/{module} 分开，路径全部显式声明，避免被动态路由抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas import BookingPayload
from app.services.booking import booking_service

router = APIRouter(prefix="/api", tags=["场地预约"])


@router.get("/venue-candidates")
def venue_candidates(
    date: str = Query(..., description="比赛日期，格式 YYYY-MM-DD"),
    capacity: int = Query(..., ge=1, description="本场比赛所需容纳人数"),
    schedule_id: int | None = Query(default=None, description="可选：关联赛程，回显赛程人数与日期"),
) -> dict[str, Any]:
    """按比赛日期和容纳人数查询候选场馆清单（含可约原因与不可约原因）。"""
    schedule, candidates, blocked = booking_service.candidates(
        date=date, capacity=capacity, schedule_id=schedule_id,
    )
    if schedule_id is not None and schedule is None:
        raise HTTPException(status_code=404, detail=f"赛程单 {schedule_id} 不存在或已归档")
    return {
        "match_date": str(schedule.get("比赛日期", "")) if schedule else date,
        "required_capacity": schedule.get("需求容纳人数", capacity) if schedule else capacity,
        "schedule_id": schedule_id,
        "items": candidates,
        "blocked": blocked,
        "total": len(candidates),
    }


@router.post("/schedules/{schedule_id}/venue-hold")
def hold_venue(schedule_id: int, payload: BookingPayload) -> dict[str, Any]:
    """进入选馆：为赛程在指定场馆办理暂留（暂留不是正式占用）。"""
    receipt, message = booking_service.hold(schedule_id, payload.venue_id)
    return {"ok": receipt is not None, "message": message, "entry": receipt}


@router.post("/schedules/{schedule_id}/venue-booking")
def submit_venue_booking(schedule_id: int, payload: BookingPayload) -> dict[str, Any]:
    """提交正式预约：成功产生已确认占用回执，冲突时返回原因且不产生回执。"""
    receipt, message = booking_service.submit_booking(schedule_id, payload.venue_id)
    return {"ok": receipt is not None, "message": message, "entry": receipt}


@router.post("/schedules/{schedule_id}/venue-hold/release")
def release_venue_hold(schedule_id: int) -> dict[str, Any]:
    """放弃当前暂留，回到同一份候选清单重新选馆。"""
    receipt, message = booking_service.release_hold(schedule_id)
    return {"ok": receipt is not None, "message": message, "entry": receipt}


@router.get("/schedules/{schedule_id}/booking-view")
def schedule_booking_view(schedule_id: int) -> dict[str, Any]:
    """办理页核对：原选馆暂留是否仍有效、场地管理最终把正式占用给了哪场。"""
    view = booking_service.schedule_booking_view(schedule_id)
    if view is None:
        raise HTTPException(status_code=404, detail=f"赛程单 {schedule_id} 不存在或已归档")
    return view
