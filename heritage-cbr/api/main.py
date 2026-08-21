"""第三层：服务层 — FastAPI REST API（轻量 MVP 版，无 PostGIS / CBRkit 依赖）

空间过滤在 Python 层用 geopy 完成，空间相似度在 Python 层用 Shapely 完成。
CBR 检索走 cbr_engine 的分类型两阶段检索（相似度配置见 similarity_config）。

提供端点：
  GET  /health
  POST /retrieve          — CBR 分类型两阶段检索
  GET  /cases/{id}/geojson — 案例 GeoJSON
  GET  /cases             — 列出所有案例
  POST /cases             — 录入单条案例（方便导入）
  POST /cases/import      — 批量导入（JSON 数组 / CSV）
  POST /cold-start        — 冷启动阶段评估（Tier 1）
  POST /adapt             — Reuse 阶段参数改编（Tier 1）
  POST /revise            — Revise 阶段规则验证（Tier 1）
  GET  /audit/recent      — 审计日志查询（Tier 2）
  GET  /audit/verify      — 链完整性验证（Tier 2）
  POST /quality/score     — §13.3 综合质量评分（可选写回）
  GET  /quality/recompute-all — §13.3 批量回填 composite_quality_score
  POST /revise/evaluate   — §13.2 C×W 先进性评估
  POST /adapt/return-ratio — §13.1 数字地租返还比例 New_Ratio
  POST /adapt/data-vitality — §13.1.1 数据活力指数 D
  POST /geo/detect         — 检测上传空间数据的坐标系
  POST /geo/convert        — 上传空间数据→WGS84/GCJ02/BD09 转换
  POST /geo/convert-to-case — 上传空间数据→自动投影→录入案例库
"""

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from typing import Optional, List, Any, Dict
import asyncpg
import json
import os
import csv
import io
import geopy.distance

from cbr_engine import retrieve_two_stage
from similarity_config import (
    ENABLE_FRESHNESS_DECAY,
    ENABLE_COLD_START_CHECK,
    ENABLE_ADAPTATION,
    ENABLE_REVISION,
    ENABLE_AUDIT,
    ENABLE_AUTO_RETRIEVAL_COUNT,
    ENABLE_SUB_ITEM_RETRIEVAL,
    ENABLE_ADOPTION_TRACKER,
    ENABLE_QUALITY_DOWNWEIGHT,
)
from audit import audit_decorator, AuditEventType

# §13 三公式模块（P1 已落地）
from quality_scorer import compute_quality_score, apply_retrieval_downweight
from revise_evaluator import evaluate_cw
from adaptation_rules import compute_new_return_ratio, compute_data_vitality

app = FastAPI(title="基于GIS+CBR的历史文化遗产保护平台 API", version="1.3")

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", 5432)),
    "database": os.environ.get("DB_NAME", "heritage_cbr"),
    "user": os.environ.get("DB_USER", "cbr"),
    "password": os.environ.get("DB_PASSWORD", "cbr_dev_2026"),
}

# 案例写入 SQL（仅在 cases 表真实存在的列上操作；扩展字段透传进 case_json）
# 注：area_m2 / data_vitality / completion_year / status 并非 cases 表的列，
# 仅存于 case_json，避免触发表结构约束。
_INSERT_CASE_SQL = """
INSERT INTO cases (
    case_id, case_name, heritage_type, protection_level,
    main_challenges, core_strategies, case_json,
    center_lon, center_lat, protection_boundary, buffer_zone_m,
    is_active, verified, retrieval_count, adoption_rate,
    created_at, updated_at
) VALUES (
    $1, $2, $3, $4,
    $5::jsonb, $6::jsonb, $7::jsonb,
    $8, $9, $10::jsonb, $11,
    TRUE, FALSE, 0, 0.0,
    now(), now()
)
ON CONFLICT (case_id) DO NOTHING
RETURNING case_id
"""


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


class CaseCreate(BaseModel):
    """单条案例录入（仅使用 cases 表真实存在的列）"""
    case_id: str
    case_name: str
    heritage_type: Optional[str] = None
    protection_level: Optional[str] = None
    center_lon: float
    center_lat: float
    main_challenges: Optional[List[str]] = []
    core_strategies: Optional[List[str]] = []
    protection_boundary: Optional[Any] = None   # GeoJSON geometry（可选）
    buffer_zone_m: Optional[int] = 15
    extra: Optional[Dict[str, Any]] = {}         # area_m2/data_vitality/completion_year 等存这里


