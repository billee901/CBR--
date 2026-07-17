---
name: heritage-cbr MVP收敛整改
overview: 在 heritage-cbr/ 代码库中执行 MVP 收敛：(1) 重构相似度函数为可配置 + 分类型两阶段检索，修复空间维度在跨域稀疏案例库下退化为 0、查询侧 semantic/heritage 维度恒为 0 的 bug；(2) 删除未接线的 PostGIS / GeoServer / CBRkit / pgvector / BGE 依赖；(3) 落地一份书面「整改 Plan」文档，把审计建议逐条映射为整改项。
todos:
  - id: create-similarity-config
    content: 新建 api/similarity_config.py 集中管理权重、σ、类型群组与两阶段阈值
    status: completed
  - id: refactor-engine-bridge
    content: 重构 cbr_engine.py 与 cbr_gis_bridge.py 实现可配置相似度与分类型两阶段检索，修正不实 docstring
    status: completed
    dependencies:
      - create-similarity-config
  - id: fix-main-retrieval
    content: 修复 main.py 查询侧字段缺失并接入两阶段检索，去除 CBRkit 不实声明
    status: completed
    dependencies:
      - create-similarity-config
      - refactor-engine-bridge
  - id: remove-unused-deps
    content: 裁剪未接线依赖：Dockerfile 改 postgres、删 pgvector/GeoServer/向量脚本与多余 requirements
    status: completed
  - id: write-remediation-plan
    content: 在工作区根目录产出整改Plan.md，映射审查建议到整改项与影响文件并界定 MVP 边界
    status: completed
    dependencies:
      - create-similarity-config
      - refactor-engine-bridge
      - fix-main-retrieval
      - remove-unused-deps
---

## 用户需求

针对《CBR + GIS 智慧城市规划辅助决策系统》设计审查中暴露的"文档写得太满、与代码严重背离、空间相似度在跨城案例库下失效、早产引入重型组件"等问题，在 heritage-cbr/ 代码库中落实 MVP 收敛整改，并产出一份书面整改 Plan。

## 核心整改内容

- 相似度函数可配置化：集中管理各维度权重、子函数权重、高斯衰减 σ、类型群组映射、两阶段阈值，删除硬编码。
- 分类型两阶段检索：阶段一按遗产类型精确匹配（或同类型群组）预筛选 + geopy 空间粗筛，阶段二对桶内候选计算可配置混合相似度；空间维度改用相对尺度衰减并下调权重，避免跨域案例恒为 0 而遮蔽真正起区分作用的类型/语义维度。修复 main.py 查询侧 main_challenges/core_strategies 恒为空导致 Semantic/Heritage 维度失效的 bug。
- 删除未接线重型依赖：GeoServer 服务、PostGIS/pgvector、CBRkit、GeoPandas、pyproj、sentence-transformers、generate_embeddings.py，统一为"普通 PostgreSQL + JSONB 几何 + Shapely/geopy"的轻量路线。
- 书面整改 Plan：逐条映射审查建议 → 整改项 → 影响文件 → 状态，并附 MVP 边界与远期增强清单（引入阈值）。

## 约束

保持 JSONB 几何 + Shapely/geopy 的无 PostGIS 实现；不引入任何新重型组件；收敛后系统在普通 PostgreSQL + Streamlit/Folium 下跑通主链路；不改动 web/ 前端与审查无关逻辑。

## 技术栈与选型

- 语言/框架：Python + FastAPI + asyncpg（保持不变），几何用 Shapely + geopy（已实际使用，保留）。
- 存储：普通 PostgreSQL（改为 postgres:15 镜像），几何以 JSONB 存 GeoJSON，放弃 PostGIS/pgvector。
- 前端：Streamlit + Folium（保持不变，不在本次范围）。
- 舍弃：CBRkit、GeoServer、GeoPandas、pyproj、sentence-transformers、pgvector（均为未接线或早产依赖）。

## 实现方案

### 总体策略

以"最小可跑通的轻量 MVP"为目标，把先前审查中的真问题（相似度失效、文档代码背离、重型组件早产）落到具体代码改动，不新增任何架构复杂度。相似度计算从硬编码常量改为配置驱动，检索从"全量混合计算"改为"分类型两阶段"，依赖从 docker-compose/requirements/SQL 三层同步裁剪。

### 关键技术决策

1. 配置驱动相似度：新增 `api/similarity_config.py` 以单一来源定义维度权重（attr/semantic/spatial/heritage）、空间子权重（dist/polygon/buffer）、高斯 σ、类型群组映射（工业遗产/历史街区/古建群/传统民居）、两阶段阈值（类型精确匹配优先、空间粗筛半径）。理由：便于后续用真实案例做消融定权，符合审查建议"权重可实验、可配置"。
2. 分类型两阶段检索：

- 阶段一（候选生成）：heritage_type 精确匹配或落入同类型群组；叠加 geopy 距离粗筛（max_distance_km）。跨类型且不属同群组者直接出局，杜绝"类型不同但空间相近"的噪声候选进入精排。
- 阶段二（精排）：桶内候选按可配置混合相似度排序；空间维度改用相对尺度衰减（按案例库中位质心间距归一化 σ），使其对跨城候选给出"低但连续"的区分度而非阶跃为 0，同时将 spatial 权重由 0.30 下调至约 0.15，让类型/语义维度主导。

