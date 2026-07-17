"""子条目级检索模块（Tier 2 #2）

解决的问题：
  案例级 CBR 粒度过粗。用户常问"哪条具体审批意见/经验教训/策略提示适用于我"，
  而不是"哪个案例最像"。本模块将"案例"分解为可独立检索的"子条目"。

设计原则：
  - 不引入新的相似度算法，复用 cases 级别的 attr/semantic/heritage 维度
  - 子条目的相似度 = 子条目 attr (item_type匹配) + semantic (标签 Jaccard) +
    heritage (所属 case 的 heritage_type 匹配) + 时空权重（所属 case 距离）
  - 审计：检索/创建子条目都走 audit 装饰器

数据来源：
  case_sub_items 表（见 db/init/05_sub_items.sql）
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------

@dataclass
class SubItem:
    """单个子条目。"""
    sub_item_id: str
    case_id: str
    item_type: str                    # review_item / lesson_learned / strategy_hint / constraint / suggestion
    item_name: str
    content: str
    params: Dict[str, Any] = field(default_factory=dict)
    similarity_tags: List[str] = field(default_factory=list)
    order_index: int = 0
    is_active: bool = True

    # 所属 case 的扩展信息（join 进来，供相似度计算与展示）
    case_name: str = ""
    heritage_type: str = ""
    protection_level: str = ""
    center_lon: float = 0.0
    center_lat: float = 0.0

    @classmethod
    def from_row(cls, row: Dict[str, Any]) -> "SubItem":
        return cls(
            sub_item_id=row["sub_item_id"],
            case_id=row["case_id"],
            item_type=row["item_type"],
            item_name=row["item_name"],
            content=row["content"],
            params=json.loads(row["params"]) if isinstance(row.get("params"), str) else (row.get("params") or {}),
            similarity_tags=json.loads(row["similarity_tags"]) if isinstance(row.get("similarity_tags"), str) else (row.get("similarity_tags") or []),
            order_index=row.get("order_index", 0) or 0,
            is_active=row.get("is_active", True),
            case_name=row.get("case_name", ""),
            heritage_type=row.get("heritage_type", ""),
            protection_level=row.get("protection_level", ""),
            center_lon=row.get("center_lon", 0.0) or 0.0,
            center_lat=row.get("center_lat", 0.0) or 0.0,
        )


@dataclass
class SubItemQuery:
    """子条目查询条件。"""
    # 继承自 CaseQuery 的过滤
    heritage_type: Optional[str] = None
    protection_level: Optional[str] = None
    center_lon: Optional[float] = None
    center_lat: Optional[float] = None
    max_distance_km: float = 100.0

    # 子条目特有过滤
    item_types: Optional[List[str]] = None    # 限定子条目类型
    query_tags: Optional[List[str]] = None    # 用户查询关键词（与 similarity_tags 做 Jaccard）

    # 检索控制
    top_k: int = 10
    min_score: float = 0.10                   # 低于此分的子条目丢弃


# ---------------------------------------------------------------------------
# 检索器
# ---------------------------------------------------------------------------

class SubItemRetriever:
    """子条目级 CBR 检索器。

    用法：
        retriever = SubItemRetriever(db_conn)
        results = await retriever.retrieve(query)
    """

    # 维度权重（子条目级）
    W_ATTR = 0.30          # item_type 命中权重
    W_SEMANTIC = 0.35      # similarity_tags 与查询关键词的 Jaccard
    W_HERITAGE = 0.25      # 所属 case 的 heritage_type 匹配
    W_SPATIAL = 0.10       # 所属 case 距查询点的距离衰减

    def __init__(self, db_conn) -> None:
        self._db = db_conn

    async def retrieve(self, q: SubItemQuery) -> List[Dict[str, Any]]:
        """执行子条目检索。"""
        # 1) SQL 拉取候选子条目 + 所属 case 信息
        type_filter_sql = ""
        params: List[Any] = []
        if q.item_types:
            params.append(q.item_types)
            type_filter_sql = f"AND s.item_type = ANY(${len(params)}::text[])"

        # 保护等级过滤
        level_filter_sql = ""
        if q.protection_level:
            params.append(q.protection_level)
            level_filter_sql = f"AND c.protection_level = ${len(params)}"

        # 激活过滤
        sql = f"""
            SELECT s.sub_item_id, s.case_id, s.item_type, s.item_name,
                   s.content, s.params::text as params,
                   s.similarity_tags::text as similarity_tags,
                   s.order_index, s.is_active,
                   c.case_name, c.heritage_type, c.protection_level,
                   c.center_lon, c.center_lat
            FROM case_sub_items s
            JOIN cases c ON s.case_id = c.case_id
            WHERE s.is_active = TRUE
              AND c.is_active = TRUE
              {type_filter_sql}
              {level_filter_sql}
        """
        rows = await self._db.fetch(sql, *params)
        if not rows:
            return []

        # 2) 加载到 SubItem
        items = [SubItem.from_row(dict(r)) for r in rows]

        # 3) 过滤 + 算分
        import geopy.distance
        query_tags_set = {t.strip() for t in (q.query_tags or []) if t.strip()}

        scored: List[Dict[str, Any]] = []
        for it in items:
            # attr 维度：item_type 是否在用户限定集合内（命中=1.0，否则按缺省值）
            attr = 1.0
            if q.item_types and it.item_type not in q.item_types:
                attr = 0.0

            # semantic 维度：tag Jaccard
            tags_set = set(it.similarity_tags or [])
            if query_tags_set:
                union = query_tags_set | tags_set
                inter = query_tags_set & tags_set
                semantic = len(inter) / len(union) if union else 0.0
            else:
                # 用户未指定 tag 时，按子条目本身 tag 数量给一个基础分（避免全 0）
                semantic = min(0.3, len(tags_set) * 0.1)

            # heritage 维度：所属 case 的 heritage_type 匹配
            heritage = 1.0 if (q.heritage_type and it.heritage_type == q.heritage_type) else (
                0.5 if not q.heritage_type else 0.0
            )

            # spatial 维度：所属 case 距查询点
            spatial = 0.5  # 默认中性（无坐标）
            if q.center_lon and q.center_lat and it.center_lon and it.center_lat:
                try:
                    dist_m = geopy.distance.distance(
                        (q.center_lat, q.center_lon),
                        (it.center_lat, it.center_lon),
                    ).meters
                    if dist_m > q.max_distance_km * 1000:
                        continue
                    # 线性衰减：0m→1.0, max_distance→0.0
                    spatial = max(0.0, 1.0 - dist_m / (q.max_distance_km * 1000))
                except Exception:
                    pass

            total = (
                self.W_ATTR * attr
                + self.W_SEMANTIC * semantic
                + self.W_HERITAGE * heritage
                + self.W_SPATIAL * spatial
            )
            if total < q.min_score:
                continue

            scored.append({
                "sub_item_id": it.sub_item_id,
                "case_id": it.case_id,
                "case_name": it.case_name,
                "item_type": it.item_type,
                "item_name": it.item_name,
                "content": it.content,
                "params": it.params,
                "similarity_tags": it.similarity_tags,
                "score": round(total, 4),
                "score_breakdown": {
                    "attr": round(attr, 4),
                    "semantic": round(semantic, 4),
                    "heritage": round(heritage, 4),
                    "spatial": round(spatial, 4),
                },
                "case_meta": {
                    "heritage_type": it.heritage_type,
                    "protection_level": it.protection_level,
                },
            })

        # 4) 排序 + top_k
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:q.top_k]

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    async def list_by_case(self, case_id: str) -> List[Dict[str, Any]]:
        """列出某 case 下的所有子条目。"""
        rows = await self._db.fetch(
            """
            SELECT s.sub_item_id, s.case_id, s.item_type, s.item_name,
                   s.content, s.params::text as params,
                   s.similarity_tags::text as similarity_tags,
                   s.order_index, s.is_active, s.created_at, s.updated_at,
                   c.case_name
            FROM case_sub_items s
            JOIN cases c ON s.case_id = c.case_id
            WHERE s.case_id = $1
            ORDER BY s.order_index, s.sub_item_id
            """,
            case_id,
        )
        out = []
        for r in rows:
            d = dict(r)
            d["params"] = json.loads(d["params"]) if d.get("params") else {}
            d["similarity_tags"] = json.loads(d["similarity_tags"]) if d.get("similarity_tags") else []
            d["created_at"] = d["created_at"].isoformat() if d.get("created_at") else None
            d["updated_at"] = d["updated_at"].isoformat() if d.get("updated_at") else None
            out.append(d)
        return out

    async def create(
        self,
        sub_item_id: str,
        case_id: str,
        item_type: str,
        item_name: str,
        content: str,
        params: Optional[Dict[str, Any]] = None,
        similarity_tags: Optional[List[str]] = None,
        order_index: int = 0,
    ) -> Dict[str, Any]:
        """创建子条目。"""
        # 验证 case 存在
        exists = await self._db.fetchval(
            "SELECT 1 FROM cases WHERE case_id = $1 AND is_active = TRUE", case_id
        )
        if not exists:
            raise ValueError(f"Case not found or inactive: {case_id}")

        # 验证 item_type
        valid_types = {"review_item", "lesson_learned", "strategy_hint", "constraint", "suggestion"}
        if item_type not in valid_types:
            raise ValueError(f"Invalid item_type: {item_type}. Must be one of {valid_types}")

        await self._db.execute(
            """
            INSERT INTO case_sub_items
                (sub_item_id, case_id, item_type, item_name, content,
                 params, similarity_tags, order_index)
            VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb, $8)
            ON CONFLICT (sub_item_id) DO UPDATE SET
                item_type = EXCLUDED.item_type,
                item_name = EXCLUDED.item_name,
                content = EXCLUDED.content,
                params = EXCLUDED.params,
                similarity_tags = EXCLUDED.similarity_tags,
                order_index = EXCLUDED.order_index,
                updated_at = NOW()
            """,
            sub_item_id, case_id, item_type, item_name, content,
            json.dumps(params or {}, ensure_ascii=False),
            json.dumps(similarity_tags or [], ensure_ascii=False),
            order_index,
        )

        return {
            "sub_item_id": sub_item_id,
            "case_id": case_id,
            "item_type": item_type,
            "item_name": item_name,
            "content": content,
            "params": params or {},
            "similarity_tags": similarity_tags or [],
            "order_index": order_index,
        }


# ---------------------------------------------------------------------------
# 文本提取（从查询文本中猜 tag）
# ---------------------------------------------------------------------------

# 简单的中文/英文关键词 tokenizer
_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]+|[A-Za-z][A-Za-z0-9_]+")

def extract_tags_from_text(text: str) -> List[str]:
    """从自然语言文本中抽取关键词（用作 SubItemQuery.query_tags 的备选值）。"""
    if not text:
        return []
    # 简单策略：取最长 5 个 token，去重保序
    seen: Set[str] = set()
    out: List[str] = []
    for tok in _TOKEN_RE.findall(text):
        if len(tok) < 2:
            continue
        if tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
        if len(out) >= 8:
            break
    return out