class CaseImportRequest(BaseModel):
    """批量导入：可同时给 JSON 案例数组与 CSV 文本"""
    cases: Optional[List[CaseCreate]] = None
    csv: Optional[str] = None


def _parse_csv_cases(text: str) -> List[CaseCreate]:
    """解析 CSV：列含 case_id,case_name,heritage_type,protection_level,
    center_lon,center_lat,main_challenges(分号分隔),core_strategies(分号分隔),buffer_zone_m"""
    reader = csv.DictReader(io.StringIO(text.strip()))
    out: List[CaseCreate] = []
    for row in reader:
        row = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items()}
        if not row.get("case_id") or not row.get("case_name"):
            continue
        out.append(CaseCreate(
            case_id=row["case_id"],
            case_name=row["case_name"],
            heritage_type=row.get("heritage_type") or None,
            protection_level=row.get("protection_level") or None,
            center_lon=float(row["center_lon"]),
            center_lat=float(row["center_lat"]),
            main_challenges=[x for x in (row.get("main_challenges") or "").split(";") if x] or [],
            core_strategies=[x for x in (row.get("core_strategies") or "").split(";") if x] or [],
            buffer_zone_m=int(row["buffer_zone_m"]) if row.get("buffer_zone_m") else 15,
        ))
    return out


async def _insert_one(conn, c: CaseCreate):
    """写入单条案例，返回 (inserted: bool, error: str|None)"""
    try:
        row = await conn.fetchrow(
            _INSERT_CASE_SQL,
            c.case_id, c.case_name, c.heritage_type, c.protection_level,
            json.dumps(c.main_challenges or []),
            json.dumps(c.core_strategies or []),
            json.dumps(c.extra or {}),
            c.center_lon, c.center_lat,
            json.dumps(c.protection_boundary) if c.protection_boundary else None,
            c.buffer_zone_m or 15,
        )
        return (row is not None, None)
    except Exception as e:  # 单条失败不影响其余
        return (False, str(e))


@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.3", "tier1_features": {
        "freshness_decay": ENABLE_FRESHNESS_DECAY,
        "cold_start_check": ENABLE_COLD_START_CHECK,
        "adaptation": ENABLE_ADAPTATION,
        "revision": ENABLE_REVISION,
    }, "tier2_features": {
        "audit": ENABLE_AUDIT,
        "auto_retrieval_count": ENABLE_AUTO_RETRIEVAL_COUNT,
        "sub_item_retrieval": ENABLE_SUB_ITEM_RETRIEVAL,
        "adoption_tracker": ENABLE_ADOPTION_TRACKER,
    }}


@app.post("/retrieve")
@audit_decorator(
    event_type=AuditEventType.CBR_RETRIEVE,
    target_type="case",
    enabled=ENABLE_AUDIT,
    extract_target_id=lambda req, resp: (
        resp.get("top_k", [{}])[0].get("case_id") if (resp and resp.get("top_k")) else None
    ),
    extract_action_detail=lambda req, resp: {
        "heritage_type": req.get("heritage_type") if req else None,
        "max_distance_km": req.get("max_distance_km") if req else None,
        "top_k_requested": req.get("top_k") if req else None,
        "result_count": len(resp.get("top_k", [])) if resp else 0,
        "total_candidates": resp.get("total_candidates") if resp else 0,
        "result_case_ids": [r.get("case_id") for r in resp.get("top_k", [])] if resp else [],
    },
)
async def retrieve(query: CaseQuery, request: Request):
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
               created_at,
               retrieval_count, adoption_rate, verified, quality_score,
               composite_quality_score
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

        # Tier 1：created_at 透传供 freshness 系数计算
        if cand.get("created_at"):
            cand["created_at"] = cand["created_at"].date().isoformat()

        # Tier 2：质量字段打包成 meta，传递给 freshness 模型（3 因子全生效）
        cand["meta"] = {
            "retrieval_count": int(cand.get("retrieval_count") or 0),
            "adoption_rate": float(cand.get("adoption_rate") or 0.0),
            "verified": bool(cand.get("verified") or False),
            "quality_score": float(cand.get("quality_score") or 3.0),
        }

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

        # Tier 1/§13.3.4：按 composite_quality_score 施加检索降权
        # （默认关闭；需先 /quality/recompute-all 回填该列，否则均为 NULL 自动跳过）
        if ENABLE_QUALITY_DOWNWEIGHT and results:
            kept = []
            for r in results:
                dw = apply_retrieval_downweight(r.get("composite_quality_score"), r["similarity"])
                if dw["exclude"]:
                    continue  # quality_score < 0.2：不进入候选池
                r["similarity"] = dw["similarity"]
                r["quality_downweight"] = dw
                kept.append(r)
            results = kept
    else:
        results = []

    # Tier 2：自动累加命中案例的 retrieval_count（feedback loop → freshness adoption_factor）
    if results and ENABLE_AUTO_RETRIEVAL_COUNT:
        hit_ids = [r["case_id"] for r in results if r.get("case_id")]
        if hit_ids:
            try:
                conn2 = await asyncpg.connect(**DB_CONFIG)
                try:
                    await conn2.execute(
                        "UPDATE cases SET retrieval_count = retrieval_count + 1 "
                        "WHERE case_id = ANY($1::text[])",
                        hit_ids,
                    )
                finally:
                    await conn2.close()
            except Exception as e:
                # 累加失败不影响主流程
                print(f"retrieval_count increment failed: {e}")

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
# 案例导入（方便录入 / 批量导入）
# ---------------------------------------------------------------------------

