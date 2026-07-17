"""CBR 相似度与两阶段检索的单一配置源（轻量 MVP 收敛版）。

将原硬编码在 cbr_engine.py / cbr_gis_bridge.py 中的维度权重、距离衰减尺度、
类型群组、两阶段阈值集中管理，便于后续用真实案例做消融定权。

本模块不依赖任何外部 GIS / 向量服务：PostGIS、pgvector、CBRkit、GeoServer
已在本次 MVP 收敛中裁剪，几何运算仅用 Shapely / geopy。

6) Tier 1 特性开关（从五层架构移植的 4 个能力，逐一可关）：
   - ENABLE_FRESHNESS_DECAY  案例新鲜度衰减（time × adoption × quality 乘法系数）
   - ENABLE_COLD_START_CHECK  冷启动阶段判定（RULES_ONLY / DEGRADED_* / NORMAL）
   - ENABLE_ADAPTATION       Reuse 阶段参数比例改编器
   - ENABLE_REVISION         Revise 阶段规则验证与自动修正
   - ENABLE_AUTO_COLD_GUARD  阶段一自动用冷启动结果调低/调高阈值（默认 False）
"""

from __future__ import annotations

from typing import Dict, List

# 1) 维度权重：四个相似度维度的混合权重，求和为 1。
#    spatial 已由原设计中的 0.30 下调至 0.15 —— 在跨城市稀疏案例库下，空间维度
#    对绝大多数候选恒近似为 0（Polygon 不相交、σ=5km 远小于 50km 粗筛半径），
#    过高权重会遮蔽真正起区分作用的类型(attr)/语义(semantic)/遗产(heritage)维度。
DIM_WEIGHTS: Dict[str, float] = {
    "attr": 0.30,
    "semantic": 0.30,
    "spatial": 0.15,
    "heritage": 0.25,
}

# 2) 空间子权重：距离衰减 / 多边形交并比 / 缓冲区交并比
SPATIAL_SUB_WEIGHTS: Dict[str, float] = {
    "dist": 0.4,
    "polygon": 0.35,
    "buffer": 0.25,
}

# 3) 距离高斯衰减 σ（米）。默认 5000m，与既有单测兼容。
#    当 SPATIAL_SIGMA_MODE = "auto" 时，由 cbr_engine 按案例库中位质心间距覆盖此值，
#    使跨城候选得到"低但连续"的区分度，而非阶跃为 0。
SPATIAL_SIGMA_M: float = 5000.0
SPATIAL_SIGMA_MODE: str = "fixed"  # "fixed" | "auto"

# 4) 类型群组：同群组可互检（组内类型视为可比），跨群组在阶段一直接出局。
#    解决"类型不同但空间相近"的噪声候选进入精排的问题。
TYPE_GROUPS: Dict[str, List[str]] = {
    "工业遗产": ["工业遗产"],
    "历史街区": ["历史街区", "传统民居"],
    "古建筑群": ["古建筑群"],
}
# 未落入任何群组的类型，默认仅与自身匹配
DEFAULT_GROUP_SELF_MATCH: bool = True

# 5) 两阶段检索阈值
STAGE1_MAX_DIST_KM: float = 50.0        # 阶段一 geopy 空间粗筛半径
STAGE1_REQUIRE_TYPE_MATCH: bool = True  # 阶段一是否要求类型(群组)匹配
TYPE_MISMATCH_PENALTY: float = 0.0      # 跨群组候选的相似度惩罚（0=直接出局）

# 6) Tier 1 特性开关（从五层架构移植，默认全开）
ENABLE_FRESHNESS_DECAY: bool = True    # cbr_engine 阶段二对每个候选乘 freshness 系数
ENABLE_COLD_START_CHECK: bool = True   # 暴露 /cold-start 端点（不影响现有 /retrieve 行为）
ENABLE_ADAPTATION: bool = True         # 暴露 /adapt 端点（生成改编建议）
ENABLE_REVISION: bool = True           # 暴露 /revise 端点（规则验证）
ENABLE_AUTO_COLD_GUARD: bool = False   # 阶段一自动用冷启动结果调低阈值（保守默认关闭）

# 7) Tier 2 特性开关（默认开启）
ENABLE_AUDIT: bool = True              # 审计日志（链式哈希 + append-only）
ENABLE_PERMISSION_CHECK: bool = False  # 权限检查（默认关闭以保持向后兼容）
ENABLE_AUTO_RETRIEVAL_COUNT: bool = True  # /retrieve 命中后自动累加 cases.retrieval_count
ENABLE_SUB_ITEM_RETRIEVAL: bool = True    # 子条目级检索（/sub-items/retrieve）
ENABLE_ADOPTION_TRACKER: bool = True      # 人工采纳/拒绝事件追踪（/adoption/record, /adoption/stats）

# 8) 质量降权开关（§13.3.4）：检索时按 composite_quality_score 施加惩罚 / 排除 / 标杆标记
#    默认关闭；需先经 /quality/recompute-all 回填 cases.composite_quality_score 列再开启，
#    否则所有案例该列为 NULL，降权逻辑自动跳过（不惩罚）。
ENABLE_QUALITY_DOWNWEIGHT: bool = False


def types_in_same_group(a: str, b: str) -> bool:
    """判断两个遗产类型是否落入同一类型群组（可互检）。"""
    ga, gb = None, None
    for group, members in TYPE_GROUPS.items():
        if a in members:
            ga = group
        if b in members:
            gb = group
    if ga is not None and gb is not None:
        return ga == gb
    # 未分组类型：默认仅与自身匹配
    return DEFAULT_GROUP_SELF_MATCH and a == b
