"""算子层 — GIS 空间相似度（轻量 MVP 版，无 CBRkit / PostGIS 依赖）。

仅用 Shapely / geopy 实现空间算子，供 cbr_engine 调用。原设计中的 CBRkit
注册、PostGIS 算子已在本次 MVP 收敛中裁剪；σ 等参数由 similarity_config 注入。
"""

from math import exp


def gis_spatial_similarity(gis_a: dict, gis_b: dict, sigma: float = 5000) -> float:
    """
    空间相似度算子：距离衰减 + 多边形交并比 + 缓冲区交并比。

    Shapely / geopy 在首次调用时懒加载，使无空间运算的纯 Python 路径无需安装。

    三个子维度：
      (a) 距离衰减 — geopy 椭球距离，高斯衰减
      (b) Polygon Jaccard — Shapely 面积重叠率
      (c) 缓冲区一致性 — 缓冲区重叠率

    权重：0.4 * dist + 0.35 * jaccard + 0.25 * buffer
    """
    from shapely.geometry import shape
    import geopy.distance

    # (a) 距离衰减
    dist_m = geopy.distance.distance(
        (gis_a["center_wgs84"][1], gis_a["center_wgs84"][0]),
        (gis_b["center_wgs84"][1], gis_b["center_wgs84"][0]),
    ).meters
    dist_score = exp(-dist_m / sigma)

    # (b) Polygon Jaccard
    poly_a = shape(gis_a["protection_boundary"])
    poly_b = shape(gis_b["protection_boundary"])
    intersection = poly_a.intersection(poly_b).area
    union_area = poly_a.union(poly_b).area
    jaccard = intersection / union_area if union_area > 0 else 0

    # (c) 缓冲区一致性（度→米近似：1度 ≈ 111km）
    buf_a = poly_a.buffer(gis_a["buffer_zone_m"] / 111000)
    buf_b = poly_b.buffer(gis_b["buffer_zone_m"] / 111000)
    buf_intersection = buf_a.intersection(buf_b).area
    buf_union = buf_a.union(buf_b).area
    buf_jaccard = buf_intersection / buf_union if buf_union > 0 else 0

    return 0.4 * dist_score + 0.35 * jaccard + 0.25 * buf_jaccard


def heritage_similarity(case_json_a: dict, case_json_b: dict) -> float:
    """
    文物保护专属相似度：活化利用模式 + 社区返还比例接近度。
    """
    # 活化利用策略重叠率
    strategies_a = set(case_json_a.get("core_strategies", []))
    strategies_b = set(case_json_b.get("core_strategies", []))
    if strategies_a or strategies_b:
        strategy_sim = len(strategies_a & strategies_b) / len(strategies_a | strategies_b)
    else:
        strategy_sim = 0

    # 社区返还比例接近度
    ratio_a = case_json_a.get("community_return_ratio", 0.15)
    ratio_b = case_json_b.get("community_return_ratio", 0.15)
    ratio_sim = 1 - abs(ratio_a - ratio_b)

    return 0.6 * strategy_sim + 0.4 * ratio_sim