@app.post("/cases")
async def create_case(c: CaseCreate):
    """录入单条案例"""
    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        inserted, err = await _insert_one(conn, c)
        if err:
            raise HTTPException(400, f"导入失败：{err}")
        if not inserted:
            return {"inserted": False, "case_id": c.case_id,
                    "reason": "已存在同名 case_id（跳过）"}
        return {"inserted": True, "case_id": c.case_id}
    finally:
        await conn.close()


@app.post("/cases/import")
async def import_cases(req: CaseImportRequest):
    """批量导入：JSON 案例数组 或 CSV 文本（两者可并存）"""
    cases = list(req.cases or [])
    if req.csv and req.csv.strip():
        cases += _parse_csv_cases(req.csv)
    if not cases:
        raise HTTPException(400, "cases 与 csv 均为空")

    conn = await asyncpg.connect(**DB_CONFIG)
    inserted, skipped, errors = 0, 0, []
    try:
        for c in cases:
            ok, err = await _insert_one(conn, c)
            if ok:
                inserted += 1
            elif err:
                errors.append({"case_id": c.case_id, "error": err})
            else:
                skipped += 1
    finally:
        await conn.close()
    return {"total": len(cases), "inserted": inserted,
            "skipped": skipped, "errors": errors}


# ---------------------------------------------------------------------------
# Tier 1 新增端点（从五层架构 strategy/ core/ 移植）
# ---------------------------------------------------------------------------

@app.post("/cold-start")
@audit_decorator(
    event_type=AuditEventType.COLD_START_CHECK,
    target_type="system",
    enabled=ENABLE_AUDIT,
    extract_action_detail=lambda req, resp: {
        "heritage_type": req.get("heritage_type") if req else None,
        "system_mode": resp.get("system_mode") if resp else None,
        "total_cases": resp.get("total_cases") if resp else 0,
    },
)
async def cold_start(req: ColdStartRequest, request: Request):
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
@audit_decorator(
    event_type=AuditEventType.CBR_ADAPT,
    target_type="case",
    enabled=ENABLE_AUDIT,
    extract_target_id=lambda req, resp: (
        (req.get("matched_case", {}) or {}).get("case_id") if req else None
    ),
    extract_action_detail=lambda req, resp: {
        "matched_case_id": (req.get("matched_case", {}) or {}).get("case_id") if req else None,
        "suggestion_count": resp.get("count", 0) if resp else 0,
    },
)
async def adapt(req: AdaptRequest, request: Request):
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
@audit_decorator(
    event_type=AuditEventType.CBR_REVISE,
    target_type="case",
    enabled=ENABLE_AUDIT,
    extract_target_id=lambda req, resp: (
        (req.get("suggestions", [{}])[0] or {}).get("historical_case_id") if req and req.get("suggestions") else None
    ),
    extract_action_detail=lambda req, resp: {
        "input_suggestion_count": len(req.get("suggestions", [])) if req else 0,
        "auto_corrected_count": sum(
            1 for r in (resp.get("results", []) or []) if r.get("action_required") == "自动修正"
        ) if resp else 0,
    },
)
async def revise(req: ReviseRequest, request: Request):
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


# ---------------------------------------------------------------------------
# Tier 2：审计日志端点（链式哈希 + append-only）
# ---------------------------------------------------------------------------

