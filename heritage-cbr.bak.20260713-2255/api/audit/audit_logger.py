"""链式哈希审计日志器（asyncpg 适配版，移植自五层架构 audit/audit_logger.py）

设计要点：
  - 每条审计记录的 entry_hash = SHA256(上一行 entry_hash + 本行核心字段)
  - append-only 语义，对应数据库仅做 INSERT，禁止 UPDATE/DELETE
  - 集成可使用 verify_chain_integrity() 验证时间窗口内的链完整性

与原实现的差异（适配 heritage-cbr 现状）：
  - 移除 USER_LOGIN/LOGOUT/ACCESS_DENIED（暂时没有 auth 端点）
  - 移除 ADMIN_WEIGHT_MODIFY 等管理员事件（先做最小可用集）
  - 占位符改为 asyncpg $N（不再使用 %s）
  - log() / log_cbr_retrieval() 改为 async
  - 缺省 user_id / user_role 设为 "anonymous" / "guest"

事件类型（最简集合）：
  CBR_RETRIEVE        — /retrieve 调用
  CBR_ADAPT           — /adapt 改编
  CBR_REVISE          — /revise 校验
  CBR_ADOPT           — 采纳某检索结果（手动 / 后续流程触发）
  CBR_REJECT          — 拒绝某检索结果
  COLD_START_CHECK    — /cold-start 调用
  SYSTEM_EVENT        — 其它系统级事件（数据库初始化、迁移等）
"""

from __future__ import annotations

import hashlib
import json
import uuid
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, auto
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# 事件类型
# ---------------------------------------------------------------------------

class AuditEventType(Enum):
    """审计事件类型（CBR 平台最简集）。"""
    CBR_RETRIEVE = auto()
    CBR_ADAPT = auto()
    CBR_REVISE = auto()
    CBR_ADOPT = auto()
    CBR_REJECT = auto()
    COLD_START_CHECK = auto()
    SYSTEM_EVENT = auto()


# 持久化到数据库时用的名称（小写 + 下划线）
EVENT_TYPE_DB_NAME = {
    AuditEventType.CBR_RETRIEVE: "cbr_retrieve",
    AuditEventType.CBR_ADAPT: "cbr_adapt",
    AuditEventType.CBR_REVISE: "cbr_revise",
    AuditEventType.CBR_ADOPT: "cbr_adopt",
    AuditEventType.CBR_REJECT: "cbr_reject",
    AuditEventType.COLD_START_CHECK: "cold_start_check",
    AuditEventType.SYSTEM_EVENT: "system_event",
}


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------

@dataclass
class AuditEntry:
    """单条不可变审计记录（除 entry_hash 字段外，其余字段写入后不再修改）。"""
    event_id: str
    timestamp: datetime
    event_type: AuditEventType
    user_id: str
    user_role: str
    ip_address: str
    session_id: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    action_detail: Dict[str, Any] = field(default_factory=dict)
    before_state: Optional[Dict[str, Any]] = None
    after_state: Optional[Dict[str, Any]] = None
    result: str = "success"
    error_message: Optional[str] = None
    entry_hash: str = ""


# ---------------------------------------------------------------------------
# 审计日志器
# ---------------------------------------------------------------------------

