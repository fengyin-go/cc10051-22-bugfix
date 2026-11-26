"""业务路由汇总：质量扩展路由优先注册，随后是全模块通用资源路由。"""
from __future__ import annotations

from app.routers import quality, resource

ROUTERS = [quality, resource]