@app.get("/audit/recent")
async def audit_recent(limit: int = 50, event_type: Optional[str] = None):
    """查询最近 N 条审计日志（默认 50，最多 500）。

    Parameters
    ----------
    limit : int
        返回条数上限（1-500）
    event_type : str, optional
        按事件类型过滤（cbr_retrieve / cbr_adapt / cbr_revise / cold_start_check / ...）
    """
    if not ENABLE_AUDIT:
        raise HTTPException(503, "Audit is disabled in similarity_config")

    limit = max(1, min(limit, 500))
    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        if event_type:
            rows = await conn.fetch(
                """
                SELECT event_id, timestamp, event_type, user_id, user_role,
                       ip_address, target_type, target_id, result,
                       action_detail::text as action_detail, entry_hash
                FROM audit_logs
                WHERE event_type = $1
                ORDER BY timestamp DESC
                LIMIT $2
                """,
                event_type, limit,
            )
        else:
            rows = await conn.fetch(
                """
                SELECT event_id, timestamp, event_type, user_id, user_role,
                       ip_address, target_type, target_id, result,
                       action_detail::text as action_detail, entry_hash
                FROM audit_logs
                ORDER BY timestamp DESC
                LIMIT $1
                """,
                limit,
            )
        return {
            "count": len(rows),
            "events": [
                {
                    "event_id": r["event_id"],
                    "timestamp": r["timestamp"].isoformat(),
                    "event_type": r["event_type"],
                    "user_id": r["user_id"],
                    "user_role": r["user_role"],
                    "ip_address": r["ip_address"],
                    "target_type": r["target_type"],
                    "target_id": r["target_id"],
                    "result": r["result"],
                    "action_detail": json.loads(r["action_detail"]) if r["action_detail"] else {},
                    "entry_hash": r["entry_hash"],
                }
                for r in rows
            ],
        }
    finally:
        await conn.close()


@app.get("/audit/verify")
async def audit_verify():
    """验证整个 audit_logs 表的链完整性（从头至今）。"""
    if not ENABLE_AUDIT:
        raise HTTPException(503, "Audit is disabled in similarity_config")

    from audit import AuditLogger
    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        logger = AuditLogger().bind(conn)
        result = await logger.verify_chain_integrity()
        return result
    finally:
        await conn.close()


@app.get("/audit/stats")
async def audit_stats():
    """按事件类型聚合的统计（最近 7 天）。"""
    if not ENABLE_AUDIT:
        raise HTTPException(503, "Audit is disabled in similarity_config")

    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        rows = await conn.fetch(
            """
            SELECT event_type, result, COUNT(*) as cnt
            FROM audit_logs
            WHERE timestamp > NOW() - INTERVAL '7 days'
            GROUP BY event_type, result
            ORDER BY cnt DESC
            """
        )
        return {
            "window": "7 days",
            "stats": [
                {
                    "event_type": r["event_type"],
                    "result": r["result"],
                    "count": int(r["cnt"]),
                }
                for r in rows
            ],
        }
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
# Tier 2 #2：子条目级检索端点
# ---------------------------------------------------------------------------

class SubItemQueryRequest(BaseModel):
    """子条目检索入参。"""
    heritage_type: Optional[str] = None
    protection_level: Optional[str] = None
    center_lon: Optional[float] = None
    center_lat: Optional[float] = None
    max_distance_km: float = 100.0
    item_types: Optional[List[str]] = None        # review_item / lesson_learned / strategy_hint / constraint / suggestion
    query_tags: Optional[List[str]] = None        # 与子条目 similarity_tags 做 Jaccard
    query_text: Optional[str] = None              # 备选：自然语言文本，自动抽 tag
    top_k: int = 10
    min_score: float = 0.10


class SubItemCreateRequest(BaseModel):
    """创建子条目入参。"""
    sub_item_id: str
    case_id: str
    item_type: str
    item_name: str
    content: str
    params: Optional[Dict[str, Any]] = None
    similarity_tags: Optional[List[str]] = None
    order_index: int = 0


@app.post("/sub-items/retrieve")
async def sub_items_retrieve(req: SubItemQueryRequest, request: Request):
    """子条目级 CBR 检索。

    与 /retrieve 的区别：
      - 粒度更细：返回的是具体某条 review_item / lesson_learned / strategy_hint，
        而不是整个案例
      - 维度权重不同：semantic（tag Jaccard）权重提升到 0.35，因为子条目匹配
        主要是文本/标签相似度
    """
    if not ENABLE_SUB_ITEM_RETRIEVAL:
        raise HTTPException(503, "Sub-item retrieval is disabled in similarity_config")

    from sub_item_retrieval import SubItemRetriever, SubItemQuery, extract_tags_from_text

    # 合并 query_tags 与 query_text 抽出的 tag
    tags = list(req.query_tags or [])
    if req.query_text:
        tags.extend(extract_tags_from_text(req.query_text))
    # 去重保序
    seen = set()
    deduped_tags = []
    for t in tags:
        if t and t not in seen:
            seen.add(t)
            deduped_tags.append(t)

    q = SubItemQuery(
        heritage_type=req.heritage_type,
        protection_level=req.protection_level,
        center_lon=req.center_lon,
        center_lat=req.center_lat,
        max_distance_km=req.max_distance_km,
        item_types=req.item_types,
        query_tags=deduped_tags or None,
        top_k=req.top_k,
        min_score=req.min_score,
    )

    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        retriever = SubItemRetriever(conn)
        results = await retriever.retrieve(q)
        return {
            "count": len(results),
            "top_k": results,
            "query_tags_used": deduped_tags,
        }
    finally:
        await conn.close()


