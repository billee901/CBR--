# Graph Report - .  (2026-07-17)

## Corpus Check
- cluster-only mode — file stats not available

## Summary
- 1161 nodes · 2078 edges · 53 communities (41 shown, 12 thin omitted)
- Extraction: 82% EXTRACTED · 18% INFERRED · 0% AMBIGUOUS · INFERRED: 379 edges (avg confidence: 0.6)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `7f8379c4`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Community 0
- Community 1
- Community 2
- Community 3
- Community 4
- Community 5
- Community 6
- Community 7
- Community 8
- Community 9
- Community 10
- Community 11
- Community 12
- Community 13
- Community 14
- Community 15
- Community 16
- Community 17
- Community 18
- Community 19
- Community 20
- Community 21
- Community 22
- Community 23
- Community 24
- Community 25
- Community 26
- Community 27
- Community 28
- Community 29
- Community 30
- Community 31
- Community 32
- Community 33
- Community 34
- Community 35
- Community 36
- Community 37
- Community 38
- Community 39
- Community 40
- Community 41
- Community 42

## God Nodes (most connected - your core abstractions)
1. `HeritageColdStartManager` - 41 edges
2. `RevisionEngine` - 39 edges
3. `AdaptationMapper` - 38 edges
4. `AdaptedSuggestion` - 34 edges
5. `AdaptationStrategy` - 32 edges
6. `AdoptionTracker` - 30 edges
7. `SubItemRetriever` - 30 edges
8. `AdoptionAction` - 27 edges
9. `AdoptionSource` - 27 edges
10. `SubItemQuery` - 24 edges

## Surprising Connections (you probably didn't know these)
- `AdaptRequest` --uses--> `AdaptationStrategy`  [INFERRED]
  heritage-cbr/api/main.py → heritage-cbr.bak.20260713-1110/api/core/adaptation_mapper.py
- `AdoptionRecordRequest` --uses--> `AdaptationStrategy`  [INFERRED]
  heritage-cbr/api/main.py → heritage-cbr.bak.20260713-1110/api/core/adaptation_mapper.py
- `CaseQuery` --uses--> `AdaptationStrategy`  [INFERRED]
  heritage-cbr/api/main.py → heritage-cbr.bak.20260713-1110/api/core/adaptation_mapper.py
- `ColdStartRequest` --uses--> `AdaptationStrategy`  [INFERRED]
  heritage-cbr/api/main.py → heritage-cbr.bak.20260713-1110/api/core/adaptation_mapper.py
- `ReviseRequest` --uses--> `AdaptationStrategy`  [INFERRED]
  heritage-cbr/api/main.py → heritage-cbr.bak.20260713-1110/api/core/adaptation_mapper.py

## Import Cycles
- None detected.

## Communities (53 total, 12 thin omitted)

### Community 0 - "Community 0"
Cohesion: 0.05
Nodes (98): AdaptRequest, AdoptionRecordRequest, CaseQuery, ColdStartRequest, BaseModel, ReviseRequest, SubItemCreateRequest, SubItemQueryRequest (+90 more)

### Community 1 - "Community 1"
Cohesion: 0.05
Nodes (41): AdoptionAction, AdoptionEvent, AdoptionSource, AdoptionTracker, Any, Enum, str, 人工采纳追踪模块（Tier 2 #3）  解决的问题：   cases.adoption_rate 原本是人工写死的静态值，无法反映真实使用情况。   本模块记 (+33 more)

### Community 2 - "Community 2"
Cohesion: 0.06
Nodes (40): AuditEntry, AuditEventType, AuditLogger, Any, datetime, Enum, 链式哈希审计日志器（asyncpg 适配版，移植自五层架构 audit/audit_logger.py）  设计要点：   - 每条审计记录的 entry_ha, 绑定 asyncpg 连接（延迟绑定模式，适合在 FastAPI 端点内部创建）。 (+32 more)

### Community 3 - "Community 3"
Cohesion: 0.05
Nodes (41): AdoptionAction, AdoptionEvent, AdoptionSource, AdoptionTracker, Any, Enum, str, 人工采纳追踪模块（Tier 2 #3）  解决的问题：   cases.adoption_rate 原本是人工写死的静态值，无法反映真实使用情况。   本模块记 (+33 more)

### Community 4 - "Community 4"
Cohesion: 0.06
Nodes (38): AuditEntry, AuditEventType, AuditLogger, Any, datetime, Enum, 链式哈希审计日志器（asyncpg 适配版，移植自五层架构 audit/audit_logger.py）  设计要点：   - 每条审计记录的 entry_ha, 绑定 asyncpg 连接（延迟绑定模式，适合在 FastAPI 端点内部创建）。 (+30 more)

