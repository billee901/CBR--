"""CBR 相似度引擎（轻量 MVP 版，无外部 GIS / 向量服务依赖）。

仅依赖 cbr_gis_bridge（Shapely / geopy）做空间算子；维度权重、距离衰减尺度、
类型群组、两阶段阈值全部来自 similarity_config，便于实验与调参。

原设计中的 CBRkit / PostGIS / pgvector 已在本次 MVP 收敛中裁剪。
"""

from cbr_gis_bridge import gis_spatial_similarity, heritage_similarity
from similarity_config import (
    DIM_WEIGHTS,
    SPATIAL_SIGMA_M,
    SPATIAL_SIGMA_MODE,
    STAGE1_MAX_DIST_KM,
    STAGE1_REQUIRE_TYPE_MATCH,
    TYPE_MISMATCH_PENALTY,
    types_in_same_group,
)


def attr_similarity(query: dict, candidate: dict) -> float:
    """属性相似度：遗产类型相等 +0.5，保护等级相等 +0.5。"""
    score = 0.0
    if query.get("heritage_type") and query.get("heritage_type") == candidate.get("heritage_type"):
        score += 0.5
    if query.get("protection_level") and query.get("protection_level") == candidate.get("protection_level"):
        score += 0.5
    return score


def semantic_similarity(query: dict, candidate: dict) -> float:
    """语义相似度：主挑战列表 Jaccard（MVP 阶段用关键词集合近似）。"""
    q = set(query.get("main_challenges", []))
    c = set(candidate.get("main_challenges", []))
    if q or c:
        return len(q & c) / len(q | c)
    return 0.0


def heritage_similarity_wrapper(query: dict, candidate: dict) -> float:
    """文物保护专属相似度：活化利用策略 + 社区返还比例接近度。"""
    q = {
        "core_strategies": query.get("core_strategies", []),
        "community_return_ratio": query.get("community_return_ratio", 0.15),
    }
    c = {
        "core_strategies": candidate.get("core_strategies", []),
        "community_return_ratio": candidate.get("community_return_ratio", 0.15),
    }
    return heritage_similarity(q, c)


def compute_total_similarity(query: dict, candidate: dict, sigma: float = SPATIAL_SIGMA_M) -> float:
    """可配置混合相似度；维度权重来自 similarity_config.DIM_WEIGHTS。"""
    gis_q = query.get("gis_features", {})
    gis_c = candidate.get("gis_features", {})
    if gis_q and gis_c:
        spatial = gis_spatial_similarity(gis_q, gis_c, sigma=sigma)
    else:
        spatial = 0.0

    return (
        DIM_WEIGHTS["attr"] * attr_similarity(query, candidate)
        + DIM_WEIGHTS["semantic"] * semantic_similarity(query, candidate)
        + DIM_WEIGHTS["spatial"] * spatial
        + DIM_WEIGHTS["heritage"] * heritage_similarity_wrapper(query, candidate)
    )


def _effective_sigma(candidates: list) -> float:
    """空间衰减尺度：auto 模式下按案例库中位质心间距归一化，避免跨域阶跃为 0。"""
    if SPATIAL_SIGMA_MODE != "auto":
        return SPATIAL_SIGMA_M
    import geopy.distance

    pts = [
        (c["center_lat"], c["center_lon"])
        for c in candidates
        if c.get("center_lat") and c.get("center_lon")
    ]
    if len(pts) < 2:
        return SPATIAL_SIGMA_M
    dists = []
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            dists.append(geopy.distance.distance(pts[i], pts[j]).meters)
    dists.sort()
    median = dists[len(dists) // 2]
    return max(median / 3.0, SPATIAL_SIGMA_M)


def retrieve_two_stage(query: dict, candidates: list, top_k: int = 5) -> list:
    """分类型两阶段检索。

    阶段一（候选生成）：类型(群组)匹配 + geopy 空间粗筛(max_distance_km)，
        跨群组且不属同群组者直接出局，杜绝"类型不同但空间相近"的噪声候选。
    阶段二（精排）：桶内候选按可配置混合相似度排序，返回 Top-K 及相似度分解。
    """
    q_type = query.get("heritage_type")
    q_lat, q_lon = query.get("center_lat"), query.get("center_lon")
    max_km = query.get("max_distance_km", STAGE1_MAX_DIST_KM)

    bucket = []
    for cand in candidates:
        # 阶段一：类型 / 群组匹配
        if STAGE1_REQUIRE_TYPE_MATCH and q_type:
            if not types_in_same_group(q_type, cand.get("heritage_type", "")):
                continue
        # 阶段一：空间粗筛
        if q_lat and q_lon and cand.get("center_lat") and cand.get("center_lon"):
            import geopy.distance

            d = geopy.distance.distance(
                (q_lat, q_lon), (cand["center_lat"], cand["center_lon"])
            ).meters
            cand = {**cand, "dist_m": round(d, 1)}
            if d > max_km * 1000:
                continue
        bucket.append(cand)

    # 跨群组候选的相似度惩罚（默认 0=已在阶段一出局）
    penalty = TYPE_MISMATCH_PENALTY

    sigma = _effective_sigma(bucket)
    scored = []
    for cand in bucket:
        total = max(0.0, compute_total_similarity(query, cand, sigma=sigma) - penalty)
        gis_q = query.get("gis_features", {})
        gis_c = cand.get("gis_features", {})
        spatial = (
            gis_spatial_similarity(gis_q, gis_c, sigma=sigma)
            if (gis_q and gis_c)
            else 0.0
        )
        scored.append(
            {
                **cand,
                "similarity": round(total, 4),
                "similarity_breakdown": {
                    "attr": round(attr_similarity(query, cand), 4),
                    "semantic": round(semantic_similarity(query, cand), 4),
                    "spatial": round(spatial, 4),
                    "heritage": round(heritage_similarity_wrapper(query, cand), 4),
                },
            }
        )
    scored.sort(key=lambda x: x["similarity"], reverse=True)
    return scored[:top_k]