@app.get("/cases/{case_id}/sub-items")
async def list_case_sub_items(case_id: str):
    """列出某案例下的所有子条目。"""
    if not ENABLE_SUB_ITEM_RETRIEVAL:
        raise HTTPException(503, "Sub-item retrieval is disabled in similarity_config")

    from sub_item_retrieval import SubItemRetriever

    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        # 先检查 case 存在
        exists = await conn.fetchval("SELECT 1 FROM cases WHERE case_id = $1", case_id)
        if not exists:
            raise HTTPException(404, f"Case not found: {case_id}")
        retriever = SubItemRetriever(conn)
        items = await retriever.list_by_case(case_id)
        return {"case_id": case_id, "count": len(items), "sub_items": items}
    finally:
        await conn.close()


@app.post("/sub-items")
async def create_sub_item(req: SubItemCreateRequest, request: Request):
    """创建（或更新）子条目。"""
    if not ENABLE_SUB_ITEM_RETRIEVAL:
        raise HTTPException(503, "Sub-item retrieval is disabled in similarity_config")

    from sub_item_retrieval import SubItemRetriever

    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        retriever = SubItemRetriever(conn)
        try:
            created = await retriever.create(
                sub_item_id=req.sub_item_id,
                case_id=req.case_id,
                item_type=req.item_type,
                item_name=req.item_name,
                content=req.content,
                params=req.params,
                similarity_tags=req.similarity_tags,
                order_index=req.order_index,
            )
            return {"status": "ok", "sub_item": created}
        except ValueError as e:
            raise HTTPException(400, str(e))
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
# Tier 2 #3：人工采纳追踪端点
# ---------------------------------------------------------------------------

class AdoptionRecordRequest(BaseModel):
    """采纳事件入参。"""
    case_id: str
    action: str                              # ADOPT / REJECT / VIEW / ADAPT
    source: str = "web"                      # web / qgis / api / mobile / other
    user_id: str = "anonymous"
    session_id: str = ""
    context_query: Optional[Dict[str, Any]] = None
    result_rank: Optional[int] = None
    result_score: Optional[float] = None
    note: Optional[str] = None


@app.post("/adoption/record")
async def adoption_record(req: AdoptionRecordRequest, request: Request):
    """记录一次采纳/拒绝/查看/改编事件。

    副作用：DB 触发器自动以 EWMA 方式更新 cases.adoption_rate（VIEW 不更新）。
    """
    if not ENABLE_ADOPTION_TRACKER:
        raise HTTPException(503, "Adoption tracker is disabled in similarity_config")

    from adoption_tracker import AdoptionTracker, AdoptionAction, AdoptionSource

    try:
        action = AdoptionAction(req.action)
        source = AdoptionSource(req.source)
    except ValueError as e:
        raise HTTPException(400, f"Invalid action/source: {e}")

    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        tracker = AdoptionTracker(conn)
        try:
            result = await tracker.record(
                case_id=req.case_id,
                action=action,
                source=source,
                user_id=req.user_id,
                session_id=req.session_id,
                context_query=req.context_query,
                result_rank=req.result_rank,
                result_score=req.result_score,
                note=req.note,
            )
            return {"status": "ok", **result}
        except ValueError as e:
            raise HTTPException(400, str(e))
    finally:
        await conn.close()


@app.get("/adoption/stats/{case_id}")
async def adoption_stats(case_id: str):
    """获取某 case 的采纳统计。"""
    if not ENABLE_ADOPTION_TRACKER:
        raise HTTPException(503, "Adoption tracker is disabled in similarity_config")

    from adoption_tracker import AdoptionTracker

    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        # 先检查 case 存在
        exists = await conn.fetchval("SELECT 1 FROM cases WHERE case_id = $1", case_id)
        if not exists:
            raise HTTPException(404, f"Case not found: {case_id}")
        tracker = AdoptionTracker(conn)
        return await tracker.get_stats(case_id)
    finally:
        await conn.close()


