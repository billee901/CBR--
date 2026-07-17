"""第三层：服务层 — FastAPI REST API（轻量 MVP 版，无 PostGIS / CBRkit 依赖）

空间过滤在 Python 层用 geopy 完成，空间相似度在 Python 层用 Shapely 完成。
CBR 检索走 cbr_engine 的分类型两阶段检索（相似度配置见 similarity_config）。

提供端点：
  GET  /health
  POST /retrieve          — CBR 分类型两阶段检索
  GET  /cases/{id}/geojson — 案例 GeoJSON
  GET  /cases             — 列出所有案例
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional
import asyncpg
import json
import os
import geopy.distance

from cbr_engine import retrieve_two_stage

app = FastAPI(title="HeritagePlan CBR API", version="1.0")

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


@app.get("/health")
async def health():
    return {"status": "ok"}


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
               buffer_zone_m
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
        results = retrieve_two_stage(query_dict, candidates, query.top_k)
    else:
        results = []

    return {"top_k": results, "total_candidates": len(candidates)}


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
