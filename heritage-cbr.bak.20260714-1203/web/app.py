"""第五层：Web 可视化层 — Streamlit + Folium（轻量 MVP 版）

调用 CBR API 获取检索结果，用 Folium 渲染交互式地图。
无 PostGIS / CBRkit / GeoServer 依赖，空间运算全在 Python 层。

Tier 1 能力：
  - 冷启动评估面板：调用 /cold-start 查看系统当前阶段
  - 改编建议：对检索 Top-1 调用 /adapt → /revise
  - 新鲜度衰减：time × adoption × quality 3 因子分解柱图

Tier 2 能力（新增）：
  - 审计日志面板：链完整性徽章 + 最近 N 条事件表 + 事件类型分布
  - 采纳/拒绝/改编按钮：调用 /adoption/record，自动 EWMA 更新 cases.adoption_rate
  - 子条目面板：调 /cases/{id}/sub-items 显示某案例下的 review_item / lesson_learned 等
  - 子条目检索：调 /sub-items/retrieve 按关键词检索最相关的子条目
"""

import streamlit as st
import folium
from streamlit_folium import st_folium
import requests
import os
import pandas as pd

CBR_API = os.environ.get("CBR_API_URL", "http://localhost:8010")

st.set_page_config(page_title="HeritagePlan CBR", layout="wide")
st.title("HeritagePlan CBR — 文物保护规划案例推理")

# ────────────────────────────────────────────────────────────────
# 顶栏：审计链完整性徽章 + 总体统计
# ────────────────────────────────────────────────────────────────
@st.cache_data(ttl=30)
def fetch_health() -> dict:
    try:
        return requests.get(f"{CBR_API}/health", timeout=3).json()
    except Exception:
        return {}

@st.cache_data(ttl=30)
def fetch_audit_verify() -> dict:
    try:
        return requests.get(f"{CBR_API}/audit/verify", timeout=5).json()
    except Exception:
        return {}

@st.cache_data(ttl=30)
def fetch_audit_stats() -> dict:
    try:
        return requests.get(f"{CBR_API}/audit/stats", timeout=3).json()
    except Exception:
        return {}

col_health, col_chain, col_stats, col_spacer = st.columns([1, 1, 2, 1])
with col_health:
    h = fetch_health()
    tier2 = h.get("tier2_features", {}) if h else {}
    audit_on = tier2.get("audit", False)
    subitem_on = tier2.get("sub_item_retrieval", False) if "sub_item_retrieval" in tier2 else True
    adoption_on = tier2.get("adoption_tracker", False) if "adoption_tracker" in tier2 else True
    st.markdown(f"**API**: `v{h.get('version','?')}` | 审计 `{'🟢' if audit_on else '🔴'}` | 子条目 `{'🟢' if subitem_on else '🔴'}` | 采纳 `{'🟢' if adoption_on else '🔴'}`")
with col_chain:
    av = fetch_audit_verify()
    if av:
        valid = av.get("valid", False)
        total = av.get("total_entries", 0)
        st.markdown(f"**审计链**: `{'🟢 完整' if valid else '🔴 异常'}` · `{total} 条记录`")
    else:
        st.markdown("**审计链**: `⚪ 不可用`")
with col_stats:
    ast = fetch_audit_stats()
    if ast and ast.get("stats"):
        items = ast["stats"][:5]
        s = " · ".join(f"{x['event_type']}:{x['count']}" for x in items)
        st.markdown(f"**7d 事件**: {s}")
    else:
        st.markdown("**7d 事件**: 无")

st.divider()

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

    # Tier 1 开关
    include_cold_start = st.checkbox(
        "包含冷启动评估",
        value=False,
        help="在 /retrieve 返回中附带 /cold-start 评估结果（系统所处阶段）",
    )

    search = st.button("检索相似案例")

    st.divider()
    st.subheader("Tier 2 工具")
    if st.button("🔍 查看审计日志", use_container_width=True):
        st.session_state["show_audit_panel"] = True

# ── 主区域：地图 + 结果 ──
col_map, col_info = st.columns([3, 2])

