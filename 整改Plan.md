# HeritagePlan CBR 系统 — 整改 Plan（MVP 收敛）

> 本文件将《CBR + GIS 智慧城市规划辅助决策系统》设计审查的 10 条建议逐条映射为整改项，
> 标注影响文件与执行状态，并界定 MVP 边界与远期增强引入阈值。
> 代码整改已在 `heritage-cbr/` 中落地（详见各条"状态"）。

## 一、审查建议 → 整改项映射

| # | 审查建议 | 整改项 | 影响文件 | 状态 |
|---|----------|--------|----------|------|
| 1 | 文档与实现严重脱节（五层互联 vs 无 PostGIS 版本） | 收敛为"普通 PostgreSQL + JSONB 几何 + Shapely/geopy + Streamlit/Folium"单一轻量路线，删除矛盾组件 | docker-compose.yml、db/Dockerfile、01_schema.sql、requirements.txt、start.sh | 已整改 |
| 2 | 空间相似度在跨域稀疏案例库下退化为 0，却权重最高 | 新增 `similarity_config.py` 集中权重；spatial 由 0.30 下调至 0.15；σ 支持 auto（按案例库中位间距归一化）避免阶跃；引入分类型两阶段检索规避跨域噪声 | api/similarity_config.py、api/cbr_engine.py | 已整改 |
| 3 | Semantic_Sim 名不副实（实为 Jaccard，向量库建了没接线） | 删除 pgvector/text_embedding/ivfflat 与 `generate_embeddings.py`；明确 MVP 阶段用挑战列表 Jaccard，语义嵌入列为远期增强（需先标准化标签再编码） | db/init/01_schema.sql、db/generate_embeddings.py(删)、api/requirements.txt | 已整改 |
| 4 | "数字地租""C×W 评估"等创新点缺乏可操作公式 | 文档侧需补可执行公式与标定样本（代码无法凭空实现）；本计划列为 P1 文档整改，未进入代码范围 | 设计文档（待补） | 待文档补充 |
| 5 | 索引/性能论证早产（ivfflat lists=100 对 3 条数据错误） | 删除 ivfflat 索引；明确"案例 < 5000 用全遍历 + 内存计算，不引任何向量库/空间索引" | db/init/01_schema.sql、整改 Plan §三 | 已整改 |
| 6 | CBRkit API 用法与真实库不符且未调用 | 删除 requirements 中 `cbrkit`；去除 engine/bridge 中 CBRkit 不实 docstring；MVP 用手写相似度（更可控、权重易调） | api/requirements.txt、api/cbr_engine.py、api/cbr_gis_bridge.py | 已整改 |
| 7 | GIS 工程细节 bug（度→米缓冲近似、GEOGRAPHY vs JSONB 不一致） | 统一为 JSONB GeoJSON + Shapely/geopy，不引入 PostGIS 直到确需事务化空间查询；保留 1°≈111km 近似但仅作用于缓冲区子项，已加注 | api/cbr_gis_bridge.py、db/Dockerfile | 已整改 |
| 8 | 展示层过度堆叠（GeoServer + QGIS + Folium 三套） | 删除 GeoServer 服务；MVP 仅保留 Streamlit + Folium；QGIS 插件 / GeoServer 作为"对接既有规划院工作台"的可选增强单独评估 ROI | docker-compose.yml、start.sh | 已整改 |
| 9 | LLM 落地优先级应后置（Function Calling 自由映射有幻觉风险） | 收敛版本不含 LLM 调用；将"对话式追问改权重"作为远期 UX 特性，先于 Function Calling 翻译实现 | 不涉及代码改动（已剔除 LLM 路径） | 已整改（代码侧） |
| 10 | 冷启动与案例质量（异质案例统一权重难适配） | 新增类型群组（工业遗产/历史街区/传统民居/古建筑群）做阶段一分桶；`quality_score` 算法列为 P1 文档整改 | api/similarity_config.py、api/cbr_engine.py | 已整改（检索侧） |

## 二、已落地的代码整改清单

### 新增
- `heritage-cbr/api/similarity_config.py`：维度权重 `DIM_WEIGHTS`、空间子权重、σ（固定/auto）、类型群组 `TYPE_GROUPS`、两阶段阈值 `STAGE1_*` 的单一配置源；提供 `types_in_same_group()`。