class AuditLogger:
    """Append-only 链式哈希审计日志器。"""

    _TABLE = "audit_logs"

    # 进程级全局锁：序列化同一进程内的所有 _ensure_last_hash + INSERT 操作，
    # 避免并发请求读到同一 previous_hash 导致链分叉
    _write_lock = asyncio.Lock()

    def __init__(self, db_conn=None) -> None:
        self._db = db_conn
        # 启动时从 DB 拿最新 entry_hash 作为链种子
        self._last_hash = ""

    def bind(self, db_conn) -> "AuditLogger":
        """绑定 asyncpg 连接（延迟绑定模式，适合在 FastAPI 端点内部创建）。"""
        self._db = db_conn
        return self

    async def _ensure_last_hash(self) -> None:
        """懒加载：在第一次写日志前查询最新 entry_hash。"""
        if self._last_hash or self._db is None:
            return
        row = await self._db.fetchrow(
            f"SELECT entry_hash FROM {self._TABLE} "
            f"ORDER BY timestamp DESC LIMIT 1"
        )
        self._last_hash = row["entry_hash"] if row else ""

    # ------------------------------------------------------------------
    # 公共 API
    # ------------------------------------------------------------------

    async def log(
        self,
        event_type: AuditEventType,
        user_id: str = "anonymous",
        user_role: str = "guest",
        ip_address: str = "",
        session_id: str = "",
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        action_detail: Optional[Dict[str, Any]] = None,
        before_state: Optional[Dict[str, Any]] = None,
        after_state: Optional[Dict[str, Any]] = None,
        result: str = "success",
        error_message: Optional[str] = None,
    ) -> str:
        """写入一条审计记录，返回 event_id。

        全局锁保护：序列化 _ensure_last_hash + INSERT，避免并发写链分叉。
        """
        async with AuditLogger._write_lock:
            await self._ensure_last_hash()

            entry = AuditEntry(
                event_id=self._generate_event_id(),
                timestamp=datetime.now(timezone.utc),
                event_type=event_type,
                user_id=user_id,
                user_role=user_role,
                ip_address=ip_address,
                session_id=session_id,
                target_type=target_type,
                target_id=target_id,
                action_detail=action_detail or {},
                before_state=before_state,
                after_state=after_state,
                result=result,
                error_message=error_message,
            )
            entry.entry_hash = self._compute_hash(entry)
            await self._insert_entry(entry)
            self._last_hash = entry.entry_hash
            return entry.event_id

    async def log_cbr_retrieval(
        self,
        new_case_id: str,
        search_params: Dict[str, Any],
        result_count: int,
        result_case_ids: List[str],
        user_id: str = "anonymous",
        user_role: str = "guest",
        ip_address: str = "",
        session_id: str = "",
    ) -> str:
        """记录一次 CBR 检索。

        入参中只放搜索参数 + 命中 ID 列表；不存完整检索结果（避免审计日志
        体积膨胀；如需全量可在 action_detail 中按需展开）。
        """
        return await self.log(
            event_type=AuditEventType.CBR_RETRIEVE,
            user_id=user_id,
            user_role=user_role,
            ip_address=ip_address,
            session_id=session_id,
            target_type="case",
            target_id=new_case_id,
            action_detail={
                "search_params": search_params,
                "result_count": result_count,
                "result_case_ids": result_case_ids,
            },
        )

    async def log_cbr_adapt(
        self,
        new_case: Dict[str, Any],
        matched_case_id: str,
        suggestion_count: int,
        user_id: str = "anonymous",
        user_role: str = "guest",
        ip_address: str = "",
        session_id: str = "",
    ) -> str:
        return await self.log(
            event_type=AuditEventType.CBR_ADAPT,
            user_id=user_id,
            user_role=user_role,
            ip_address=ip_address,
            session_id=session_id,
            target_type="case",
            target_id=matched_case_id,
            action_detail={
                "new_case": _safe_truncate(new_case, max_len=1024),
                "suggestion_count": suggestion_count,
            },
        )

    async def log_cbr_revise(
        self,
        matched_case_id: str,
        revised_count: int,
        auto_corrected: int,
        user_id: str = "anonymous",
        user_role: str = "guest",
        ip_address: str = "",
        session_id: str = "",
    ) -> str:
        return await self.log(
            event_type=AuditEventType.CBR_REVISE,
            user_id=user_id,
            user_role=user_role,
            ip_address=ip_address,
            session_id=session_id,
            target_type="case",
            target_id=matched_case_id,
            action_detail={
                "revised_count": revised_count,
                "auto_corrected": auto_corrected,
            },
        )

    # ------------------------------------------------------------------
    # 链完整性验证
    # ------------------------------------------------------------------

    async def verify_chain_integrity(
        self, start_time: Optional[datetime] = None, end_time: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """重算时间窗口内每条 entry 的 hash 并与 DB 对比。

        Returns:
            {
              "total_entries": int,
              "valid": bool,
              "violations": [{event_id, expected_hash, actual_hash}],
              "window": [start_iso, end_iso]  # 当任一为 None 时填 null
            }
        """
        if self._db is None:
            return {"total_entries": 0, "valid": False, "violations": [{"error": "no db connection"}]}

        if start_time is None:
            start_time = datetime(1970, 1, 1, tzinfo=timezone.utc)
        if end_time is None:
            end_time = datetime.now(timezone.utc)

        rows = await self._db.fetch(
            f"""
            SELECT event_id, timestamp, event_type, user_id, target_type, target_id,
                   action_detail, entry_hash
            FROM {self._TABLE}
            WHERE timestamp >= $1 AND timestamp < $2
            ORDER BY timestamp ASC
            """,
            start_time, end_time,
        )

        # 取窗口前一条作为链种子
        seed_row = await self._db.fetchrow(
            f"""
            SELECT entry_hash FROM {self._TABLE}
            WHERE timestamp < $1
            ORDER BY timestamp DESC LIMIT 1
            """,
            start_time,
        )
        previous_hash = seed_row["entry_hash"] if seed_row else ""

        violations = []
        for row in rows:
            action_detail = self._deserialize(row["action_detail"])
            # 构造合成 entry（仅参与 hash 计算，不写库）
            et_name = row["event_type"]
            et = next((e for e in AuditEventType if EVENT_TYPE_DB_NAME[e] == et_name), AuditEventType.SYSTEM_EVENT)
            synthetic = AuditEntry(
                event_id=row["event_id"],
                timestamp=row["timestamp"],
                event_type=et,
                user_id=row["user_id"],
                user_role="",
                ip_address="",
                session_id="",
                target_type=row["target_type"],
                target_id=row["target_id"],
                action_detail=action_detail,
            )
            expected = self._compute_hash_for_row(synthetic, previous_hash)
            actual = row["entry_hash"]
            if expected != actual:
                violations.append({
                    "event_id": row["event_id"],
                    "expected_hash": expected,
                    "actual_hash": actual,
                })
            previous_hash = actual

        return {
            "total_entries": len(rows),
            "valid": len(violations) == 0,
            "violations": violations,
            "window": [start_time.isoformat(), end_time.isoformat()],
        }

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------

    @staticmethod
    def _generate_event_id() -> str:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        uid = uuid.uuid4().hex[:8]
        return f"EVT-{ts}-{uid}"

    def _compute_hash(self, entry: AuditEntry) -> str:
        return self._compute_hash_for_row(entry, self._last_hash)

    @staticmethod
    def _compute_hash_for_row(entry: AuditEntry, previous_hash: str) -> str:
        """SHA-256 hex digest。

        输入负载（顺序固定，乱序即 hash 不匹配）：
          event_id | timestamp.isoformat() | event_type.name | user_id |
          target_type | target_id | action_detail (json) | previous_hash

        注：action_detail 用 sort_keys=True 规范化，因为 JSONB 在 PostgreSQL
        里不保证 key 顺序，不规范化会导致 write/verify 哈希不一致。
        """
        payload = "|".join([
            entry.event_id,
            entry.timestamp.isoformat(),
            entry.event_type.name,
            entry.user_id,
            entry.target_type or "",
            entry.target_id or "",
            AuditLogger._serialize(entry.action_detail),
            previous_hash,
        ])
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    async def _insert_entry(self, entry: AuditEntry) -> None:
        await self._db.execute(
            f"""
            INSERT INTO {self._TABLE}
                (event_id, timestamp, event_type, user_id, user_role,
                 ip_address, session_id, target_type, target_id,
                 action_detail, before_state, after_state, result,
                 error_message, entry_hash)
            VALUES
                ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
            """,
            entry.event_id,
            entry.timestamp,
            EVENT_TYPE_DB_NAME[entry.event_type],
            entry.user_id,
            entry.user_role,
            entry.ip_address,
            entry.session_id,
            entry.target_type,
            entry.target_id,
            self._serialize(entry.action_detail),
            self._serialize(entry.before_state) if entry.before_state else None,
            self._serialize(entry.after_state) if entry.after_state else None,
            entry.result,
            entry.error_message,
            entry.entry_hash,
        )

    # ------------------------------------------------------------------
    # 序列化辅助
    # ------------------------------------------------------------------

    @staticmethod
    def _serialize(obj: Any) -> str:
        """JSON-serialise *obj*，返回空 dict 的字符串。

        使用 sort_keys=True 保证 key 顺序在 JSONB 重排后哈希仍一致。
        """
        try:
            return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)
        except (TypeError, ValueError):
            return "{}"

    @staticmethod
    def _deserialize(raw: Any) -> Dict[str, Any]:
        if raw is None:
            return {}
        if isinstance(raw, dict):
            return raw
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return {}


def _safe_truncate(obj: Any, max_len: int = 1024) -> Any:
    """超长 dict 截断到 max_len 字符内，避免审计日志被检索参数撑爆。"""
    s = json.dumps(obj, ensure_ascii=False, default=str)
    if len(s) > max_len:
        return {"_truncated": s[:max_len] + "…"}
    return obj
