"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import booking, resource

# 预约路由必须排在通用资源路由之前：其显式路径（/api/venue-candidates 等）
# 否则会被 /api/{module} 动态匹配抢先处理。
ROUTERS = [booking, resource]