@app.get("/adoption/recent")
async def adoption_recent(limit: int = 50):
    """列出最近 N 条采纳事件（不分 case）。"""
    if not ENABLE_ADOPTION_TRACKER:
        raise HTTPException(503, "Adoption tracker is disabled in similarity_config")

    from adoption_tracker import AdoptionTracker

    limit = max(1, min(limit, 500))
    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        tracker = AdoptionTracker(conn)
        events = await tracker.list_recent(limit)
        return {"count": len(events), "events": events}
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
# §13 三公式端点（P1 已落地，对应 api/quality_scorer.py / revise_evaluator.py / adaptation_rules.py）
# ---------------------------------------------------------------------------

class QualityScoreRequest(BaseModel):
    """§13.3 quality_score 入参。可选写回指定案例列。"""
    protection_boundary: Optional[Any] = None
    main_challenges: Optional[List[Any]] = None
    core_strategies: Optional[List[Any]] = None
    community_return_ratio: Optional[float] = None
    area_m2: Optional[float] = None
    buffer_zone_m: Optional[float] = None
    review_scores: Optional[List[float]] = None
    status: Optional[str] = None
    feedback: Optional[str] = None
    completion_year: Optional[int] = None
    current_year: Optional[int] = None
    case_id: Optional[str] = None     # 若提供且 persist=True，写回 composite_quality_score
    persist: bool = False


@app.post("/quality/score")
async def quality_score(req: QualityScoreRequest, request: Request):
    """§13.3 综合质量评分；可选将结果写回指定案例的 composite_quality_score 列。"""
    res = compute_quality_score(
        protection_boundary=req.protection_boundary,
        main_challenges=req.main_challenges,
        core_strategies=req.core_strategies,
        community_return_ratio=req.community_return_ratio,
        area_m2=req.area_m2,
        buffer_zone_m=req.buffer_zone_m,
        review_scores=req.review_scores,
        status=req.status,
        feedback=req.feedback,
        completion_year=req.completion_year,
        current_year=req.current_year,
    )
    if req.case_id and req.persist:
        conn = await asyncpg.connect(**DB_CONFIG)
        try:
            await conn.execute(
                "UPDATE cases SET composite_quality_score=$1 WHERE case_id=$2",
                res["quality_score"], req.case_id,
            )
        finally:
            await conn.close()
    return res


@app.get("/quality/recompute-all")
async def quality_recompute_all(current_year: Optional[int] = None):
    """批量重算所有活跃案例的 composite_quality_score 并写回。

    从库内可用字段计算 C_data / C_freshness；评审分与实施效果在库内暂无对应列时取默认值
    （C_review=0.5，status 缺失按「仅方案」→ C_outcome=0.2）。用于启用
    ENABLE_QUALITY_DOWNWEIGHT 前的列回填。
    """
    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        rows = await conn.fetch(
            """
            SELECT case_id, protection_boundary, main_challenges, core_strategies,
                   buffer_zone_m, case_json::text AS case_json
            FROM cases WHERE is_active = TRUE
            """
        )
        updated = []
        for r in rows:
            cj = json.loads(r["case_json"]) if r["case_json"] else {}
            res = compute_quality_score(
                protection_boundary=r["protection_boundary"],
                main_challenges=json.loads(r["main_challenges"]) if r["main_challenges"] else [],
                core_strategies=json.loads(r["core_strategies"]) if r["core_strategies"] else [],
                community_return_ratio=cj.get("community_return_ratio"),
                area_m2=cj.get("area_m2"),
                buffer_zone_m=r["buffer_zone_m"],
                status=cj.get("outcome_status"),
                feedback=cj.get("outcome_feedback"),
                completion_year=cj.get("completion_year"),
                current_year=current_year,
            )
            await conn.execute(
                "UPDATE cases SET composite_quality_score=$1 WHERE case_id=$2",
                res["quality_score"], r["case_id"],
            )
            updated.append({"case_id": r["case_id"], "quality_score": res["quality_score"]})
        return {"updated": len(updated), "cases": updated}
    finally:
        await conn.close()


class ReviseEvalRequest(BaseModel):
    """§13.2 C×W 评估入参。"""
    protection_boundary: Optional[Any] = None
    buffer_zone_m: Optional[float] = None
    core_strategies: Optional[List[Any]] = None
    wisdom_tech: Optional[List[Any]] = None
    community_return_ratio: Optional[float] = None
    risk_mitigation: Optional[List[Any]] = None
    r_digital: Optional[float] = None
    r_human: Optional[float] = None
    r_sustain: Optional[float] = None
    digital_text: Optional[str] = None
    human_text: Optional[str] = None
    sustain_text: Optional[str] = None


