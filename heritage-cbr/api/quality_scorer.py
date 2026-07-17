"""质量评分 quality_score（§13.3，可执行化）

公式（文档 §13.3）：
    quality_score = 0.3 · C_data + 0.25 · C_review + 0.25 · C_outcome + 0.2 · C_freshness

模块对应文档 §13.4 的 ``api/quality_scorer.py``（P1 已落地，原状态「待新建」）。
计算结果写入 cases 表新列 ``composite_quality_score``（NUMERIC，0–1），
与原有 1–5 专家评分列 ``quality_score``（供 freshness 使用）互不干扰。

纯数值计算，不依赖外部 GIS / 向量服务，可独立单测。
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

# 权重（§13.3，求和为 1）
WEIGHTS: Dict[str, float] = {
    "data": 0.3,
    "review": 0.25,
    "outcome": 0.25,
    "freshness": 0.2,
}

# 必填字段数（§13.3.1, K = 6）
K_FIELDS: int = 6

# 时效性半衰期（§13.3.4）
FRESHNESS_HORIZON_YEARS: int = 10

# 状态 / 反馈映射（§13.3.3）
STATUS_MAP: Dict[str, float] = {
    "已落地": 1.0,
    "实施中": 0.7,
    "规划审批中": 0.4,
    "仅方案": 0.2,
}
FEEDBACK_MAP: Dict[str, float] = {
    "运营良好": 1.0,
    "一般": 0.6,
    "未知": 0.5,
    "负面": 0.0,
}

# 缺评审时的默认中性分（§13.3.2）
DEFAULT_REVIEW_SCORE: float = 0.5

# 检索降权规则（§13.3.4）
LOW_QUALITY_THRESHOLD: float = 0.4   # < 0.4：相似度 × 0.5 惩罚
EXCLUDE_THRESHOLD: float = 0.2       # < 0.2：不进入候选池
BENCHMARK_THRESHOLD: float = 0.8     # ≥ 0.8：标杆案例，优先展示


# ---------------------------------------------------------------------------
# 分项计算
# ---------------------------------------------------------------------------

def _present(value) -> bool:
    if value is None:
        return False
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) > 0
    if isinstance(value, str):
        return value.strip() != ""
    return bool(value)


def evaluate_data_completeness(
    *,
    protection_boundary=None,
    main_challenges=None,
    core_strategies=None,
    community_return_ratio: Optional[float] = None,
    area_m2: Optional[float] = None,
    buffer_zone_m: Optional[float] = None,
) -> Dict[str, object]:
    """数据完整性 C_data（§13.3.1）。返回 C_data、已填字段、缺失字段。"""
    fields = {
        "protection_boundary": _present(protection_boundary),
        "main_challenges": _present(main_challenges),
        "core_strategies": _present(core_strategies),
        "community_return_ratio": community_return_ratio is not None and (community_return_ratio or 0) > 0,
        "area_m2": area_m2 is not None and (area_m2 or 0) > 0,
        "buffer_zone_m": buffer_zone_m is not None and (buffer_zone_m or 0) > 0,
    }
    present = [k for k, v in fields.items() if v]
    missing = [k for k, v in fields.items() if not v]
    return {
        "C_data": round(len(present) / K_FIELDS, 4),
        "present_fields": present,
        "missing_fields": missing,
    }


def evaluate_review(review_scores: Optional[List[float]] = None):
    """评审分 C_review（§13.3.2）。无评审默认 0.5。"""
    if not review_scores:
        return DEFAULT_REVIEW_SCORE, "default"
    avg = sum(review_scores) / len(review_scores)
    return round(min(avg, 5.0) / 5.0, 4), "computed"


def evaluate_outcome(status: Optional[str] = None, feedback: Optional[str] = None):
    """实施效果 C_outcome（§13.3.3）。未知状态保守按「仅方案」下限计。"""
    s = STATUS_MAP.get(status, 0.2)
    f = FEEDBACK_MAP.get(feedback, 0.5)
    return round(0.5 * s + 0.5 * f, 4), {"S_status": s, "S_feedback": f}


def evaluate_freshness(completion_year: Optional[int] = None, current_year: Optional[int] = None):
    """时效性 C_freshness（§13.3.4）。缺失 completion_year 返回 None。"""
    if completion_year is None:
        return None
    y_now = current_year or date.today().year
    # 截断到 [0,1]：未来完成年份（Y_now < Y_case）不放大新鲜度
    return round(min(1.0, max(0.0, 1 - (y_now - completion_year) / FRESHNESS_HORIZON_YEARS)), 4)


# ---------------------------------------------------------------------------
# 综合评分
# ---------------------------------------------------------------------------

def compute_quality_score(
    *,
    protection_boundary=None,
    main_challenges=None,
    core_strategies=None,
    community_return_ratio: Optional[float] = None,
    area_m2: Optional[float] = None,
    buffer_zone_m: Optional[float] = None,
    review_scores: Optional[List[float]] = None,
    status: Optional[str] = None,
    feedback: Optional[str] = None,
    completion_year: Optional[int] = None,
    current_year: Optional[int] = None,
) -> Dict[str, object]:
    """综合质量评分（§13.3）。返回 quality_score、四项分解、缺失字段与检索降权标记。"""
    data = evaluate_data_completeness(
        protection_boundary=protection_boundary,
        main_challenges=main_challenges,
        core_strategies=core_strategies,
        community_return_ratio=community_return_ratio,
        area_m2=area_m2,
        buffer_zone_m=buffer_zone_m,
    )
    c_review, review_src = evaluate_review(review_scores)
    c_outcome, outcome_detail = evaluate_outcome(status, feedback)
    c_fresh = evaluate_freshness(completion_year, current_year)
    # C_freshness 缺失（无 completion_year）时保守取 0，需重新评审
    cf = c_fresh if c_fresh is not None else 0.0

    quality_score = (
        WEIGHTS["data"] * data["C_data"]
        + WEIGHTS["review"] * c_review
        + WEIGHTS["outcome"] * c_outcome
        + WEIGHTS["freshness"] * cf
    )
    quality_score = round(quality_score, 4)

    flags = {
        "low_quality_penalty": quality_score < LOW_QUALITY_THRESHOLD,
        "exclude_from_pool": quality_score < EXCLUDE_THRESHOLD,
        "is_benchmark": quality_score >= BENCHMARK_THRESHOLD,
    }

    return {
        "quality_score": quality_score,
        "C_data": data["C_data"],
        "C_review": c_review,
        "C_outcome": c_outcome,
        "C_freshness": c_fresh,
        "missing_fields": data["missing_fields"],
        "review_source": review_src,
        "outcome_detail": outcome_detail,
        "flags": flags,
    }


def apply_retrieval_downweight(quality_score: Optional[float], similarity: float) -> Dict[str, object]:
    """按 §13.3.4 检索降权规则调整相似度。

    - quality_score < 0.2：返回 exclude=True（不进入候选池）
    - 0.2 ≤ quality_score < 0.4：相似度 × 0.5 惩罚
    - quality_score ≥ 0.8：标记为标杆案例（优先展示，不改变分数）
    """
    if quality_score is None:
        return {"similarity": similarity, "exclude": False, "penalized": False, "benchmark": False}
    if quality_score < EXCLUDE_THRESHOLD:
        return {"similarity": similarity, "exclude": True, "penalized": False, "benchmark": False}
    penalized = quality_score < LOW_QUALITY_THRESHOLD
    return {
        "similarity": round(similarity * 0.5, 4) if penalized else similarity,
        "exclude": False,
        "penalized": penalized,
        "benchmark": quality_score >= BENCHMARK_THRESHOLD,
    }


# ---------------------------------------------------------------------------
# 标定自测（复算 §13.3 标定样本，参照年取 2023 与 doc 标定上下文一致）
# ---------------------------------------------------------------------------

def run_calibration(ref_year: int = 2023) -> List[Dict[str, object]]:
    """复算文档 §13.3 标定样本。

    注：doc 表中「某远郊仅方案」一行写作 0.475，是用 C_outcome=0.1 反推的
    特定反馈假设；本实现按 §13.3.3 映射（仅方案 + 未知反馈 = 0.35）忠实计算，
    结果为 0.5125。属于 doc 标定笔误，见 §13.4 勘误。
    """
    samples = [
        # 798（2022，全字段，评审4.5，已落地运营良好）
        ("798", dict(
            protection_boundary={"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}, main_challenges=["功能衰退"], core_strategies=["微更新"],
            community_return_ratio=0.18, area_m2=60000, buffer_zone_m=200,
            review_scores=[4.5, 4.5], status="已落地", feedback="运营良好",
            completion_year=2022, current_year=ref_year)),
        # 三坊七巷（2019，缺2字段，评审4.0，已落地一般）
        ("三坊七巷", dict(
            protection_boundary={"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}, main_challenges=["建筑老化"], core_strategies=["微更新"],
            community_return_ratio=0.15, area_m2=None, buffer_zone_m=None,
            review_scores=[4.0, 4.0], status="已落地", feedback="一般",
            completion_year=2019, current_year=ref_year)),
        # 远郊仅方案（2024，缺4字段，无评审，仅方案）
        ("远郊仅方案", dict(
            protection_boundary={"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}, main_challenges=None, core_strategies=None,
            community_return_ratio=None, area_m2=None, buffer_zone_m=None,
            review_scores=None, status="仅方案", feedback="未知",
            completion_year=2024, current_year=ref_year)),
    ]
    out: List[Dict[str, object]] = []
    for name, kw in samples:
        res = compute_quality_score(**kw)
        out.append({"scenario": name, "quality_score": res["quality_score"],
                    "C_data": res["C_data"], "C_review": res["C_review"],
                    "C_outcome": res["C_outcome"], "C_freshness": res["C_freshness"]})
    return out


if __name__ == "__main__":
    for row in run_calibration():
        print(row)