### Community 5 - "Community 5"
Cohesion: 0.06
Nodes (38): AuditEntry, AuditEventType, AuditLogger, Any, datetime, Enum, 链式哈希审计日志器（asyncpg 适配版，移植自五层架构 audit/audit_logger.py）  设计要点：   - 每条审计记录的 entry_ha, 绑定 asyncpg 连接（延迟绑定模式，适合在 FastAPI 端点内部创建）。 (+30 more)

### Community 6 - "Community 6"
Cohesion: 0.06
Nodes (38): AuditEntry, AuditEventType, AuditLogger, Any, datetime, Enum, 链式哈希审计日志器（asyncpg 适配版，移植自五层架构 audit/audit_logger.py）  设计要点：   - 每条审计记录的 entry_ha, 绑定 asyncpg 连接（延迟绑定模式，适合在 FastAPI 端点内部创建）。 (+30 more)

### Community 7 - "Community 7"
Cohesion: 0.06
Nodes (35): attr_similarity(), compute_total_similarity(), _effective_sigma(), _get_freshness_model(), heritage_similarity_wrapper(), CBR 相似度引擎（轻量 MVP 版，无外部 GIS / 向量服务依赖）。  仅依赖 cbr_gis_bridge（Shapely / geopy）做空间算子；, 分类型两阶段检索。      阶段一（候选生成）：类型(群组)匹配 + geopy 空间粗筛(max_distance_km)，         跨群组且不属同, 属性相似度：遗产类型相等 +0.5，保护等级相等 +0.5。 (+27 more)

### Community 8 - "Community 8"
Cohesion: 0.06
Nodes (35): attr_similarity(), compute_total_similarity(), _effective_sigma(), _get_freshness_model(), heritage_similarity_wrapper(), CBR 相似度引擎（轻量 MVP 版，无外部 GIS / 向量服务依赖）。  仅依赖 cbr_gis_bridge（Shapely / geopy）做空间算子；, 分类型两阶段检索。      阶段一（候选生成）：类型(群组)匹配 + geopy 空间粗筛(max_distance_km)，         跨群组且不属同, 属性相似度：遗产类型相等 +0.5，保护等级相等 +0.5。 (+27 more)

### Community 9 - "Community 9"
Cohesion: 0.06
Nodes (35): attr_similarity(), compute_total_similarity(), _effective_sigma(), _get_freshness_model(), heritage_similarity_wrapper(), CBR 相似度引擎（轻量 MVP 版，无外部 GIS / 向量服务依赖）。  仅依赖 cbr_gis_bridge（Shapely / geopy）做空间算子；, 分类型两阶段检索。      阶段一（候选生成）：类型(群组)匹配 + geopy 空间粗筛(max_distance_km)，         跨群组且不属同, 属性相似度：遗产类型相等 +0.5，保护等级相等 +0.5。 (+27 more)

### Community 10 - "Community 10"
Cohesion: 0.06
Nodes (35): attr_similarity(), compute_total_similarity(), _effective_sigma(), _get_freshness_model(), heritage_similarity_wrapper(), CBR 相似度引擎（轻量 MVP 版，无外部 GIS / 向量服务依赖）。  仅依赖 cbr_gis_bridge（Shapely / geopy）做空间算子；, 分类型两阶段检索。      阶段一（候选生成）：类型(群组)匹配 + geopy 空间粗筛(max_distance_km)，         跨群组且不属同, 属性相似度：遗产类型相等 +0.5，保护等级相等 +0.5。 (+27 more)

### Community 11 - "Community 11"
Cohesion: 0.06
Nodes (35): attr_similarity(), compute_total_similarity(), _effective_sigma(), _get_freshness_model(), heritage_similarity_wrapper(), CBR 相似度引擎（轻量 MVP 版，无外部 GIS / 向量服务依赖）。  仅依赖 cbr_gis_bridge（Shapely / geopy）做空间算子；, 分类型两阶段检索。      阶段一（候选生成）：类型(群组)匹配 + geopy 空间粗筛(max_distance_km)，         跨群组且不属同, 属性相似度：遗产类型相等 +0.5，保护等级相等 +0.5。 (+27 more)

### Community 12 - "Community 12"
Cohesion: 0.07
Nodes (31): attr_similarity(), compute_total_similarity(), _effective_sigma(), heritage_similarity_wrapper(), CBR 相似度引擎（轻量 MVP 版，无外部 GIS / 向量服务依赖）。  仅依赖 cbr_gis_bridge（Shapely / geopy）做空间算子；, 属性相似度：遗产类型相等 +0.5，保护等级相等 +0.5。, 语义相似度：主挑战列表 Jaccard（MVP 阶段用关键词集合近似）。, 文物保护专属相似度：活化利用策略 + 社区返还比例接近度。 (+23 more)