@app.post("/revise/evaluate")
async def revise_evaluate(req: ReviseEvalRequest, request: Request):
    """§13.2 C×W 先进性评估（Revise 阶段规则校验前置）。"""
    return evaluate_cw(
        protection_boundary=req.protection_boundary,
        buffer_zone_m=req.buffer_zone_m,
        core_strategies=req.core_strategies,
        wisdom_tech=req.wisdom_tech,
        community_return_ratio=req.community_return_ratio,
        risk_mitigation=req.risk_mitigation,
        r_digital=req.r_digital,
        r_human=req.r_human,
        r_sustain=req.r_sustain,
        digital_text=req.digital_text,
        human_text=req.human_text,
        sustain_text=req.sustain_text,
    )


class ReturnRatioRequest(BaseModel):
    """§13.1 New_Ratio 入参。"""
    base_ratio: float
    d_new: float
    d_hist: float
    alpha: float = 1.0
    beta: float = 1.0


@app.post("/adapt/return-ratio")
async def adapt_return_ratio(req: ReturnRatioRequest, request: Request):
    """§13.1 数字地租返还比例 New_Ratio = Base_Ratio × (D_new/D_hist) × α × β。"""
    return compute_new_return_ratio(req.base_ratio, req.d_new, req.d_hist, req.alpha, req.beta)


class DataVitalityRequest(BaseModel):
    """§13.1.1 数据活力指数 D 入参（原始值，自动归一化）。"""
    poi_density: Optional[float] = None
    traffic_flow: Optional[float] = None
    iot_coverage: Optional[float] = None
    digital_asset_level: Optional[float] = None


@app.post("/adapt/data-vitality")
async def adapt_data_vitality(req: DataVitalityRequest, request: Request):
    """§13.1.1 数据活力指数 D = 0.3·P_density + 0.3·T_flow + 0.2·I_coverage + 0.2·D_asset。"""
    return {"data_vitality": compute_data_vitality(
        poi_density=req.poi_density,
        traffic_flow=req.traffic_flow,
        iot_coverage=req.iot_coverage,
        digital_asset_level=req.digital_asset_level,
    )}


# ---------------------------------------------------------------------------
# 坐标系转换端点（集成 geo-upload skill）
# 支持 SHP/GeoJSON/KML/DXF/CSV → WGS84/GCJ-02/BD-09
# ---------------------------------------------------------------------------

from fastapi import UploadFile, File, Form
from geo_upload.converter import detect_info, convert_to

import tempfile
import shutil


