"""赛程编排领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。
跨模块联动：确认赛程后自动更新排名统计的参赛场次。
预约门禁：只有取得正式场地占用回执的赛程才能确认比赛，暂留资格不能确认。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class ScheduleService(BaseModuleService):
    MODULE = "schedule"
    ENTITY = "赛程单"
    OPERATION_TERM = "确认赛程"
    LIST_FIELDS = ["关联赛事", "轮次", "比赛日期", "比赛场地", "需求容纳人数", "对阵双方", "裁判人员", "赛程状态", "备注说明"]
    REQUIRED_FIELDS = ["关联赛事", "轮次", "比赛日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已结束"]
    ACTION_RULES = {"确认赛程": "已确认", "调整时间": "待确认", "标记结束": "已结束"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        # 确认比赛门禁：必须先取得正式场地占用回执（暂留不算）。
        if action == "确认赛程":
            from app.services.booking import booking_service
            reason = booking_service.ensure_can_confirm(entry_id)
            if reason is not None:
                return None, reason
        entry, message = super().run_action(entry_id, action)
        if entry is None:
            return entry, message
        # 跨模块联动：确认赛程 → 更新排名统计参赛场次
        if action == "确认赛程":
            from app.services.cross_module import on_schedule_confirmed
            cross_logs = on_schedule_confirmed(entry)
            if cross_logs:
                message += " | " + "；".join(cross_logs)
        return entry, message
