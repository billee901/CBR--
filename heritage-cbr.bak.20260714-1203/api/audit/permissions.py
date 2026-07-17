"""权限管理（Tier 2 最小可用集，移植自五层架构 audit/permissions.py）

只保留最核心的角色检查，避免引入完整的 RBAC 体系：
  - guest      只读 / 健康检查
  - planner    可触发 /retrieve /adapt /revise /cold-start
  - reviewer   可对结果采纳/拒绝
  - admin      可改权重 / 改配置 / 验链

实际使用方式：装饰器 / 端点内部从 X-User-Role 头读取角色名后，
调用 check_permission(role, required) 进行判定。

启动开关：similarity_config.ENABLE_PERMISSION_CHECK
"""

from __future__ import annotations

from enum import Enum
from typing import Set


class UserRole(Enum):
    """用户角色（按权限大小递增）。"""
    GUEST = "guest"
    PLANNER = "planner"
    REVIEWER = "reviewer"
    ADMIN = "admin"


# 角色 → 可触发的事件类型集合
ROLE_PERMISSIONS: dict[UserRole, Set[str]] = {
    UserRole.GUEST:    {"health", "list_cases", "view_geojson", "audit_recent"},
    UserRole.PLANNER:  {"health", "list_cases", "view_geojson", "audit_recent",
                        "cbr_retrieve", "cbr_adapt", "cbr_revise", "cold_start_check"},
    UserRole.REVIEWER: {"health", "list_cases", "view_geojson", "audit_recent",
                        "cbr_retrieve", "cbr_adapt", "cbr_revise", "cold_start_check",
                        "cbr_adopt", "cbr_reject"},
    UserRole.ADMIN:    {"health", "list_cases", "view_geojson", "audit_recent",
                        "cbr_retrieve", "cbr_adapt", "cbr_revise", "cold_start_check",
                        "cbr_adopt", "cbr_reject",
                        "verify_chain", "modify_config", "modify_weights"},
}


_ROLE_FROM_NAME = {r.value: r for r in UserRole}


def role_from_name(name: str) -> UserRole:
    """字符串 → UserRole，缺省 GUEST。"""
    return _ROLE_FROM_NAME.get(str(name or "").lower(), UserRole.GUEST)


def check_permission(user_role: str, required_action: str) -> bool:
    """检查 user_role 是否可执行 required_action。

    Parameters
    ----------
    user_role : str
        角色名（大小写不敏感），无效则视为 GUEST
    required_action : str
        动作名（见 ROLE_PERMISSIONS 的 value 集合）

    Returns
    -------
    bool : 是否放行
    """
    role = role_from_name(user_role)
    return required_action in ROLE_PERMISSIONS.get(role, set())
