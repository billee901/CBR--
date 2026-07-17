"""策略层 — 案例新鲜度衰减模型（移植自五层架构 strategy/case_freshness.py）

用于在 CBR 检索阶段对历史案例的"新鲜度"做乘法惩罚，
使过老、低使用率或低质量的案例在精排时自动降权。

新加入 heritage-cbr 的字段约定（最小可用）：
  - case.created_at          案例入库时间（ISO 日期，cases.created_at::date）
  - case.meta.retrieval_count 该案例被检索过的次数（可选）
  - case.meta.adoption_rate   该案例被采纳/复用的比例（可选）
  - case.meta.verified        是否已审核（可选，默认 False）
  - case.meta.quality_score   1-5 评分（可选，默认 3.0）

freshness = time_factor × adoption_factor × quality_factor
  - 取值范围约为 [0.27, 1.25]，作为乘法系数作用于相似度总分。
  - 任何 meta 字段缺失时，对应因子取 1.0（中性），保证向后兼容。

启动开关：similarity_config.ENABLE_FRESHNESS_DECAY
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any, Dict, Optional


class CaseFreshnessDecay:
    """案例新鲜度乘法衰减器。

    Parameters
    ----------
    time_decay_half_life_years : float
        时间因子半衰期（年）。超过此年限，时间因子衰减到 0.5。
    min_time_factor : float
        时间因子下限（防止老案例衰减到 0）。
    """

    def __init__(
        self,
        time_decay_half_life_years: float = 5.0,
        min_time_factor: float = 0.3,
    ) -> None:
        self.time_decay_half_life_years = time_decay_half_life_years
        self.min_time_factor = min_time_factor

    # ------------------------------------------------------------------
    # 单因子
    # ------------------------------------------------------------------

    def time_decay(
        self,
        case_created_at: str,
        current_date: Optional[str] = None,
    ) -> float:
        """指数时间衰减：2^(-age_years / half_life)，下限 min_time_factor。"""
        if not case_created_at:
            return 1.0
        try:
            created = datetime.strptime(str(case_created_at)[:10], "%Y-%m-%d").date()
        except ValueError:
            return 1.0
        ref = (
            datetime.strptime(current_date, "%Y-%m-%d").date()
            if current_date
            else date.today()
        )
        age_years = (ref - created).days / 365.25
        if age_years < 0:
            return 1.0
        factor = math.pow(2, -age_years / self.time_decay_half_life_years)
        return max(factor, self.min_time_factor)

    def adoption_decay(self, case_meta: Dict[str, Any]) -> float:
        """使用率衰减。

        规则：
          * retrieval_count < 3   ->  1.0  （样本不足，不惩罚）
          * adoption_rate   < 0.1 ->  0.7
          * adoption_rate   < 0.3 ->  0.85
          * 其他                    ->  1.0
        """
        if not case_meta:
            return 1.0
        retrieval_count = case_meta.get("retrieval_count", 0)
        adoption_rate = case_meta.get("adoption_rate", 0.0)

        if retrieval_count < 3:
            return 1.0
        if adoption_rate < 0.1:
            return 0.7
        if adoption_rate < 0.3:
            return 0.85
        return 1.0

    def quality_boost(self, case_meta: Dict[str, Any]) -> float:
        """质量加权。

        规则：
          * verified=True      -> 1.0 + (quality_score - 3.0) × 0.1，上限 1.25
          * pending_review=True -> 1.0
          * 其他                -> 0.9
        """
        if not case_meta:
            return 1.0
        verified = case_meta.get("verified", False)
        pending = case_meta.get("pending_review", False)

        if verified:
            quality_score = case_meta.get("quality_score", 3.0)
            return min(1.0 + (quality_score - 3.0) * 0.1, 1.25)
        if pending:
            return 1.0
        return 0.9

    # ------------------------------------------------------------------
    # 组合
    # ------------------------------------------------------------------

    def compute_total_freshness(self, case: Dict[str, Any]) -> Dict[str, Any]:
        """返回该案例的总新鲜度分及分项分解。

        入参 case 形如：
          {"created_at": "2020-06-15", "meta": {...}}
        """
        created_at = case.get("created_at", "")
        meta = case.get("meta", {}) or {}

        time_factor = self.time_decay(created_at)
        adoption_factor = self.adoption_decay(meta)
        quality_factor = self.quality_boost(meta)

        total = time_factor * adoption_factor * quality_factor

        # 计算年龄供调试/展示
        age_years = 0.0
        if created_at:
            try:
                created_date = datetime.strptime(str(created_at)[:10], "%Y-%m-%d").date()
                age_years = (date.today() - created_date).days / 365.25
            except ValueError:
                pass

        return {
            "total_freshness": round(total, 4),
            "time_factor": round(time_factor, 4),
            "adoption_factor": round(adoption_factor, 4),
            "quality_factor": round(quality_factor, 4),
            "age_years": round(age_years, 2),
        }

    def apply(self, case: Dict[str, Any]) -> float:
        """便捷方法：直接返回乘法系数。"""
        return self.compute_total_freshness(case)["total_freshness"]
