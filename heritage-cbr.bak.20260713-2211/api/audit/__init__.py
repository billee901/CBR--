"""审计模块（Tier 2 - 从五层架构 audit/audit_logger.py 移植，asyncpg 适配）

提供：
  - AuditLogger       链式哈希 append-only 日志器
  - AuditEventType    事件类型枚举
  - audit_decorator   FastAPI 端点装饰器（自动捕获 user / ip / 参数 / 结果 / 异常）
  - /audit/recent     端点查询

启动开关：similarity_config.ENABLE_AUDIT
"""

from .audit_logger import AuditLogger, AuditEventType, AuditEntry
from .decorators import audit_decorator
from .permissions import UserRole, check_permission, role_from_name

__all__ = [
    "AuditLogger", "AuditEventType", "AuditEntry", "audit_decorator",
    "UserRole", "check_permission", "role_from_name",
]