### 修改
- `heritage-cbr/api/cbr_engine.py`：重写为配置驱动；新增 `retrieve_two_stage()`（阶段一类型/空间粗筛 → 阶段二可配置混合相似度精排，返回含 `similarity_breakdown` 的 Top-K）；删除硬编码权重与 CBRkit 声明；geopy 懒加载。
- `heritage-cbr/api/cbr_gis_bridge.py`：去除 CBRkit/PostGIS 不实声明；shapely/geopy 改为函数内懒加载（无空间运算路径无需安装）。
- `heritage-cbr/api/main.py`：`CaseQuery` 增加可选 `main_challenges`/`core_strategies`/`community_return_ratio` 并透传至 `query_dict`，修复查询侧 Semantic/Heritage 维度恒为 0 的 bug；检索改用 `retrieve_two_stage`；去除 PostGIS/CBRkit 不实声明。
- `heritage-cbr/api/requirements.txt`：删除 `cbrkit`、`geopandas`、`pyproj`、`sentence-transformers`（保留 `shapely`、`geopy`、`fastapi`、`uvicorn`、`asyncpg`、`pydantic`）。
- `heritage-cbr/db/init/01_schema.sql`：删除 `CREATE EXTENSION vector`、`text_embedding vector(1024)` 列、`idx_cases_embedding` ivfflat 索引及 pgvector 注释。
- `heritage-cbr/db/Dockerfile`：`postgis/postgis:15-3.4` → `postgres:15`，删除 pgvector 源码编译段。
- `heritage-cbr/docker/docker-compose.yml`：删除 `geoserver` 服务与 `geoserver_data` volume。
- `heritage-cbr/start.sh`：删除"生成语义向量"步骤与 geoserver 拉起；文案改"轻量 MVP"；修正步骤编号（docker 3 步、dev 3 步）。

### 删除
- `heritage-cbr/db/generate_embeddings.py`（未接线 BGE 向量脚本）。

### 验证
- 四份 Python 模块 `py_compile` 通过；离线两阶段检索测试通过：跨类型候选（历史街区）在阶段一被出局，同类型候选按 attr/semantic/heritage 正确排序，且 Semantic/Heritage 维度已真实生效（此前恒为 0）。
- 现有 `api/test_bridge.py` 的空间/遗产单测在默认 σ=5000 下保持兼容。

## 三、MVP 边界与远期增强引入阈值

### 当前 MVP 边界（已收敛）
- 存储：普通 PostgreSQL，几何以 JSONB 存 GeoJSON，无 PostGIS/pgvector。
- 检索：全遍历 + 内存混合相似度 + 分类型两阶段候选生成；案例规模 50–500 量级，毫秒级，无需任何索引/向量库。
- 相似度：属性(0.30) + 语义挑战 Jaccard(0.30) + 空间(0.15) + 遗产(0.25)，均可在 `similarity_config.py` 调参。
- 展示：Streamlit + Folium；无 GeoServer/QGIS/CBRkit/LLM。

### 远期增强（设明确引入阈值，避免早产设计）
| 增强组件 | 引入触发条件 | 前置工作 |
|----------|--------------|----------|
| PostGIS | 需事务化/复杂空间查询（缓冲区分析、空间连接）且案例 > 数千 | 几何列由 JSONB 迁 GEOGRAPHY(POLYGON,4326) |
| pgvector + BGE 嵌入 | 确有语义检索需求，且已用 LLM/人工把"挑战"抽取为标准化标签 | 先建标签体系，再编码，否则原始中文直接 embedding 无语义意义 |
| GeoServer / QGIS 插件 | 需对接既有规划院 CIM 工作台 | 单独 ROI 评估后再做 |
| CBRkit | 手写相似度调参成本显著上升时 | 基于真实版本写最小可运行示例并实测，不照抄伪代码 |
| LLM | 先做"结果自然语言润色"与"案例抽取辅助（须人审）"；"对话式追问改权重"作为高优先级 UX；Function Calling 翻译后置 | 先固化确定性表单/规则引擎跑通主链路 |
| C×W / 数字地租 | 给出明确公式、输入字段、校准样本后 | 文档 P1 整改（见建议 4） |

## 四、遗留项（需用户/文档侧补充，不在本次代码范围）
1. **P1 文档整改**：把"数字地租""C×W 评估""New_Ratio"补成可执行公式 + 输入字段 + 标定样本，否则 Retain 阶段的 quality_score、`W<1` 告警、`policy_stale` 衰减无法执行。
2. **P1 文档整改**：补 `quality_score` 具体算法（设计文档 §10.9 仅列字段无算法），支撑阶段一类型分桶外的案例质量准入。
3. **数据侧**：积累 30–50 个真实案例，对权重做消融实验，替代当前 `similarity_config.py` 中的经验值。