@app.post("/geo/detect")
async def geo_detect(
    file: UploadFile = File(...),
    lng_col: Optional[str] = Form(None),
    lat_col: Optional[str] = Form(None),
):
    """检测上传空间数据的坐标系（EPSG / 类型 / 范围 / 候选）。

    支持 SHP（需连同 .prj 一起打包）/ GeoJSON / KML / DXF / CSV。
    """
    # 保存到临时文件
    suffix = os.path.splitext(file.filename or "")[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name
    try:
        info = detect_info(tmp_path, lng_col, lat_col)
        return info
    except Exception as e:
        raise HTTPException(400, f"检测失败：{e}")
    finally:
        os.unlink(tmp_path)


@app.post("/geo/convert")
async def geo_convert(
    file: UploadFile = File(...),
    crs: Optional[str] = Form(None),        # 源 EPSG，如 EPSG:4547
    target: str = Form("wgs84"),            # wgs84 / gcj02 / bd09
    offset_lat: float = Form(0),
    offset_lng: float = Form(0),
    lng_col: Optional[str] = Form(None),
    lat_col: Optional[str] = Form(None),
):
    """将上传的空间数据重投影并返回 GeoJSON。

    - 支持格式：SHP / GeoJSON / KML / DXF / CSV
    - 输出坐标系：WGS84（Leaflet/Folium）/ GCJ-02（高德/腾讯）/ BD-09（百度）
    - 返回 GeoJSON FeatureCollection + 范围 + 校验结果
    """
    suffix = os.path.splitext(file.filename or "")[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name
    out_path = tmp_path + ".geojson"
    try:
        result = convert_to(
            path=tmp_path,
            output=out_path,
            crs=crs,
            target=target,
            offset_lat=offset_lat,
            offset_lng=offset_lng,
            lng_col=lng_col,
            lat_col=lat_col,
        )
        # 读取转换后的 GeoJSON
        with open(out_path, "r", encoding="utf-8") as f:
            geojson = json.load(f)
        return {
            "output": result["output"],
            "target": result["target"],
            "feature_count": result["feature_count"],
            "bounds": result["bounds"],
            "validation": result["validation"],
            "geojson": geojson,
        }
    except Exception as e:
        raise HTTPException(400, f"转换失败：{e}")
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        if os.path.exists(out_path):
            os.unlink(out_path)


@app.post("/geo/convert-to-case")
async def geo_convert_to_case(
    file: UploadFile = File(...),
    case_id: str = Form(...),
    case_name: str = Form(...),
    heritage_type: Optional[str] = Form(None),
    protection_level: Optional[str] = Form(None),
    crs: Optional[str] = Form(None),
    buffer_zone_m: int = Form(15),
    main_challenges: Optional[str] = Form(None),   # 分号分隔
    core_strategies: Optional[str] = Form(None),    # 分号分隔
    extra: Optional[str] = Form(None),              # JSON 字符串
):
    """上传空间数据 → 自动投影到 WGS84 → 录入案例库。

    一站式：上传 SHP/GeoJSON/KML/DXF/CSV，自动转换坐标系后，
    用首个要素的中心点作为案例坐标，保护范围几何作为 protection_boundary。
    """
    suffix = os.path.splitext(file.filename or "")[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name
    out_path = tmp_path + ".geojson"
    try:
        result = convert_to(
            path=tmp_path,
            output=out_path,
            crs=crs,
            target="wgs84",
        )
        with open(out_path, "r", encoding="utf-8") as f:
            geojson = json.load(f)

        features = geojson.get("features", [])
        if not features:
            raise HTTPException(400, "转换后无要素，无法创建案例")

        # 取首个要素的几何作为保护范围
        first_geom = features[0].get("geometry")

        # 计算所有坐标的中心点
        from geo_upload.readers import collect_coords
        vals = collect_coords(geojson)
        if not vals:
            raise HTTPException(400, "转换后无坐标")
        center_lon = sum(v[0] for v in vals) / len(vals)
        center_lat = sum(v[1] for v in vals) / len(vals)

        # 解析挑战/策略
        challenges = [x for x in (main_challenges or "").split(";") if x] or []
        strategies = [x for x in (core_strategies or "").split(";") if x] or []
        extra_dict = json.loads(extra) if extra and extra.strip() else {}

        # 写入数据库
        c = CaseCreate(
            case_id=case_id,
            case_name=case_name,
            heritage_type=heritage_type or None,
            protection_level=protection_level or None,
            center_lon=center_lon,
            center_lat=center_lat,
            main_challenges=challenges,
            core_strategies=strategies,
            protection_boundary=first_geom,
            buffer_zone_m=buffer_zone_m,
            extra=extra_dict,
        )
        conn = await asyncpg.connect(**DB_CONFIG)
        try:
            inserted, err = await _insert_one(conn, c)
            if err:
                raise HTTPException(400, f"案例写入失败：{err}")
            return {
                "inserted": inserted,
                "case_id": case_id,
                "center_lon": center_lon,
                "center_lat": center_lat,
                "feature_count": result["feature_count"],
                "bounds": result["bounds"],
                "validation": result["validation"],
            }
        finally:
            await conn.close()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"处理失败：{e}")
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        if os.path.exists(out_path):
            os.unlink(out_path)


# ---------------------------------------------------------------------------
# 启动期自动跑一次迁移（幂等）
# ---------------------------------------------------------------------------

@app.on_event("startup")
async def _run_migrations():
    """启动时按文件名顺序跑 db/init/*.sql 中的新增脚本（已应用过的会因 IF NOT EXISTS 跳过）。"""
    import os, pathlib
    init_dir = pathlib.Path(__file__).parent.parent / "db" / "init"
    if not init_dir.exists():
        return
    # 只跑 02/03/04/05/06（基础 schema 01 假定已由外部 init 脚本执行）
    target_files = [
        "02_audit_log.sql",
        "03_case_quality_fields.sql",
        "04_seed_quality_data.sql",
        "05_sub_items.sql",
        "06_adoption_events.sql",
        "07_composite_quality.sql",
    ]
    conn = await asyncpg.connect(**DB_CONFIG)
    try:
        for fname in target_files:
            fpath = init_dir / fname
            if not fpath.exists():
                continue
            sql = fpath.read_text(encoding="utf-8")
            try:
                await conn.execute(sql)
            except Exception as e:
                # 已有表/索引/触发器不视为错误
                print(f"[migration] {fname} skipped: {e}")
    finally:
        await conn.close()