### Community 13 - "Community 13"
Cohesion: 0.09
Nodes (21): AdaptationMapper, AdaptationRule, AdaptationStrategy, AdaptedSuggestion, Any, Enum, 核心层 — Reuse 阶段：参数比例改编器（移植自五层架构 core/adaptation_mapper.py）  CBR Reuse 阶段不是简单复制历史审, 对匹配案例的审批意见进行改编。          Args:             new_case: 新申报案例             matched_c (+13 more)

### Community 14 - "Community 14"
Cohesion: 0.08
Nodes (24): AdaptationMapper, AdaptationRule, AdaptationStrategy, AdaptedSuggestion, Any, Enum, 核心层 — Reuse 阶段：参数比例改编器（移植自五层架构 core/adaptation_mapper.py）  CBR Reuse 阶段不是简单复制历史审, 对匹配案例的审批意见进行改编。          Args:             new_case: 新申报案例             matched_c (+16 more)

### Community 15 - "Community 15"
Cohesion: 0.09
Nodes (21): AdaptationMapper, AdaptationRule, AdaptationStrategy, AdaptedSuggestion, Any, Enum, 核心层 — Reuse 阶段：参数比例改编器（移植自五层架构 core/adaptation_mapper.py）  CBR Reuse 阶段不是简单复制历史审, 对匹配案例的审批意见进行改编。          Args:             new_case: 新申报案例             matched_c (+13 more)

### Community 16 - "Community 16"
Cohesion: 0.12
Nodes (15): ColdStartManager, CoverageAssessment, get_migration_weight(), HeritageColdStartManager, Any, Enum, 策略层 — 冷启动管理（移植自五层架构 strategy/cold_start.py）  针对案例库规模/类型覆盖度，自动判断系统当前所处阶段：   RULES, 子类必须重写：执行 SQL 并返回行列表。 (+7 more)

### Community 17 - "Community 17"
Cohesion: 0.12
Nodes (15): ColdStartManager, CoverageAssessment, get_migration_weight(), HeritageColdStartManager, Any, Enum, 策略层 — 冷启动管理（移植自五层架构 strategy/cold_start.py）  针对案例库规模/类型覆盖度，自动判断系统当前所处阶段：   RULES, 子类必须重写：执行 SQL 并返回行列表。 (+7 more)

### Community 18 - "Community 18"
Cohesion: 0.12
Nodes (15): ColdStartManager, CoverageAssessment, get_migration_weight(), HeritageColdStartManager, Any, Enum, 策略层 — 冷启动管理（移植自五层架构 strategy/cold_start.py）  针对案例库规模/类型覆盖度，自动判断系统当前所处阶段：   RULES, 子类必须重写：执行 SQL 并返回行列表。 (+7 more)

### Community 19 - "Community 19"
Cohesion: 0.12
Nodes (15): ColdStartManager, CoverageAssessment, get_migration_weight(), HeritageColdStartManager, Any, Enum, 策略层 — 冷启动管理（移植自五层架构 strategy/cold_start.py）  针对案例库规模/类型覆盖度，自动判断系统当前所处阶段：   RULES, 子类必须重写：执行 SQL 并返回行列表。 (+7 more)

### Community 20 - "Community 20"
Cohesion: 0.11
Nodes (13): ColdStartManager, CoverageAssessment, get_migration_weight(), Any, Enum, 策略层 — 冷启动管理（移植自五层架构 strategy/cold_start.py）  针对案例库规模/类型覆盖度，自动判断系统当前所处阶段：   RULES, 子类必须重写：执行 SQL 并返回行列表。, 对 new_case 做覆盖度评估，返回 CoverageAssessment。 (+5 more)

### Community 21 - "Community 21"
Cohesion: 0.20
Nodes (9): Any, Enum, 核心层 — Revise 阶段：规则验证与自动修正引擎（移植自五层架构 core/revision_engine.py）  CBR Revise 阶段对 Reu, 多参数组合约束：超高层 + 高密度 + 退线收紧 = 需专家评估。, 改编规则引擎。      Parameters     ----------     regulatory_checker : Optional[Any], 对 Reuse 阶段产出的改编建议逐条做规则校验。, RevisionEngine, RevisionResult (+1 more)

### Community 22 - "Community 22"
Cohesion: 0.19
Nodes (10): AdaptationMapper, AdaptationRule, AdaptationStrategy, AdaptedSuggestion, Any, Enum, 核心层 — Reuse 阶段：参数比例改编器（移植自五层架构 core/adaptation_mapper.py）  CBR Reuse 阶段不是简单复制历史审, 对匹配案例的审批意见进行改编。          Args:             new_case: 新申报案例             matched_c (+2 more)

