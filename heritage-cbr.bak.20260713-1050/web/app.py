"""第五层：Web 可视化层 — Streamlit + Folium（轻量 MVP 版）

调用 CBR API 获取检索结果，用 Folium 渲染交互式地图。
无 PostGIS / CBRkit / GeoServer 依赖，空间运算全在 Python 层。
"""

import streamlit as st
import folium
from streamlit_folium import st_folium
import requests
import os

CBR_API = os.environ.get("CBR_API_URL", "http://localhost:8010")

st.set_page_config(page_title="HeritagePlan CBR", layout="wide")
st.title("HeritagePlan CBR — 文物保护规划案例推理")

# ── 侧边栏：检索参数 ──
with st.sidebar:
    st.header("检索参数")
    lon = st.number_input("项目经度", value=116.48, format="%.4f")
    lat = st.number_input("项目纬度", value=39.98, format="%.4f")
    level = st.selectbox("保护级别", ["", "国家级", "省级", "市级", "区级"])
    htype = st.selectbox("遗产类型", ["", "工业遗产", "传统民居", "古建筑群", "历史街区"])
    max_dist = st.slider("最大搜索半径(km)", 10, 500, 50,
                         help="阶段一空间粗筛半径；跨城检索时可调大")
    top_k = st.slider("返回案例数", 3, 10, 5)

    st.divider()
    st.subheader("查询侧语义维度")
    st.caption("填入后 Semantic / Heritage 维度才会真实生效")

    challenge_opts = ["功能衰退", "商业化风险", "建筑老化", "居民外迁", "资金不足"]
    challenges = st.multiselect("主要挑战", challenge_opts)

    strategy_opts = ["微更新", "文创植入", "数字地租", "社区参与", "功能植入",
                     "文旅融合", "生态修复"]
    strategies = st.multiselect("核心策略", strategy_opts)

    ratio = st.slider("社区返还比例（期望）", 0.0, 0.3, 0.15, 0.01)

    search = st.button("检索相似案例")

# ── 主区域：地图 + 结果 ──
col_map, col_info = st.columns([3, 2])

if search:
    with st.spinner("检索中..."):
        try:
            resp = requests.post(
                f"{CBR_API}/retrieve",
                json={
                    "center_lon": lon,
                    "center_lat": lat,
                    "protection_level": level or None,
                    "heritage_type": htype or None,
                    "max_distance_km": max_dist,
                    "top_k": top_k,
                    "main_challenges": challenges or None,
                    "core_strategies": strategies or None,
                    "community_return_ratio": ratio,
                },
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            cases = data.get("top_k", [])
            total = data.get("total_candidates", 0)
        except Exception as e:
            st.error(f"API 调用失败：{e}")
            cases = []
            total = 0

    if not cases:
        st.warning("未找到相似案例，请扩大搜索半径或调整筛选条件")
    else:
        st.success(f"从 {total} 个候选中检索到 {len(cases)} 个相似案例")

        # ── 地图渲染 ──
        with col_map:
            m = folium.Map(location=[lat, lon], zoom_start=12)

            # 新项目（红色星标）
            folium.Marker(
                [lat, lon],
                popup="新项目",
                icon=folium.Icon(color="red", icon="star"),
            ).add_to(m)

            # 新项目保护范围（红色虚线圆）
            folium.Circle(
                [lat, lon],
                radius=500,
                color="red",
                fill=True,
                fillOpacity=0.1,
                dashArray="5,5",
                popup="新项目保护区",
            ).add_to(m)

            # 历史案例（蓝色多边形 + 标记）
            for case in cases:
                case_id = case.get("case_id", "")
                sim = case.get("similarity", 0)
                name = case.get("case_name", case_id)

                # 获取 GeoJSON
                try:
                    gj_resp = requests.get(f"{CBR_API}/cases/{case_id}/geojson", timeout=5)
                    gj = gj_resp.json()
                except Exception:
                    gj = None

                if gj and gj.get("features"):
                    folium.GeoJson(
                        gj,
                        name=f"{name} (相似度:{sim:.2f})",
                        style_function=lambda x: {
                            "fillColor": "blue",
                            "color": "blue",
                            "fillOpacity": 0.15,
                            "weight": 2,
                        },
                    ).add_to(m)

                # 案例中心标记
                c_lat = case.get("center_lat", 0)
                c_lon = case.get("center_lon", 0)
                if c_lat and c_lon:
                    folium.Marker(
                        [c_lat, c_lon],
                        popup=f"{name}\n相似度: {sim:.2f}",
                        icon=folium.Icon(color="blue", icon="info-sign"),
                    ).add_to(m)

            folium.LayerControl().add_to(m)
            st_folium(m, width=600, height=500)

        # ── 结果详情 ──
        with col_info:
            st.subheader(f"检索结果（{len(cases)} 个）")
            for i, case in enumerate(cases, 1):
                sim = case.get("similarity", 0)
                name = case.get("case_name", case.get("case_id"))
                with st.expander(f"#{i} {name} — 相似度 {sim:.2f}"):
                    # 基本信息
                    st.write(f"**案例ID**: {case.get('case_id', '')}")
                    st.write(f"**遗产类型**: {case.get('heritage_type', '')}")
                    st.write(f"**保护级别**: {case.get('protection_level', '')}")
                    st.write(f"**距离**: {case.get('dist_m', 0):.0f} 米")

                    # 挑战与策略
                    challenges = case.get("main_challenges", [])
                    if challenges:
                        st.write(f"**主要挑战**: {', '.join(challenges)}")
                    strategies = case.get("core_strategies", [])
                    if strategies:
                        st.write(f"**核心策略**: {', '.join(strategies)}")

                    # 相似度分解
                    breakdown = case.get("similarity_breakdown", {})
                    if breakdown:
                        st.write("**相似度分解**:")
                        col_a, col_b, col_c, col_d = st.columns(4)
                        col_a.metric("属性", f"{breakdown.get('attr', 0):.2f}")
                        col_b.metric("语义", f"{breakdown.get('semantic', 0):.2f}")
                        col_c.metric("空间", f"{breakdown.get('spatial', 0):.4f}")
                        col_d.metric("遗产", f"{breakdown.get('heritage', 0):.2f}")

                    # 完整 JSON
                    st.json(case)

else:
    with col_map:
        st.info("点击左侧 '检索相似案例' 开始")
    with col_info:
        st.markdown(
            """
            **使用说明**：
            1. 在左侧输入新项目坐标和筛选条件
            2. 填入查询侧语义维度（主要挑战、核心策略、期望返还比例）
            3. 点击"检索相似案例"
            4. 地图上红色标记为新项目，蓝色区域为匹配的历史案例
            5. 点击案例名称查看详情和相似度分解

            **系统架构（轻量 MVP）**：
            - 数据层：PostgreSQL + JSONB（无 PostGIS/pgvector）
            - 算子层：Shapely + geopy（无 CBRkit）
            - 服务层：FastAPI REST API
            - 桌面端：QGIS 插件（可选）
            - Web 可视化：Streamlit + Folium

            **两阶段检索**：
            - 阶段一：类型群组匹配 + geopy 空间粗筛
            - 阶段二：四维混合相似度精排
              （属性 0.30 + 语义 0.30 + 空间 0.15 + 遗产 0.25）
            """
        )
