"""第三层：服务层 — FastAPI REST API（轻量 MVP 版，无 PostGIS / CBRkit 依赖）

空间过滤在 Python 层用 geopy 完成，空间相似度在 Python 层用 Shapely 完成。
CBR 检索走 cbr_engine 的分类型两阶段检索（相似度配置见 similarity_config）。

提供端点：
  GET  /health
  POST /retrieve          — CBR 分类型两阶段检索
  GET  /cases/{id}/geojson — 案例 GeoJSON
  GET  /cases             — 列出所有案例
  POST /cold-start        — 冷启动阶段评估（Tier 1）
  POST /adapt             — Reuse 阶段参数改编（Tier 1）
  POST /revise            — Revise 阶段规则验证（Tier 1）
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Any, Dict
import asyncpg
import json
import os
import geopy.distance

from cbr_engine import retrieve_two_stage
from similarity_config import (
    ENABLE_FRESHNESS_DECAY,
    ENABLE_COLD_START_CHECK,
    ENABLE_ADAPTATION,
    ENABLE_REVISION,
)

app = FastAPI(title="HeritagePlan CBR API", version="1.1")

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", 5432)),
    "database": os.environ.get("DB_NAME", "heritage_cbr"),
    "user": os.environ.get("DB_USER", "cbr"),
    "password": os.environ.get("DB_PASSWORD", "cbr_dev_2026"),
}


class CaseQuery(BaseModel):
    heritage_type: Optional[str] = None
    protection_level: Optional[str] = None
    center_lon: Optional[float] = None
    center_lat: Optional[float] = None
    max_distance_km: float = 50.0
    top_k: int = 5
    # 查询侧语义/遗产维度输入（此前恒为空，导致 Semantic/Heritage 维度失效）
    main_challenges: Optional[list] = None
    core_strategies: Optional[list] = None
    community_return_ratio: float = 0.15
    # Tier 1：是否在本次检索中跑冷启动评估
    include_cold_start: bool = False


class ColdStartRequest(BaseModel):
    heritage_type: Optional[str] = None
    protection_level: Optional[str] = None


class AdaptRequest(BaseModel):
    new_case: Dict[str, Any]
    matched_case: Dict[str, Any]   # 来自 /retrieve 结果的 top-1


class ReviseRequest(BaseModel):
    suggestions: List[Any]         # AdaptRequest 输出
    new_case: Dict[str, Any]


@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.1", "tier1_features": {
        "freshness_decay": ENABLE_FRESHNESS_DECAY,
        "cold_start_check": ENABLE_COLD_START_CHECK,
        "adaptation": ENABLE_ADAPTATION,
        "revision": ENABLE_REVISION,
    }}


@app.post("/retrieve")
async def retrieve(query: CaseQuery):
    """CBR 分类型两阶段检索：阶段一类型/空间粗筛 → 阶段二可配置相似度精排"""
    conn = await asyncpg.connect(**DB_CONFIG)

    # 查询所有活跃案例（不在 SQL 层按 heritage_type 过滤，
    # 因为类型群组匹配在 cbr_engine 的阶段一完成：同群组如"历史街区"与"传统民居"应可互检）
    rows = await conn.fetch(
        """
        SELECT case_id, case_name, heritage_type, protection_level,
               main_challenges::text as main_challenges,
               core_strategies::text as core_strategies,
               case_json,
               center_lon, center_lat,
               protection_boundary::text as boundary_geojson,
               buffer_zone_m,
               created_at
        FROM cases
        WHERE is_active = TRUE
          AND ($1::text IS NULL OR protection_level = $1)
        """,
        query.protection_level,
    )
    await conn.close()

    # Python 层空间粗筛（替代 ST_DWithin）
    candidates = []
    for r in rows:
        cand = dict(r)
        cand["main_challenges"] = json.loads(cand["main_challenges"]) if cand["main_challenges"] else []
        cand["core_strategies"] = json.loads(cand["core_strategies"]) if cand["core_strategies"] else []
        cand["case_json"] = json.loads(cand["case_json"]) if cand["case_json"] else {}
        cand["protection_boundary"] = json.loads(cand["boundary_geojson"]) if cand["boundary_geojson"] else None

        # 距离计算（geopy 椭球距离）
        if query.center_lon and query.center_lat:
            dist_m = geopy.distance.distance(
                (query.center_lat, query.center_lon),
                (cand["center_lat"], cand["center_lon"]),
            ).meters
            cand["dist_m"] = round(dist_m, 1)

            # 空间粗筛
            if dist_m > query.max_distance_km * 1000:
                continue
        else:
            cand["dist_m"] = 0

        # 构造 gis_features（供 CBR 算子使用）
        if cand["protection_boundary"]:
            cand["gis_features"] = {
                "center_wgs84": [cand["center_lon"], cand["center_lat"]],
                "protection_boundary": cand["protection_boundary"],
                "buffer_zone_m": cand["buffer_zone_m"],
            }

        # 从 case_json 提取字段供 heritage_similarity 使用
        cand["community_return_ratio"] = cand["case_json"].get("community_return_ratio", 0.15)

        candidates.append(cand)

    # CBR 精算：将查询侧字段透传，使 Semantic / Heritage 维度真实生效
    query_dict = {
        "heritage_type": query.heritage_type,
        "protection_level": query.protection_level,
        "center_lon": query.center_lon,
        "center_lat": query.center_lat,
        "max_distance_km": query.max_distance_km,
        "main_challenges": query.main_challenges or [],
        "core_strategies": query.core_strategies or [],
        "community_return_ratio": query.community_return_ratio,
        "gis_features": {
            "center_wgs84": [query.center_lon or 0, query.center_lat or 0],
            "protection_boundary": {
                "type": "Polygon",
                "coordinates": [[
                    [query.center_lon or 0, query.center_lat or 0],
                    [(query.center_lon or 0) + 0.01, query.center_lat or 0],
                    [(query.center_lon or 0) + 0.01, (query.center_lat or 0) + 0.01],
                    [query.center_lon or 0, (query.center_lat or 0) + 0.01],
                    [query.center_lon or 0, query.center_lat or 0],
                ]],
            },
            "buffer_zone_m": 200,
        } if query.center_lon and query.center_lat else None,
    }

    if candidates:
        # Tier 1：可选冷启动评估（仅当请求 include_cold_start=True 时执行）
        cold_assessment = None
        if query.include_cold_start and ENABLE_COLD_START_CHECK:
            from strategy.cold_start import HeritageColdStartManager
            cold_conn = await asyncpg.connect(**DB_CONFIG)
            try:
                cold_mgr = HeritageColdStartManager(cold_conn)
                ca = await cold_mgr.assess_coverage_async({
                    "heritage_type": query.heritage_type,
                    "protection_level": query.protection_level,
                })
                cold_assessment = {
                    "system_mode": ca.system_mode.name,
                    "total_cases": ca.total_cases,
                    "type_coverage": ca.type_coverage,
                    "level_coverage": ca.level_coverage,
                    "retrieval_threshold": ca.retrieval_threshold,
                    "confidence_level": ca.confidence_level,
                    "recommended_strategy": ca.recommended_strategy,
                }
            finally:
                await cold_conn.close()
        results = retrieve_two_stage(query_dict, candidates, query.top_k, cold_assessment=cold_assessment)
    else:
        results = []

    response = {"top_k": results, "total_candidates": len(candidates)}
    if query.include_cold_start and cold_assessment:
        response["cold_start"] = cold_assessment
    return response


@app.get("/cases/{case_id}/geojson")
async def get_case_geojson(case_id: str):
    """返回案例 GeoJSON"""
    conn = await asyncpg.connect(**DB_CONFIG)
    row = await conn.fetchrow(
        """
        SELECT case_id, case_name, case_json,
               protection_boundary::text as boundary,
               center_lon, center_lat, buffer_zone_m
        FROM cases WHERE case_id = $1
        """,
        case_id,
    )
    await conn.close()

    if not row:
        raise HTTPException(404, "Case not found")

    boundary = json.loads(row["boundary"]) if row["boundary"] else None

    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "case_id": row["case_id"],
                    "case_name": row["case_name"],
                    "lat": row["center_lat"],
                    "lon": row["center_lon"],
                    "buffer_zone_m": row["buffer_zone_m"],
                    **(json.loads(row["case_json"]) if row["case_json"] else {}),
                },
                "geometry": boundary,
            }
        ],
    }


@app.get("/cases")
async def list_cases():
    """列出所有案例"""
    conn = await asyncpg.connect(**DB_CONFIG)
    rows = await conn.fetch(
        """
        SELECT case_id, case_name, heritage_type, protection_level,
               center_lon, center_lat
        FROM cases WHERE is_active = TRUE
        ORDER BY case_name
        """
    )
    await conn.close()
    return {"cases": [dict(r) for r in rows]}


# ---------------------------------------------------------------------------
# Tier 1 新增端点（从五层架构 strategy/ core/ 移植）
# ---------------------------------------------------------------------------

@app.post("/cold-start")
async def cold_start(req: ColdStartRequest):
    """冷启动阶段评估：判断当前案例库规模 / 覆盖度所处阶段。

    返回 CoverageAssessment：system_mode（RULES_ONLY/DEGRADED_A/DEGRADED_B/NORMAL）
    + 类型/保护等级覆盖度 + 推荐策略 + 建议相似度阈值。
    """
    if not ENABLE_COLD_START_CHECK:
        raise HTTPException(503, "Cold-start check is disabled in similarity_config")

    from strategy.cold_start import HeritageColdStartManager
    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        mgr = HeritageColdStartManager(conn)
        ca = await mgr.assess_coverage_async({
            "heritage_type": req.heritage_type,
            "protection_level": req.protection_level,
        })
        return {
            "system_mode": ca.system_mode.name,
            "total_cases": ca.total_cases,
            "cases_by_type": ca.cases_by_type,
            "cases_by_level": ca.cases_by_level,
            "type_coverage": ca.type_coverage,
            "level_coverage": ca.level_coverage,
            "retrieval_threshold": ca.retrieval_threshold,
            "confidence_level": ca.confidence_level,
            "recommended_strategy": ca.recommended_strategy,
        }
    finally:
        await conn.close()


@app.post("/adapt")
async def adapt(req: AdaptRequest):
    """Reuse 阶段：参数比例改编器对 matched_case 的审批意见做改编。

    输入：
      - new_case:     新申报案例
      - matched_case: /retrieve 返回的 top-1
    输出：
      - suggestions:  AdaptedSuggestion 列表（dataclass 转 dict）
    """
    if not ENABLE_ADAPTATION:
        raise HTTPException(503, "Adaptation is disabled in similarity_config")

    from core.adaptation_mapper import AdaptationMapper
    mapper = AdaptationMapper()
    suggestions = mapper.adapt(req.new_case, req.matched_case)
    return {
        "count": len(suggestions),
        "suggestions": [
            {
                "item_name": s.item_name,
                "historical_case_id": s.historical_case_id,
                "original_suggestion": s.original_suggestion,
                "adapted_value": s.adapted_value,
                "adaptation_strategy": s.adaptation_strategy.value,
                "adaptation_rationale": s.adaptation_rationale,
                "confidence": round(s.confidence, 4),
                "requires_human_review": s.requires_human_review,
            }
            for s in suggestions
        ],
    }


@app.post("/revise")
async def revise(req: ReviseRequest):
    """Revise 阶段：对 /adapt 的产出做规则验证与自动修正。

    规则（来自 core/revision_engine）：
      1. 法规底限：改编值 < 法规底限 → 自动修正为底限
      2. 合理值域：超出工程范围 → 标记"需人工判断"
      3. 组合约束：超高层+高密度+退线 → 标记"需人工判断"
    """
    if not ENABLE_REVISION:
        raise HTTPException(503, "Revision is disabled in similarity_config")

    from core.adaptation_mapper import AdaptedSuggestion, AdaptationStrategy
    from core.revision_engine import RevisionEngine

    # 重建 AdaptedSuggestion（API 入参是 dict，需要回填成 dataclass）
    objs: List[AdaptedSuggestion] = []
    for s in req.suggestions:
        try:
            objs.append(AdaptedSuggestion(
                item_name=s.get("item_name", ""),
                historical_value=s.get("historical_value"),
                historical_case_id=s.get("historical_case_id", ""),
                original_suggestion=s.get("original_suggestion", ""),
                adapted_value=s.get("adapted_value"),
                adaptation_strategy=AdaptationStrategy(s.get("adaptation_strategy", "no_adaptation")),
                adaptation_rationale=s.get("adaptation_rationale", ""),
                confidence=s.get("confidence", 0.0),
                regulation_basis=s.get("regulation_basis"),
                requires_human_review=s.get("requires_human_review", True),
            ))
        except Exception as e:
            # 跳过无法重建的项
            continue

    engine = RevisionEngine()  # regulatory_checker=None，使用硬编码规则
    results = engine.revise(objs, req.new_case)
    return {
        "count": len(results),
        "results": [
            {
                "original_suggestion": r.original_suggestion,
                "revised_suggestion": r.revised_suggestion,
                "revision_type": r.revision_type.value,
                "regulation_ref": r.regulation_ref,
                "conflict_description": r.conflict_description,
                "action_required": r.action_required,
            }
            for r in results
        ],
    }