### Community 23 - "Community 23"
Cohesion: 0.20
Nodes (9): Any, Enum, 核心层 — Revise 阶段：规则验证与自动修正引擎（移植自五层架构 core/revision_engine.py）  CBR Revise 阶段对 Reu, 多参数组合约束：超高层 + 高密度 + 退线收紧 = 需专家评估。, 改编规则引擎。      Parameters     ----------     regulatory_checker : Optional[Any], 对 Reuse 阶段产出的改编建议逐条做规则校验。, RevisionEngine, RevisionResult (+1 more)

### Community 24 - "Community 24"
Cohesion: 0.17
Nodes (7): Any, Enum, 核心层 — Revise 阶段：规则验证与自动修正引擎（移植自五层架构 core/revision_engine.py）  CBR Revise 阶段对 Reu, 多参数组合约束：超高层 + 高密度 + 退线收紧 = 需专家评估。, 对 Reuse 阶段产出的改编建议逐条做规则校验。, RevisionResult, RevisionType

### Community 25 - "Community 25"
Cohesion: 0.28
Nodes (3): classFactory(), HeritageCBRPlugin, 第四层：桌面端 — QGIS Python 插件  规划师在 QGIS 中选中一块保护范围区域， 右键点击"CBR 检索相似案例"，插件调用 CBR API，

### Community 26 - "Community 26"
Cohesion: 0.28
Nodes (3): classFactory(), HeritageCBRPlugin, 第四层：桌面端 — QGIS Python 插件  规划师在 QGIS 中选中一块保护范围区域， 右键点击"CBR 检索相似案例"，插件调用 CBR API，

### Community 27 - "Community 27"
Cohesion: 0.28
Nodes (3): classFactory(), HeritageCBRPlugin, 第四层：桌面端 — QGIS Python 插件  规划师在 QGIS 中选中一块保护范围区域， 右键点击"CBR 检索相似案例"，插件调用 CBR API，

### Community 28 - "Community 28"
Cohesion: 0.28
Nodes (3): classFactory(), HeritageCBRPlugin, 第四层：桌面端 — QGIS Python 插件  规划师在 QGIS 中选中一块保护范围区域， 右键点击"CBR 检索相似案例"，插件调用 CBR API，

### Community 29 - "Community 29"
Cohesion: 0.28
Nodes (3): classFactory(), HeritageCBRPlugin, 第四层：桌面端 — QGIS Python 插件  规划师在 QGIS 中选中一块保护范围区域， 右键点击"CBR 检索相似案例"，插件调用 CBR API，

### Community 30 - "Community 30"
Cohesion: 0.28
Nodes (3): classFactory(), HeritageCBRPlugin, 第四层：桌面端 — QGIS Python 插件  规划师在 QGIS 中选中一块保护范围区域， 右键点击"CBR 检索相似案例"，插件调用 CBR API，

## Knowledge Gaps
- **6 isolated node(s):** `start.sh script`, `start.sh script`, `start.sh script`, `start.sh script`, `start.sh script` (+1 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **12 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `HeritageColdStartManager` connect `Community 0` to `Community 20`?**
  _High betweenness centrality (0.186) - this node is a cross-community bridge._
- **Why does `audit_verify()` connect `Community 2` to `Community 0`?**
  _High betweenness centrality (0.131) - this node is a cross-community bridge._
- **Are the 31 inferred relationships involving `HeritageColdStartManager` (e.g. with `AdaptRequest` and `AdoptionRecordRequest`) actually correct?**
  _`HeritageColdStartManager` has 31 INFERRED edges - model-reasoned connections that need verification._
- **Are the 30 inferred relationships involving `RevisionEngine` (e.g. with `AdaptRequest` and `AdoptionRecordRequest`) actually correct?**
  _`RevisionEngine` has 30 INFERRED edges - model-reasoned connections that need verification._
- **Are the 30 inferred relationships involving `AdaptationMapper` (e.g. with `AdaptRequest` and `AdoptionRecordRequest`) actually correct?**
  _`AdaptationMapper` has 30 INFERRED edges - model-reasoned connections that need verification._
- **Are the 30 inferred relationships involving `AdaptedSuggestion` (e.g. with `AdaptRequest` and `AdoptionRecordRequest`) actually correct?**
  _`AdaptedSuggestion` has 30 INFERRED edges - model-reasoned connections that need verification._
- **Are the 30 inferred relationships involving `AdaptationStrategy` (e.g. with `AdaptRequest` and `AdoptionRecordRequest`) actually correct?**
  _`AdaptationStrategy` has 30 INFERRED edges - model-reasoned connections that need verification._