# ── 审计日志面板（点击侧边栏按钮触发） ──
if st.session_state.get("show_audit_panel"):
    st.divider()
    st.subheader("📋 审计日志面板")
    tab_recent, tab_stats, tab_verify = st.tabs(["最近事件", "事件统计", "链完整性"])
    with tab_recent:
        try:
            r = requests.get(f"{CBR_API}/audit/recent?limit=50", timeout=5)
            data = r.json()
            evs = data.get("events", [])
            if evs:
                df = pd.DataFrame([{
                    "时间": e["timestamp"][:19],
                    "事件": e["event_type"],
                    "用户": e["user_id"],
                    "目标": f"{e.get('target_type','')}/{e.get('target_id','')}" if e.get("target_id") else "",
                    "结果": e["result"],
                    "详情摘要": str(e.get("action_detail", {}))[:80],
                } for e in evs])
                st.dataframe(df, use_container_width=True, height=400)
            else:
                st.info("无审计事件")
        except Exception as e:
            st.error(f"获取审计日志失败：{e}")
    with tab_stats:
        ast = fetch_audit_stats()
        if ast and ast.get("stats"):
            df = pd.DataFrame(ast["stats"])
            st.dataframe(df, use_container_width=True)
            # 饼图
            chart_df = df.groupby("event_type")["count"].sum().reset_index()
            st.bar_chart(chart_df, x="event_type", y="count")
        else:
            st.info("无统计数据")
    with tab_verify:
        av = fetch_audit_verify()
        if av:
            st.json(av)
        else:
            st.error("链验证失败")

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
                    "include_cold_start": include_cold_start,
                },
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            cases = data.get("top_k", [])
            total = data.get("total_candidates", 0)
            cold = data.get("cold_start")
        except Exception as e:
            st.error(f"API 调用失败：{e}")
            cases = []
            total = 0
            cold = None

    if not cases:
        st.warning("未找到相似案例，请扩大搜索半径或调整筛选条件")
    else:
        st.success(f"从 {total} 个候选中检索到 {len(cases)} 个相似案例")

        # ── Tier 1：冷启动评估展示 ──
        if cold:
            mode = cold.get("system_mode", "?")
            mode_colors = {
                "NORMAL": "🟢", "DEGRADED_A": "🟡", "DEGRADED_B": "🟠", "RULES_ONLY": "🔴"
            }
            icon = mode_colors.get(mode, "⚪")
            with st.expander(f"{icon} 冷启动评估 — 系统阶段 {mode}", expanded=True):
                col1, col2, col3, col4 = st.columns(4)
                col1.metric("总案例", cold.get("total_cases", 0))
                col2.metric("目标类型覆盖", cold.get("type_coverage", 0))
                col3.metric("保护等级覆盖", cold.get("level_coverage", 0))
                col4.metric("建议阈值", f"{cold.get('retrieval_threshold', 0):.2f}")
                st.write(f"**置信度**：{cold.get('confidence_level', '?')}")
                st.info(cold.get("recommended_strategy", ""))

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

                    # Tier 1：freshness 分解（含柱图）
                    fresh = case.get("freshness")
                    if fresh:
                        st.write("**新鲜度分解**:")
                        col_f1, col_f2, col_f3, col_f4, col_f5 = st.columns(5)
                        col_f1.metric("综合", f"{fresh.get('total_freshness', 0):.2f}")
                        col_f2.metric("时间", f"{fresh.get('time_factor', 0):.2f}")
                        col_f3.metric("使用率", f"{fresh.get('adoption_factor', 0):.2f}")
                        col_f4.metric("质量", f"{fresh.get('quality_factor', 0):.2f}")
                        col_f5.metric("年龄", f"{fresh.get('age_years', 0):.1f}y")

                        # Tier 2 增强：3 因子柱图
                        fresh_df = pd.DataFrame({
                            "因子": ["时间", "使用率", "质量", "综合"],
                            "值": [
                                fresh.get('time_factor', 0),
                                fresh.get('adoption_factor', 0),
                                fresh.get('quality_factor', 0),
                                fresh.get('total_freshness', 0),
                            ],
                        })
                        st.bar_chart(fresh_df, x="因子", y="值", height=200)

                    # Tier 2 #3：采纳/拒绝/改编 按钮
                    st.divider()
                    st.write("**📊 反馈此案例**")
                    st.caption(f"当前 adoption_rate: `{case.get('adoption_rate', 0):.2f}` · retrieval_count: `{case.get('retrieval_count', 0)}`")
                    c_adopt, c_reject, c_adapt, c_view = st.columns(4)
                    case_id = case.get("case_id", "")
                    with c_adopt:
                        if st.button(f"✅ 采用", key=f"adopt_{case_id}", use_container_width=True):
                            try:
                                r = requests.post(f"{CBR_API}/adoption/record", json={
                                    "case_id": case_id, "action": "ADOPT", "source": "web",
                                    "user_id": "streamlit_user",
                                    "result_rank": i, "result_score": sim,
                                }, timeout=5)
                                if r.ok:
                                    d = r.json()
                                    st.success(f"已采纳 · 新的 adoption_rate: {d['new_adoption_rate']:.2f} (Δ{d['delta']:+.2f})")
                                    st.cache_data.clear()
                                else:
                                    st.error(f"失败：{r.text}")
                            except Exception as e:
                                st.error(str(e))
                    with c_reject:
                        if st.button(f"❌ 拒绝", key=f"reject_{case_id}", use_container_width=True):
                            try:
                                r = requests.post(f"{CBR_API}/adoption/record", json={
                                    "case_id": case_id, "action": "REJECT", "source": "web",
                                    "user_id": "streamlit_user",
                                    "result_rank": i, "result_score": sim,
                                }, timeout=5)
                                if r.ok:
                                    d = r.json()
                                    st.warning(f"已拒绝 · 新的 adoption_rate: {d['new_adoption_rate']:.2f} (Δ{d['delta']:+.2f})")
                                    st.cache_data.clear()
                                else:
                                    st.error(f"失败：{r.text}")
                            except Exception as e:
                                st.error(str(e))
                    with c_adapt:
                        if st.button(f"🔧 改编", key=f"adapt_evt_{case_id}", use_container_width=True):
                            try:
                                r = requests.post(f"{CBR_API}/adoption/record", json={
                                    "case_id": case_id, "action": "ADAPT", "source": "web",
                                    "user_id": "streamlit_user",
                                    "result_rank": i, "result_score": sim,
                                }, timeout=5)
                                if r.ok:
                                    d = r.json()
                                    st.success(f"已记录改编 · 新的 adoption_rate: {d['new_adoption_rate']:.2f} (Δ{d['delta']:+.2f})")
                                    st.cache_data.clear()
                            except Exception as e:
                                st.error(str(e))
                    with c_view:
                        if st.button(f"👁️ 标记查看", key=f"view_{case_id}", use_container_width=True):
                            try:
                                r = requests.post(f"{CBR_API}/adoption/record", json={
                                    "case_id": case_id, "action": "VIEW", "source": "web",
                                    "user_id": "streamlit_user",
                                    "result_rank": i, "result_score": sim,
                                }, timeout=5)
                                if r.ok:
                                    st.info(f"已记录查看事件")
                            except Exception as e:
                                st.error(str(e))

                    # Tier 2 #2：子条目列表
                    st.divider()
                    st.write("**📑 该案例的子条目**")
                    if st.button(f"加载子条目 ({case_id})", key=f"subitems_{case_id}"):
                        try:
                            r = requests.get(f"{CBR_API}/cases/{case_id}/sub-items", timeout=5)
                            if r.ok:
                                st.session_state[f"subitems_cache_{case_id}"] = r.json()
                        except Exception as e:
                            st.error(str(e))
                    cached = st.session_state.get(f"subitems_cache_{case_id}")
                    if cached and cached.get("sub_items"):
                        for si in cached["sub_items"]:
                            type_icon = {
                                "review_item": "📋", "lesson_learned": "💡",
                                "strategy_hint": "🎯", "constraint": "🚧",
                                "suggestion": "💬",
                            }.get(si["item_type"], "•")
                            with st.container(border=True):
                                st.write(f"{type_icon} **{si['item_name']}** · `{si['item_type']}`")
                                st.caption(si["content"])
                                if si.get("similarity_tags"):
                                    st.caption("tags: " + " ".join(f"`{t}`" for t in si["similarity_tags"]))
                    else:
                        st.caption("（点击上方按钮加载）")

                    # Tier 1：Reuse/Revise 改编 + 规则验证
                    if i == 1 and case.get("case_id"):
                        st.divider()
                        st.write("**🔧 Reuse / Revise 改编**")
                        with st.spinner("生成改编建议..."):
                            try:
                                new_case = {
                                    "heritage_type": htype or "",
                                    "protection_level": level or "",
                                    "center_lon": lon,
                                    "center_lat": lat,
                                    "main_challenges": challenges or [],
                                    "core_strategies": strategies or [],
                                    "community_return_ratio": ratio,
                                }
                                adapt_resp = requests.post(
                                    f"{CBR_API}/adapt",
                                    json={"new_case": new_case, "matched_case": case},
                                    timeout=10,
                                )
                                adapt_resp.raise_for_status()
                                ad = adapt_resp.json()
                                suggestions = ad.get("suggestions", [])
                                if not suggestions:
                                    st.caption("本案例无 review_items / lessons_learned 字段，未生成改编建议")
                                else:
                                    revise_resp = requests.post(
                                        f"{CBR_API}/revise",
                                        json={"suggestions": suggestions, "new_case": new_case},
                                        timeout=10,
                                    )
                                    revise_resp.raise_for_status()
                                    rv = revise_resp.json()
                                    results = rv.get("results", [])
                                    for s, r in zip(suggestions, results):
                                        with st.container(border=True):
                                            st.write(f"**{s.get('item_name','?')}** · 策略 `{s.get('adaptation_strategy','')}` · 置信度 {s.get('confidence', 0):.0%}")
                                            st.write(f"历史原文：{s.get('original_suggestion','')}")
                                            st.write(f"改编说明：{s.get('adaptation_rationale','')}")
                                            st.write(f"改编建议：**{r.get('revised_suggestion', s.get('adapted_value',''))}**")
                                            action = r.get("action_required","")
                                            if action == "自动修正":
                                                st.success(f"✅ {action} — {r.get('conflict_description','')}")
                                            elif action == "需人工判断":
                                                st.warning(f"⚠️ {action} — {r.get('conflict_description','')}")
                                            else:
                                                st.info(action)
                            except Exception as e:
                                st.warning(f"改编/修订调用失败：{e}")

                    # 完整 JSON
                    with st.popover("查看完整 JSON"):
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
            3. 勾选"包含冷启动评估"可查看系统所处阶段
            4. 点击"检索相似案例"
            5. 地图上红色标记为新项目，蓝色区域为匹配的历史案例
            6. 点击案例名称查看详情、相似度分解、新鲜度柱图、Reuse/Revise 改编建议

            **Tier 2 能力（新增）**：
            - ✅/❌/🔧/👁️ 按钮：直接对当前案例记录采纳/拒绝/改编/查看事件
              （自动 EWMA 更新 cases.adoption_rate，影响后续检索的排序）
            - 📑 子条目：每个案例下可加载 review_item / lesson_learned / strategy_hint / constraint
            - 🔍 审计日志：侧边栏"查看审计日志"按钮可调出最近 50 条审计事件 + 链完整性

            **系统架构（轻量 MVP）**：
            - 数据层：PostgreSQL + JSONB（无 PostGIS/pgvector）
            - 算子层：Shapely + geopy（无 CBRkit）
            - 服务层：FastAPI REST API
            - 桌面端：QGIS 插件（可选）
            - Web 可视化：Streamlit + Folium

            **两阶段检索**：
            - 阶段一：类型群组匹配 + geopy 空间粗筛
            - 阶段二：四维混合相似度精排
              （属性 0.30 + 语义 0.30 + 空间 0.15 + 遗产 0.25）× 新鲜度系数

            **Tier 1 能力**：
            - 新鲜度衰减：time × adoption × quality 乘法系数作用于精排分数
            - 冷启动评估：依据案例库规模/覆盖度判断 RULES_ONLY/DEGRADED_A/B/NORMAL
            - Reuse 改编：参数比例缩放 / 法规底限 / 绝对值保留
            - Revise 验证：法规底限 / 合理值域 / 多参数组合约束
            """
        )

# ────────────────────────────────────────────────────────────────
# 子条目检索（独立区域，可单独使用）
# ────────────────────────────────────────────────────────────────
st.divider()
with st.expander("🔎 子条目级检索（按关键词查具体审批意见/经验教训）", expanded=False):
    st.caption("案例级检索粒度过粗时可用：直接返回最相关的具体 review_item / lesson_learned 等")
    cs1, cs2, cs3 = st.columns([2, 1, 1])
    with cs1:
        sub_query_text = st.text_input("查询关键词（自然语言）", value="防火 木结构 民居")
    with cs2:
        sub_item_types = st.multiselect(
            "子条目类型",
            ["review_item", "lesson_learned", "strategy_hint", "constraint", "suggestion"],
        )
    with cs3:
        sub_top_k = st.number_input("top_k", min_value=1, max_value=20, value=5)
    if st.button("检索子条目"):
        try:
            r = requests.post(f"{CBR_API}/sub-items/retrieve", json={
                "heritage_type": htype or None,
                "center_lon": lon, "center_lat": lat,
                "max_distance_km": max_dist,
                "query_text": sub_query_text,
                "item_types": sub_item_types or None,
                "top_k": sub_top_k,
            }, timeout=5)
            r.raise_for_status()
            sub_data = r.json()
            sub_results = sub_data.get("top_k", [])
            st.write(f"命中 **{sub_data['count']}** 条子条目（tags used: `{sub_data.get('query_tags_used', [])}`）")
            for sr in sub_results:
                with st.container(border=True):
                    bm = sr["score_breakdown"]
                    c1, c2, c3, c4, c5, c6 = st.columns([3, 1, 1, 1, 1, 1])
                    c1.write(f"**{sr['item_name']}** · `{sr['item_type']}`")
                    c2.metric("总分", f"{sr['score']:.2f}")
                    c3.metric("属性", f"{bm['attr']:.2f}")
                    c4.metric("语义", f"{bm['semantic']:.2f}")
                    c5.metric("遗产", f"{bm['heritage']:.2f}")
                    c6.metric("空间", f"{bm['spatial']:.2f}")
                    st.caption(f"所属案例：{sr['case_name']} (`{sr['case_id']}`)")
                    st.write(sr["content"])
                    if sr.get("similarity_tags"):
                        st.caption("tags: " + " ".join(f"`{t}`" for t in sr["similarity_tags"]))
        except Exception as e:
            st.error(f"子条目检索失败：{e}")