3. 修复查询侧字段缺失 bug：在 `CaseQuery` 增加可选 `main_challenges`/`core_strategies`，透传至 query_dict，使 Semantic（挑战 Jaccard）与 Heritage（策略/返还比例）维度真实生效，而非恒为 0。
4. 依赖裁剪：docker-compose 删 geoserver 服务与 volume；db/Dockerfile 改 postgres:15 并删 pgvector 编译；01_schema.sql 删 vector 扩展、text_embedding 列、ivfflat 索引；删 generate_embeddings.py；requirements.txt 删 cbrkit/geopandas/pyproj/sentence-transformers；start.sh 删"生成语义向量"步骤与 geoserver 拉起，文案改"轻量 MVP"并修正步骤编号；cbr_engine.py/cbr_gis_bridge.py docstring 去除 CBRkit/PostGIS 不实声明。

### 性能与可靠性

- 案例库规模 50–500 量级，全遍历精算为毫秒级，无需任何向量库/空间索引；两阶段仅在前置布尔过滤上减少精算集合，复杂度仍为 O(n)，无回归风险。
- 空间相似度 σ 以案例库中位间距归一化，避免硬编码 5km 在 50km 粗筛下退化为阶跃；该参数纳入 config 便于校准。
- 删除 pgvector 编译与 GeoServer 后，镜像构建更轻、启动更快、依赖攻击面更小。

## 实现注意事项

- 保持 `cbr_gis_bridge.py` 中 Shapely/geopy 函数签名稳定，仅让 σ 从配置读取，并更新 docstring。
- `api/test_bridge.py` 现有 `gis_spatial_similarity` 单测应仍通过（σ 默认维持兼容）；若调整默认 σ，同步更新测试断言。
- 01_schema.sql 仅删除 pgvector 相关三处，保留 JSONB 几何列、属性索引、updated_at 触发器。
- 收敛后整体应可在"普通 PostgreSQL + FastAPI + Streamlit/Folium"下跑通主链路，与文档远期增强（PostGIS/GeoServer/CBRkit/LLM/pgvector）解耦。

## 架构设计

收敛后模块关系（单一轻量进程 + 普通 PostgreSQL）：

- API 层（FastAPI main.py）：接收查询 → 阶段一候选生成（类型+空间粗筛）→ 调用 cbr_engine 阶段二精排 → 返回 Top-K + 相似度分解。
- 引擎层（cbr_engine.py + cbr_gis_bridge.py + similarity_config.py）：纯函数式相似度与两阶段检索，无外部 GIS/向量服务依赖。
- 数据层（PostgreSQL + JSONB 几何）：仅存案例属性与 GeoJSON，无 PostGIS/pgvector。
- 展示层（Streamlit + Folium）：不变。

```mermaid
flowchart TD
    A[FastAPI /retrieve] --> B[阶段一: 类型匹配+geopy空间粗筛]
    B --> C[桶内候选]
    C --> D[cbr_engine 阶段二精排]
    D --> E[similarity_config 权重]
    D --> F[cbr_gis_bridge 空间算子]
    D --> G[Top-K + 相似度分解]
    H[(PostgreSQL JSONB)] --> B
    H --> A
```

## 目录结构与文件清单

```
heritage-cbr/
├── api/
│   ├── similarity_config.py   # [NEW] 相似度与两阶段检索的单一配置源（权重/σ/类型群组/阈值）
│   ├── cbr_engine.py          # [MODIFY] 读取 config 计算混合相似度；实现分类型两阶段检索；修 docstring
│   ├── cbr_gis_bridge.py      # [MODIFY] σ 由 config 注入；去除 CBRkit 不实声明
│   ├── main.py                # [MODIFY] CaseQuery 增加 main_challenges/core_strategies 可选字段并透传；接入两阶段；修 docstring
│   ├── test_bridge.py         # [MODIFY-可选] 同步默认 σ 调整
│   └── requirements.txt       # [MODIFY] 删 cbrkit/geopandas/pyproj/sentence-transformers
├── db/
│   ├── init/01_schema.sql      # [MODIFY] 删 vector 扩展、text_embedding 列、ivfflat 索引
│   └── Dockerfile              # [MODIFY] postgis/postgis:15-3.4 → postgres:15；删 pgvector 编译
│   └── generate_embeddings.py  # [DELETE] 未接线，整体删除
├── docker/
│   └── docker-compose.yml      # [MODIFY] 删 geoserver 服务与 geoserver_data volume
├── start.sh                    # [MODIFY] 删"生成语义向量"步骤、去 geoserver、文案改"轻量 MVP"、修正步骤编号
└── 整改Plan.md                 # [NEW] 工作区根目录：审查建议→整改项→影响文件→状态 + MVP边界/远期增强
```

## 关键代码结构（示意）

```python
# api/similarity_config.py
DIM_WEIGHTS = {"attr": 0.30, "semantic": 0.30, "spatial": 0.15, "heritage": 0.25}
SPATIAL_SUB = {"dist": 0.4, "polygon": 0.35, "buffer": 0.25}
SPATIAL_SIGMA_M = 5000            # 可由案例库中位间距归一化覆盖
TYPE_GROUPS = {                    # 同群组可互检，跨群组出局
    "工业遗产": ["工业遗产"],
    "历史街区": ["历史街区", "传统民居"],
    "古建筑群": ["古建筑群"],
}
STAGE1_MAX_DIST_KM = 50.0

# api/cbr_engine.py
def retrieve_two_stage(query: dict, candidates: list, top_k: int = 5) -> list:
    """阶段一类型/空间粗筛 → 阶段二可配置混合相似度精排"""
```