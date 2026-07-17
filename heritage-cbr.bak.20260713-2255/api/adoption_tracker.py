"""人工采纳追踪模块（Tier 2 #3）

解决的问题：
  cases.adoption_rate 原本是人工写死的静态值，无法反映真实使用情况。
  本模块记录用户对检索结果的实际反应（采纳/拒绝/查看/改编），
  并通过 DB 触发器（见 06_adoption_events.sql）自动以 EWMA 方式
  更新 cases.adoption_rate，使 freshness 模型中的 adoption_factor
  能够反映真实信号。

事件类型（action 取值）：
  ADOPT   — 用户明确"采用此案例的建议"
  REJECT  — 用户明确"此案例不适用"
  VIEW    — 用户查看了案例详情（弱信号，不更新 rate）
  ADAPT   — 用户基于此案例做了改编（强正向信号）

事件来源（source 取值）：
  web / qgis / api / mobile / other

数据来源：
  adoption_events 表 + update_case_adoption_rate() 触发器
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# 枚举
# ---------------------------------------------------------------------------

class AdoptionAction(str, Enum):
    ADOPT = "ADOPT"
    REJECT = "REJECT"
    VIEW = "VIEW"
    ADAPT = "ADAPT"


class AdoptionSource(str, Enum):
    WEB = "web"
    QGIS = "qgis"
    API = "api"
    MOBILE = "mobile"
    OTHER = "other"


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------

@dataclass
class AdoptionEvent:
    """单条采纳事件。"""
    event_id: str
    case_id: str
    user_id: str
    action: AdoptionAction
    source: AdoptionSource
    session_id: str = ""
    context_query: Optional[Dict[str, Any]] = None
    result_rank: Optional[int] = None
    result_score: Optional[float] = None
    note: Optional[str] = None
    created_at: Optional[datetime] = None

    @classmethod
    def from_row(cls, row: Dict[str, Any]) -> "AdoptionEvent":
        return cls(
            event_id=row["event_id"],
            case_id=row["case_id"],
            user_id=row.get("user_id", "anonymous"),
            action=AdoptionAction(row["action"]),
            source=AdoptionSource(row.get("source", "other")),
            session_id=row.get("session_id", "") or "",
            context_query=json.loads(row["context_query"]) if isinstance(row.get("context_query"), str) and row.get("context_query") else row.get("context_query"),
            result_rank=row.get("result_rank"),
            result_score=float(row["result_score"]) if row.get("result_score") is not None else None,
            note=row.get("note"),
            created_at=row.get("created_at"),
        )


# ---------------------------------------------------------------------------
# Tracker
# ---------------------------------------------------------------------------

class AdoptionTracker:
    """采纳事件追踪器。

    用法：
        tracker = AdoptionTracker(db_conn)
        await tracker.record(
            case_id="BJ_798_2022",
            action=AdoptionAction.ADOPT,
            source=AdoptionSource.WEB,
            user_id="user_42",
        )
    """

    def __init__(self, db_conn) -> None:
        self._db = db_conn

    # ------------------------------------------------------------------
    # 写
    # ------------------------------------------------------------------

    async def record(
        self,
        case_id: str,
        action: AdoptionAction,
        source: AdoptionSource = AdoptionSource.WEB,
        user_id: str = "anonymous",
        session_id: str = "",
        context_query: Optional[Dict[str, Any]] = None,
        result_rank: Optional[int] = None,
        result_score: Optional[float] = None,
        note: Optional[str] = None,
    ) -> Dict[str, Any]:
        """记录一次采纳事件。

        Returns:
            {
              "event_id": "...",
              "case_id": "...",
              "action": "ADOPT",
              "new_adoption_rate": 0.73,   # 触发器更新后的最新值
              "previous_adoption_rate": 0.65,
            }
        """
        # 读旧值（用于返回差值）
        old_rate = await self._db.fetchval(
            "SELECT adoption_rate FROM cases WHERE case_id = $1", case_id
        )
        if old_rate is None:
            raise ValueError(f"Case not found: {case_id}")

        event_id = f"ADP-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"

        # 写事件（触发器会自动更新 cases.adoption_rate）
        await self._db.execute(
            """
            INSERT INTO adoption_events
                (event_id, case_id, user_id, action, source, session_id,
                 context_query, result_rank, result_score, note)
            VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9, $10)
            """,
            event_id, case_id, user_id, action.value, source.value, session_id,
            json.dumps(context_query or {}, ensure_ascii=False),
            result_rank, result_score, note,
        )

        # 读新值
        new_rate = await self._db.fetchval(
            "SELECT adoption_rate FROM cases WHERE case_id = $1", case_id
        )

        return {
            "event_id": event_id,
            "case_id": case_id,
            "action": action.value,
            "source": source.value,
            "new_adoption_rate": round(float(new_rate or 0.0), 4),
            "previous_adoption_rate": round(float(old_rate or 0.0), 4),
            "delta": round(float(new_rate or 0.0) - float(old_rate or 0.0), 4),
        }

    # ------------------------------------------------------------------
    # 读
    # ------------------------------------------------------------------

    async def get_stats(self, case_id: str) -> Dict[str, Any]:
        """获取某 case 的采纳统计。"""
        # 总体
        summary_rows = await self._db.fetch(
            """
            SELECT action, COUNT(*) AS cnt
            FROM adoption_events
            WHERE case_id = $1
            GROUP BY action
            """,
            case_id,
        )
        summary = {r["action"]: int(r["cnt"]) for r in summary_rows}
        total = sum(summary.values())

        # 最近 10 条
        recent_rows = await self._db.fetch(
            """
            SELECT event_id, action, source, user_id, result_rank, result_score,
                   note, created_at
            FROM adoption_events
            WHERE case_id = $1
            ORDER BY created_at DESC
            LIMIT 10
            """,
            case_id,
        )
        recent = []
        for r in recent_rows:
            d = dict(r)
            d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
            d["result_score"] = float(d["result_score"]) if d.get("result_score") is not None else None
            recent.append(d)

        # 当前 adoption_rate
        cur = await self._db.fetchrow(
            "SELECT adoption_rate, retrieval_count FROM cases WHERE case_id = $1",
            case_id,
        )

        return {
            "case_id": case_id,
            "current_adoption_rate": round(float(cur["adoption_rate"]), 4) if cur else None,
            "retrieval_count": int(cur["retrieval_count"]) if cur else 0,
            "total_events": total,
            "events_by_action": summary,
            "adopt_rate_observed": (
                round((summary.get("ADOPT", 0) + summary.get("ADAPT", 0)) / total, 4)
                if total > 0 else None
            ),
            "recent_events": recent,
        }

    async def list_recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        """列出最近的采纳事件（不分 case）。"""
        rows = await self._db.fetch(
            """
            SELECT event_id, case_id, user_id, action, source, session_id,
                   result_rank, result_score, note, created_at
            FROM adoption_events
            ORDER BY created_at DESC
            LIMIT $1
            """,
            limit,
        )
        out = []
        for r in rows:
            d = dict(r)
            d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
            d["result_score"] = float(d["result_score"]) if d.get("result_score") is not None else None
            out.append(d)
        return out
