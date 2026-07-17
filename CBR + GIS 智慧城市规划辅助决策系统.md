CBR + GIS 智慧城市规划辅助决策系统
详细系统设计文档（V1.9）—— 以城市文物保护为主要案例内容
更新说明：根据您的要求，本系统将重点围绕“城市文物保护”构建案例库与推理逻辑。系统将文物保护与智慧城市规划深度融合，强调“数实耦合”背景下如何通过数字技术实现文物活化利用、保护与城市更新协调发展，同时融入数字地租、人本思想等理念。

---

## V1.8 修订：MVP 收敛与文档对齐（权威说明）

> 本系统在 V1.6 之后已按《整改 Plan —— MVP 收敛》完成代码整改，从"PostGIS + pgvector + GeoServer + QGIS + CBRkit + LLM 主链路"的重度架构，收敛为"普通 PostgreSQL + JSONB 几何 + Shapely/geopy + Streamlit/Folium"的轻量 MVP。本文档 V1.0–V1.6 中多处描述与当前代码（`heritage-cbr/`）已背离。本节为**权威对齐说明**，正文相关章节均标注 [MVP]（当前已实现）或 [远期]（已裁剪 / 待引入）。如本节与正文数值冲突，以本节为准。

### V1.8.1 架构收敛对照

| 维度 | 文档原描述（V1.0–V1.6） | 代码现状（V1.8 / heritage-cbr） | 处置 |
|------|------------------------|-------------------------------|------|
| 存储引擎 | PostgreSQL + PostGIS + pgvector；几何用 GEOGRAPHY，语义用 vector(1024) | 普通 PostgreSQL；几何以 JSONB 存 GeoJSON；中心用 center_lon/center_lat 双精度列 | 已裁剪 PostGIS / pgvector |
| CBR 引擎 | CBRkit（`sim.custom` 注册相似度） | 手写可配置相似度（`cbr_engine.retrieve_two_stage`） | 已移除 cbrkit |
| 语义相似度 | BGE / E5 文本嵌入 + 余弦 | 主挑战列表 Jaccard（无嵌入） | 已裁剪 embedding，列为远期增强 |
| 空间算子 | PostGIS ST_DWithin（粗筛）+ Shapely（精算） | 全程 Shapely / geopy；中心距离用 geopy，粗筛用 geopy 50km | 一致（算子层），去 PostGIS |
| 展示层 | Streamlit + Folium + GeoServer + QGIS 插件 | Streamlit + Folium | 已裁剪 GeoServer；QGIS 插件降为可选增强 |
| LLM | 核心：NL→查询、embedding、方案生成、解释、抽取 | 已移出 MVP 主链路 | 列为远期 UX，先于 Function Calling |

### V1.8.2 关键参数更正（权威值）

维度权重（覆盖 §1.2、§6.3.1 原值；原 spatial=0.30 已下调）：

- `attr` = 0.30 ｜ `semantic` = 0.30 ｜ `spatial` = 0.15 ｜ `heritage` = 0.25（求和为 1，定义在 `api/similarity_config.py` 的 `DIM_WEIGHTS`）

空间子权重（覆盖 §6.3.1(4) 原 0.5 / 0.3 / 0.2，定义在 `SPATIAL_SUB_WEIGHTS`）：

- 距离衰减 0.40 ｜ 多边形交并比 0.35 ｜ 缓冲区交并比 0.25
- 高斯衰减 σ 默认 5000m；`SPATIAL_SIGMA_MODE="auto"` 时按案例库中位质心间距归一化，避免跨域候选阶跃为 0

检索算法（覆盖 §6.3.1(3) 原 CBRkit 描述，定义在 `cbr_engine.retrieve_two_stage`）：

- 阶段一（候选生成）：类型群组匹配（`TYPE_GROUPS`）+ geopy 空间粗筛（≤50km）；跨群组且无同组关系者直接出局
- 阶段二（精排）：桶内按可配置混合相似度排序，返回 Top-K 及 `similarity_breakdown`（四维度分解）；可选乘 freshness 系数

四维度算法（覆盖 §1.3 / §6.3.1(4) 原 embedding 描述）：

- `attr`：遗产类型相等 +0.5、保护等级相等 +0.5（当前无数值特征）
- `semantic`：主挑战列表 Jaccard
- `spatial`：geopy 距离高斯衰减 + Shapely Polygon Jaccard + 缓冲区交并比
- `heritage`：活化利用策略 Jaccard + 社区返还比例接近度

### V1.8.3 MVP 边界（权威）

- 存储：普通 PostgreSQL，几何以 JSONB 存 GeoJSON，无 PostGIS / pgvector
- 检索：全遍历 + 内存混合相似度 + 分类型两阶段候选生成；案例规模 50–500，毫秒级，无需任何索引 / 向量库
- 相似度：四维度权重均可在 `similarity_config.py` 调参；语义用 Jaccard，不引嵌入模型
- 展示：Streamlit + Folium；无 GeoServer / QGIS / CBRkit / LLM
- 明确不含：PostGIS、pgvector、GeoServer、QGIS 插件、CBRkit、LLM 主链路

远期增强引入阈值见《整改 Plan》§三（PostGIS / pgvector+BGE / GeoServer-QGIS / CBRkit / LLM / C×W 各有明确触发条件，避免早产设计）。

### V1.8.4 代码已具备、文档原未描述的能力（Tier 1 / Tier 2）

代码除检索外，已实现一批原文档未覆盖的工程能力，正式专章见 **§14 Tier 1 / Tier 2 工程能力详解**：

- 冷启动判定（`strategy/cold_start` + `HeritageColdStartManager`）：覆盖度不足时自动降级检索模式
- 案例新鲜度衰减（`strategy/case_freshness`，`ENABLE_FRESHNESS_DECAY`）：阶段二对候选乘 time × adoption × quality 系数
- 改编器（`ENABLE_ADAPTATION`，`/adapt`）：Reuse 阶段参数比例改编
- 修订校验（`ENABLE_REVISION`，`/revise`）：Revise 阶段规则验证与自动修正
- 审计（`audit/`，链式哈希 + append-only）、权限检查、检索计数、子条目检索（`sub_item_retrieval.py`，`/sub-items/retrieve`）、采纳追踪（`adoption_tracker.py`，`/adoption/record`、`/adoption/stats`）

### V1.8.5 §13 公式落地状态与字段对齐提示

- §13 的 `New_Ratio` / C×W / `quality_score` 三套公式已具备**可执行形式 + 输入字段 + 标定样本**，并已在 V1.9 落成真实模块 `api/adaptation_rules.py`、`api/revise_evaluator.py`、`api/quality_scorer.py`，对外端点见 §13.4，单测见 `api/test_formulas.py`。
- 字段名对齐：`case_json.data_vitality`、`case_json.completion_year`、`case_json.area_m2`、`community_return_ratio` 中，`area_m2`、`community_return_ratio` 已在种子数据 / 模板出现；`data_vitality`、`completion_year` 需在案例模板（§3 / §9）补充或允许为空，否则 `quality_score` 的 `C_freshness` 与 `New_Ratio` 的 `D_hist` 无数据可取。

---

1. 系统概述
系统名称：HeritagePlan CBR（文物智慧规划案例推理系统）
核心目标：以城市文物保护为核心场景，利用CBR技术帮助规划师快速检索相似历史案例，为新文物保护与更新项目提供空间优化、制度设计和技术方案建议，实现“保护优先、活化利用、智慧赋能”的平衡。
核心应用场景：

历史文化街区更新
文物建筑活化利用
文物保护与现代城市功能融合
数字技术在文物监测、展示、权益分配中的应用
文物保护中的“数字地租”与社区收益机制探索

系统特色：

GIS空间分析支持文物点位、保护范围、缓冲区等精准检索
案例聚焦文物保护与智慧城市融合的成功/失败经验
输出结果包含空间规划建议图 + 制度方案 + 风险评估


2. 系统架构（简要）

数据层：文物保护专用案例库 + GIS图层（文物点、保护区划、历史风貌区等）
检索层：混合相似度（属性 + 语义 + 空间）
推理层：案例重用与改编（重点考虑文物保护约束）
可视化层：GIS地图展示历史案例与推荐方案叠加


3. 案例表示模板（专为文物保护优化）
以下是初始案例模板（JSON结构），专为城市文物保护设计：
JSON复制{
  "case_id": "string",                    // 如 "BJ_798_ArtZone_2022"
  "case_name": "string",                  // 如 "北京798艺术区文物活化利用项目"
  "timestamp": "YYYY-MM-DD",
  
  "problem": {
    "city_scale": "超大城市 / 大城市",
    "heritage_type": ["工业遗产", "传统民居", "古建筑群", "历史街区"],
    "protection_level": ["国家级 / 省级 / 市级"],
    "main_challenges": ["数组", "如建筑老化、功能衰退、商业过度开发、资金不足、居民外迁"],
    "conflicts": ["数组", "如保护与更新冲突、文物与现代功能融合困难"]
  },
  
  "gis_features": {
    "center_wgs84": [longitude, latitude],
    "protection_boundary_geojson": { ... },   // 保护范围Polygon
    "buffer_zone": "number",                  // 缓冲区距离（米）
    "historical_layers": ["历史地图叠加", "风貌建筑分布"],
    "current_landuse": "string",              // 当前用地性质
    "cultural_vitality_score": "number"       // 文化活力评估（0-1）
  },
  
  "solution": {
    "protection_strategy": ["数组", "如微更新、功能植入、数字孪生建模"],
    "wisdom_tech": ["数组", "如物联网监测、AR展示、数字地租机制"],
    "institutional_innovation": ["数组", "如数据地役权、社区参与、收益共享"],
    "spatial_design": ["数组", "如保留历史肌理、植入文化空间"]
  },
  
  "outcome": {
    "metrics": {
      "protection_effectiveness": "number",   // 保护完好率
      "visitor_increase": "number",
      "area_m2": "number",                    // 规模（m²），§13.3 C_data 前提
      "community_return_ratio": "number",     // 社区收益比例（数字地租返还），§13.1 Base_Ratio
      "data_vitality": "number",              // 数据活力指数 D，§13.1 New_Ratio 的 D_hist
      "completion_year": "number",            // 完成年份，§13.3 C_freshness
      "economic_social_balance": "string"
    },
    "success": true/false,
    "key_lessons": "string"                   // 如“避免过度商业化导致文化失真”
  },
  
  "c_w_evaluation": {
    "C_score": "number",                      // 城市基础（文物存量）
    "W_score": "number",                      // 智慧思想（人本+保护优先）
    "overall_effect": "positive / neutral / negative"
  },
  
  "context": {
    "policy_support": "string",               // 如《历史文化名城保护条例》
    "funding_source": "string",
    "stakeholders": ["数组", "政府、社区、开发者"]
  }
}
4. 初始案例模板示例（3个种子案例方向）
以下为可直接填充的初始案例方向，基于常见文物保护场景：
案例1：工业遗产活化

问题：老厂房衰退、与周边现代功能冲突
GIS：厂区边界 + 历史风貌图层
方案：数字孪生 + 文创植入 + 数字地租返还社区
结果：游客增加、社区收益提升

案例2：历史街区微更新

问题：建筑老化、居民外迁、商业化风险
GIS：街区保护范围 + 15分钟生活圈叠加
方案：数据地役权 + AR导览 + 居民参与式设计
结果：文化活力提升但需控制商业密度

案例3：古建筑群智慧监测

问题：结构安全隐患、游客承载压力
GIS：单体建筑点位 + 缓冲区分析
方案：IoT传感器 + 算法预警 + 数字资产化
结果：保护效率提升，游客体验改善


5. 实现的可能性评估
技术可行性：高（90%以上）

GIS与CBR结合已有成熟技术路线（GeoPandas + 向量检索）。
文物保护领域数据相对规范（保护规划图、测绘数据易获取）。
可分阶段实现：先构建案例库 → 混合检索 → GIS可视化。

数据可行性：中高

优势：现有文物保护规划、历史建筑档案、智慧城市试点项目可转化为案例。
挑战：部分敏感数据需脱敏；需建立案例征集机制（规划局、文物局合作）。
解决方案：从公开的“历史文化街区保护规划”“文物活化利用案例”起步，逐步补充。

应用价值：极高

直接服务于“文物保护与城市更新”国家战略。
可与“数字地租”“数实融合”理念结合，实现文物数据资产化与社区收益共享。
符合人本智慧城市理念：让文物保护成果惠及当地居民。

潜在风险与应对：

风险：案例偏差导致错误建议 → 应对：人工审核 + 相似度阈值控制。
风险：GIS数据精度不足 → 应对：支持多源数据融合（CIM + 传统测绘）。
风险：文物保护特殊性（不可逆） → 应对：增加“保护红线”硬约束规则。

实施路线建议：

短期（1-2个月）：构建30-50个高质量文物保护案例库 + 基础检索原型。
中期（3-6个月）：开发GIS可视化界面 + LLM改编功能。
长期：与规划局/文物局合作，建立动态案例更新机制，开发QGIS插件版本。


下一阶段建议：

我可以继续完善更多初始案例（例如5-10个具体模板）。
或者细化检索算法与改编规则的设计细节。
也可以讨论系统与现有智慧城市平台的对接方式（如CIM集成）。

请告诉我您希望重点深化的部分，我将立即继续输出。
这个设计既保持了CBR的核心优势，又紧密围绕城市文物保护主题，并与您之前关注的智慧城市理念（如数字地租、人本规划、数实耦合）高度融合。随时可根据反馈调整。细化检索算法与改编规则的设计细节思考了 33sCBR + GIS 智慧城市规划辅助决策系统
检索算法与改编规则设计细节文档（V1.1）
专题聚焦：城市文物保护

1. 检索算法设计（Retrieval Algorithm）
1.1 总体设计原则

多维度混合检索：属性 + 语义 + 空间 + 文物保护专属约束
分层过滤 + 精排序：先粗筛再精算，提高效率和准确性
可解释性优先：每一步检索都输出“为什么相似”（特征贡献度）
文物保护约束硬编码：保护级别、不可逆风险等必须满足最低阈值

1.2 混合相似度计算公式
$$\text{Total\_Sim} = w_1 \cdot \text{Attr\_Sim} + w_2 \cdot \text{Semantic\_Sim} + w_3 \cdot \text{Spatial\_Sim} + w_4 \cdot \text{Heritage\_Sim}$$
推荐默认权重（可用户/项目调整）：

Attr_Sim（属性）：0.30
Semantic_Sim（语义）：0.30
Spatial_Sim（空间）：0.15（跨城稀疏案例库下已下调，避免遮蔽 attr / semantic / heritage）
Heritage_Sim（文物保护专属）：0.25

> 注：以上为 V1.8 MVP 收敛后的权威权重（定义在 `api/similarity_config.py` 的 `DIM_WEIGHTS`），详见文末 V1.8 修订。旧版 spatial=0.30 已下调至 0.15。

1.3 各维度详细算法
（1）属性相似度（Attr_Sim）

数值特征：人口密度、建筑年代跨度、文化活力评分 → 标准化后使用加权欧氏距离或余弦相似度
类别特征：遗产类型、保护级别、主要挑战 → Jaccard相似度 或 One-Hot编码余弦
文物保护专属特征：
保护级别匹配度（国家级权重更高）
冲突类型匹配度（商业开发 vs 居住功能等）


（2）语义相似度（Semantic_Sim）

使用文本嵌入模型（推荐BGE或Sentence-Transformers中文模型）
输入字段：problem.main_challenges + problem.conflicts + solution.strategies + outcome.key_lessons
额外加权：文物保护相关关键词（“活化利用”“微更新”“原真性保护”）提升权重

（3）空间相似度（Spatial_Sim）—— GIS核心

位置距离：使用geopy或shapely计算中心点距离，采用高斯衰减函数：$$\text{Dist\_Score} = \exp\left(-\frac{d}{\sigma}\right) \quad (\sigma = 5\text{km 为默认尺度})$$
几何相似度：保护范围Polygon的Jaccard Index（面积重叠率）
图层叠加相似度：
历史风貌区叠加一致性
15分钟生活圈缓冲区重叠率
周边POI（文化设施）密度相似度

缓冲区分析：新项目保护范围与历史案例的缓冲区重叠度

（4）文物保护专属相似度（Heritage_Sim）

保护优先级匹配
活化利用模式匹配（博物馆化、文创、社区共用等）
风险类型匹配（结构安全、商业过度、居民流失等）
政策环境匹配度（是否同属历史文化名城保护体系）

1.4 检索流程（分层）

粗筛（快速过滤）：
保护级别 ≥ 新项目要求
遗产类型部分匹配
空间距离 < 50km（或同城市群）

精算：计算Total_Sim，返回Top-7候选
二次排序：结合用户偏好（例如“更重视活化利用”则提高Heritage_Sim权重）
输出：Top-5案例 + 各维度相似度分解 + 关键差异提示


2. 改编规则设计（Reuse & Revise Rules）
2.1 改编原则

保护优先：任何改编不得降低文物保护标准
最小改动：优先复用高相似部分
可解释：每条改编规则输出“修改理由”
人本导向：确保社区收益与居民参与

2.2 核心改编规则集（分模块）
（1）空间布局改编规则（GIS驱动）

规则1：保护范围缩放
若新项目面积是历史案例的α倍，则按比例缩放缓冲区与节点布局。
规则2：功能植入适配
若新项目位于商圈，则在历史“文创+展示”方案中增加“数字展示+商业微更新”模块。
规则3：数字设施布局
根据新项目GIS数据密度，自动建议边缘计算节点数量和位置（密度匹配历史案例）。

（2）制度与机制改编规则

规则4：数字地租比例调整
Base = 历史案例返还比例
New_Ratio = Base × (新项目数据活力 / 历史数据活力) × 调整系数（0.8-1.2）
规则5：社区参与强度**
若新项目居民密度更高，则提升“公众参与”权重，建议增加“数字协商平台”。
规则6：政策适配
根据当前政策环境（输入参数），修改“数据地役权”合同条款强度。

（3）技术方案改编规则

规则7：监测技术适配
老案例使用IoT → 新项目可升级为“数字孪生+AI预警”。
规则8：展示方式适配
根据新项目游客预测量，调整AR/VR展示规模。

（4）风险修订规则（Revise）

硬约束：若改编后保护风险 > 阈值，自动触发“警示”并建议保守方案。
C×W评估：自动计算新方案的W因子（思想先进性），若W<1则提出改进建议。
人工干预点：高差异特征自动高亮，供规划师最终修订。

2.3 改编流程

提取Top-3最相似案例
按规则逐模块改编，生成3个候选方案
GIS可视化对比（历史 vs 新方案叠加）
输出改编日志（每条修改的理由 + 预期影响）
规划师确认 → 修订 → 保留为新案例


3. 实现可能性与建议

技术成熟度：高。现有GIS库（GeoPandas、Shapely）和向量检索工具可快速支撑。
文物保护适配性：极高。规则设计已嵌入“保护优先”约束，可有效避免过度开发风险。
扩展性：支持后续加入更多维度（如气候适应性、旅游承载力）。
建议：
初期构建50个高质量文物保护案例（可从北京、西安、苏州等历史名城选取）。
建立“案例质量评估标准”（保护效果、数据完整性、创新性）。
与CIM平台或文物GIS数据库对接，实现实时图层调用。



文档总结：
检索算法强调空间+文物保护专属的多维融合，改编规则以保护优先、可解释、最小改动为核心，确保系统既智能又安全。
下一步可选：

提供更多具体规则示例（含伪代码逻辑）
设计案例库构建指南（如何从现有项目转化案例）
细化评价与保留机制

---

## 6. CBR 核心推理逻辑与算法原理（与 LLM 对比专题）

> 本节回答一个根本问题：**在 LLM 已经能"生成方案"的今天，CBR 为什么仍然是规划决策系统的更优范式？** 答案不在"谁更聪明"，而在"推理范式"的根本差异。

### 6.1 CBR 的认知基础与核心假设

CBR（Case-Based Reasoning，基于案例的推理）源于认知科学对人类决策的观察：**专家并不从第一性原理推导，而是回忆相似情境下的处置方式，再做局部调整**。一位资深规划师面对新的历史街区保护项目，不会从《文物保护法》逐条演绎，而是联想到"福州三坊七巷""苏州平江路"等具体案例，比照差异后给出建议。

核心假设（也是 CBR 的公理）：

> **相似的问题情境，存在相似的可行解；差异部分通过受控改编来弥合。**

这一假设决定了 CBR 的三个本质特征：
1. **类比推理**（analogical reasoning），既非演绎（deduction，普适→特例）也非归纳（induction，特例→普适），而是"特例→特例"的直接映射。
2. **非参数化记忆**：知识以"案例"形式显式存储，而非压缩在模型参数里。
3. **可追溯性**：每一条结论都能指回具体案例，提供"依据链"。

### 6.2 核心推理逻辑：R4 循环（Aamodt & Plaza, 1994）

CBR 的推理过程是一个闭环，经典表述为 **R4 Cycle**：

```
        ┌─────────── Retain（保留）──────────┐
        │                                    │
        ▼                                    │
   ┌─────────┐   Retrieve   ┌─────────┐
   │ 新问题  │ ───────────▶ │ 案例库  │
   │ (Query) │              │ (Case   │
   └─────────┘              │  Base)  │
        │                   └─────────┘
        │ Top-K 相似案例
        ▼
   ┌─────────┐   Revise     ┌─────────┐
   │ Reuse   │ ──────────▶  │ 修订后  │
   │ 重用    │  评估/修正   │ 方案    │
   └─────────┘              └─────────┘
        │                        │
        └─── 改编规则 ───────────┘
                                   │
                                   ▼
                            若成功 → Retain 入库
```

| 阶段 | 输入 | 输出 | 本系统对应动作 |
|------|------|------|----------------|
| **Retrieve** | 新项目问题描述 | Top-K 相似案例 | 混合相似度检索（属性+语义+空间+文物专属） |
| **Reuse** | 相似案例的 solution | 候选方案（直接复用或轻度改编） | 按 §2.2 改编规则生成 3 个候选 |
| **Revise** | 候选方案 + 现实约束 | 修正后方案 + 评估 | C×W 评估、保护红线硬约束校验、规划师人工修订 |
| **Retain** | 验证有效的方案 | 新案例（入库） | 结构化为 JSON 模板，去重后写入案例库 |

**关键洞察**：R4 是一个**有反馈的学习系统**——每次成功决策都反哺案例库，系统随使用而增值。这与 LLM 一次性训练、静态知识的模式截然不同。

**系统输出形态**（规划师视角）：
- Top-K 相似案例列表（附相似度分数 + 各维度特征对比）
- 改编建议 + 改编理由日志（每条修改可追溯）
- GIS 可视化叠加（历史案例保护范围 vs 新方案）
- 风险评估与置信度（保护红线校验结果）
- 用户体验：规划师看到"类似 XX 文物街区保护案例，建议采用微更新 + 数字监测组合"，可点击查看完整历史案例
- 知识演化：每次使用都在丰富案例库，形成领域专属的"智慧规划记忆"

### 6.3 核心算法分解

#### 6.3.1 检索算法（Retrieve）

CBR 的"智能"首先体现在检索。本质是一个**带语义的 k-近邻（k-NN）搜索**问题：

**问题形式化**：给定查询案例 $q$ 和案例库 $CB = \{c_1, c_2, ..., c_n\}$，求 $\text{argtopk}_c \text{Sim}(q, c)$。

**(1) 相似度函数设计**——这是 CBR 的"算法心脏"

本系统采用 §1.2 的混合相似度（V1.8 收敛后权重为 attr 0.30 / semantic 0.30 / spatial 0.15 / heritage 0.25，详见 V1.8 修订；旧版 spatial=0.30 已下调）：
$$\text{Total\_Sim} = w_1 \cdot \text{Attr} + w_2 \cdot \text{Semantic} + w_3 \cdot \text{Spatial} + w_4 \cdot \text{Heritage}$$

各类相似度的底层算法：

| 维度 | 算法 | 适用特征 |
|------|------|----------|
| 数值属性 | 加权欧氏距离 / 余弦相似度 | 人口密度、年代跨度、文化活力分 |
| 类别属性 | Jaccard 系数 / Gower 距离 | 遗产类型、保护级别、挑战类型 |
| 语义 | 向量嵌入 + 余弦相似度 | 文本字段（挑战、策略、教训） |
| 空间 | 高斯衰减 + Polygon Jaccard | 中心距离、保护范围重叠、缓冲区 |
| 约束 | 硬过滤（布尔） | 保护级别下限、不可逆风险 |

**(2) 索引加速**——案例库规模上来后必须解决

| 索引结构 | 原理 | 适用场景 |
|----------|------|----------|
| KD-Tree / Ball-Tree | 空间划分树 | 低维数值特征（≤20维） |
| LSH（局部敏感哈希） | 哈希碰撞近似近邻 | 高维稀疏特征 |
| HNSW（分层可导航小世界图） | 图结构近邻导航 | 高维稠密向量（语义嵌入） |
| R-Tree / GeoHash | 空间 bounding box 索引 | GIS 几何检索 |
| FAISS / Milvus | 向量数据库 | 工业级语义检索 |

**(3) 分层检索流程**（本系统采用）：

```
Step 1 粗筛（O(n)，布尔过滤）
  ├── 保护级别 ≥ 新项目要求
  ├── 遗产类型 ∈ 预设集合
  └── 空间距离 < 50km 或同城市群
       → 候选集 CB' (通常 50-200 条)

Step 2 精算（O(|CB'| × d)，相似度计算）
  ├── 对 CB' 中每条计算 4 维相似度
  └── 加权求和得 Total_Sim
       → 排序取 Top-7

Step 3 重排（O(7)，用户偏好注入）
  └── 根据用户权重偏好重排
       → 输出 Top-5 + 各维度贡献度分解
```

**为什么分层？** 粗筛把 10 万级案例库压到百级，精算只对百级计算昂贵的语义+空间相似度，整体复杂度从 $O(n \cdot d)$ 降到 $O(n + |CB'| \cdot d)$。

**(4) 相似度函数 Python 实现示例**（说明性伪代码；MVP 实际实现见 `api/cbr_engine.py` 与 `api/cbr_gis_bridge.py`，权重以 V1.8 为准）：

```python
def heritage_similarity(new_case, candidate, weights=None):
    """文物保护专属混合相似度函数"""
    if weights is None:
        # V1.8 收敛后权威权重：attr 0.30 / semantic 0.30 / spatial 0.15 / heritage 0.25
        weights = {"attr": 0.30, "semantic": 0.30, "spatial": 0.15, "heritage": 0.25}

    # 1. 属性相似度（类别特征 Jaccard + 数值特征标准化欧氏）
    attr_sim = attribute_similarity(new_case['problem'], candidate['problem'])

    # 2. 语义相似度（文本嵌入余弦，用 BGE/E5 模型）
    semantic_sim = semantic_embedding_similarity(
        new_case['problem']['main_challenges'],
        candidate['problem']['main_challenges']
    )

    # 3. 空间相似度（GIS：距离高斯衰减 + Polygon Jaccard + 缓冲区重叠）
    spatial_sim = gis_spatial_similarity(
        new_case['gis_features'],
        candidate['gis_features']
    )

    # 4. 文物保护专属相似度（保护级别、遗产类型、风险类型匹配）
    heritage_sim = heritage_specific_similarity(new_case, candidate)

    total = (weights["attr"]     * attr_sim +
             weights["semantic"] * semantic_sim +
             weights["spatial"]  * spatial_sim +
             weights["heritage"] * heritage_sim)
    return total


def gis_spatial_similarity(gis_a, gis_b, sigma=5000):
    """GIS 空间相似度子函数：距离衰减 + Polygon Jaccard + 图层一致性"""
    from shapely.geometry import shape
    from math import exp
    import geopy.distance

    # (a) 中心点距离高斯衰减
    dist_m = geopy.distance.distance(
        tuple(reversed(gis_a['center_wgs84'])),
        tuple(reversed(gis_b['center_wgs84']))
    ).meters
    dist_score = exp(-dist_m / sigma)

    # (b) 保护范围 Polygon Jaccard（面积重叠率）
    poly_a = shape(gis_a['protection_boundary'])
    poly_b = shape(gis_b['protection_boundary'])
    intersection = poly_a.intersection(poly_b).area
    union = poly_a.union(poly_b).area
    jaccard = intersection / union if union > 0 else 0

    # (c) 缓冲区重叠一致性
    buf_overlap = min(gis_a['buffer_zone_m'], gis_b['buffer_zone_m']) / \
                  max(gis_a['buffer_zone_m'], gis_b['buffer_zone_m'])

    # 加权合成（V1.8 收敛后子权重：距离 0.40 / 多边形 0.35 / 缓冲区 0.25，见 SPATIAL_SUB_WEIGHTS）
    return 0.4 * dist_score + 0.35 * jaccard + 0.25 * buf_overlap
```

#### 6.3.2 改编算法（Reuse & Revise）

改编是 CBR 区别于"纯检索系统"的关键，也是最难的一环。主流改编策略：

**(1) 规则驱动改编（Rule-Based Adaptation）**
- 预定义"差分→修改"规则，形如：`IF (新项目.面积 > 案例.面积 × 1.5) THEN (缓冲区 × 1.2)`
- **优点**：可解释、可控、可审计
- **缺点**：规则库需人工维护，覆盖度有限
- **本系统 §2.2 的 8 条规则即属此类**

**(2) 案例驱动改编（Case-Based Adaptation）**
- 用"改编案例"（adaptation cases）记录"过去如何改编"，再检索相似改编先例
- 本质是"元案例库"——案例库的案例库
- 适合改编经验积累丰富的领域

**(3) 学习驱动改编（Learning-Based Adaptation）**
- 用机器学习模型学习"差分特征→改编量"的映射
- 可用回归模型、决策树、甚至神经网络
- 需要大量"改编对"训练数据

**(4) 约束满足改编（Constraint Satisfaction）**
- 把改编建模为 CSP（约束满足问题）：变量=方案参数，约束=保护红线+法规+物理可行
- 用回溯搜索或局部约束传播求解
- **本系统的"保护红线硬约束"即此思路**

**本系统采用 (1)+(4) 混合**：规则驱动做主体改编，约束满足做安全兜底。这对文物保护这种"不可逆、高风险"领域尤其重要。

#### 6.3.3 保留与案例库演化（Retain）

Retain 决定系统的"学习能力"：

| 机制 | 作用 | 算法 |
|------|------|------|
| 去重 | 避免冗余 | 与最相似案例相似度 > 0.95 则合并 |
| 聚类索引 | 加速检索 | k-means / DBSCAN 对案例聚类，检索时先定位簇 |
| 遗忘 | 控制规模 | 长期未被命中 + 效果评估低 → 归档不删除 |
| 评估反馈 | 质量筛选 | 新案例入库需"保护效果 + 规划师评分"双通过 |
| 漂移检测 | 时效性 | 政策变化后标记旧案例"时效衰减" |

### 6.4 CBR vs LLM：本质差异对比

这是本节的核心。LLM（如 GPT-4、Claude）的"方案生成"能力很强，为什么规划决策仍应选 CBR？

| 维度 | CBR | LLM |
|------|-----|-----|
| **推理范式** | 类比推理（特例→特例） | 统计生成（概率分布采样） |
| **知识存储** | 非参数化：案例显式存储 | 参数化：压缩在权重里 |
| **知识更新** | 增量：加一条案例即可 | 重训或 RAG，成本高 |
| **可解释性** | 强：每条结论指回具体案例 | 弱：注意力≠理由，易"合理化" |
| **幻觉风险** | 低：基于真实案例 | 高：可能编造不存在的"先例" |
| **可控性** | 强：硬约束、阈值、规则全可干预 | 弱：提示词工程间接影响 |
| **长尾/专业领域** | 强：案例即领域知识，越用越精 | 弱：依赖预训练数据覆盖 |
| **创造性** | 弱：受限于已有案例组合 | 强：能生成新颖组合 |
| **推理过程** | 分步可干预（R4 各阶段可暂停） | 端到端黑盒 |
| **决策一致性** | 高：相同输入→相同检索结果 | 中：温度采样带来波动 |
| **领域迁移** | 需重建案例库 | 同一模型可多任务 |
| **文物适用性** | 极高：真实案例+保护约束 | 中：可能给出"看似合理但违规"方案 |

**一句话总结**：
> **LLM 是"博学的通才"，CBR 是"严谨的专家"。** 在文物保护这种高风险、强约束、重可追溯的领域，"基于真实先例 + 可解释改编 + 硬约束兜底"的 CBR 范式，比"统计生成 + 提示词约束"的 LLM 范式更安全、更可信、更可审计。

### 6.5 两者不是对立：CBR + LLM 融合架构

实际上，现代 CBR 系统通常把 LLM 作为"组件"嵌入 R4 循环，各取所长：

```
┌─────────────────────────────────────────────────────────┐
│                  CBR + LLM 融合架构                      │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  Retrieve（检索）                                        │
│  ├── LLM 作用：文本字段 → 向量嵌入（BGE / E5）           │
│  ├── LLM 作用：语义相似度的"软匹配"                      │
│  └── CBR 作用：空间几何 + 硬约束过滤（LLM 做不了）       │
│                                                          │
│  Reuse（重用）                                           │
│  ├── CBR 作用：规则驱动改编（可解释、可审计）            │
│  └── LLM 作用：自然语言方案生成（把结构化方案转成文本）  │
│                                                          │
│  Revise（修订）                                          │
│  ├── CBR 作用：约束满足校验（保护红线、法规）            │
│  ├── LLM 作用：方案润色、多方案对比说明                  │
│  └── 规划师：最终决策（人在环路）                        │
│                                                          │
│  Retain（保留）                                          │
│  ├── CBR 作用：案例库去重、聚类、索引                    │
│  └── LLM 作用：从规划师反馈中抽取结构化字段入库          │
│                                                          │
└─────────────────────────────────────────────────────────┘
```

**分工原则**：
- **LLM 做"语义"和"生成"** —— 嵌入、文本生成、自然语言交互
- **CBR 做"检索"和"约束"** —— 真实案例锚定、硬约束保障、可解释性
- **规划师做"决策"** —— 人在环路，对不可逆的文物保护决策负最终责任

### 6.6 为什么本系统不直接用 LLM 生成方案？

落到"城市文物保护"这一具体场景，CBR 优于纯 LLM 的三个决定性理由：

1. **不可逆性**：文物一旦破坏无法恢复。LLM 的"幻觉方案"可能看似合理却违规，后果不可承受。CBR 基于真实案例 + 硬约束，把风险压到最低。

2. **可审计性**：规划方案需过文物局审查，必须给出"依据"。LLM 说"参考了某案例"但可能编造；CBR 能直接指向案例库第 X 条，附带相似度分解。

3. **领域长尾**：文物保护案例数量有限、专业性强，LLM 预训练语料覆盖不足。CBR 把专家积累的 50-500 个高质量案例显式存储，越用越精；LLM 的通用知识反而可能"稀释"专业性。

> **结论**：本系统选择 CBR 作为推理主干，LLM 作为语义与生成组件，是"安全可控"与"智能灵活"的平衡。这不是技术保守，而是文物保护领域的**风险结构**决定的。

### 6.7 CBR 与 GIS 的四层关联

> 本系统命名为"**CBR + GIS**"而非单纯"CBR"，是因为 GIS 的空间数据与空间算子深度嵌入 CBR 的 R4 循环每一阶段。CBR 与 GIS 的关联不是简单"拼接"，而是四层结构性耦合。

#### 第一层：案例表示层——GIS 数据是案例的"骨架"

每条案例不仅存文字属性，还存 GIS 几何（见 §9 案例模板）：

```json
"gis_features": {
    "center_wgs84": [116.48, 39.98],           // 中心点
    "protection_boundary": { "type": "Polygon", "coordinates": [[[...]]] },
    "buffer_zone_m": 200,                       // 缓冲区
    "cultural_poi_density": 45,                 // 派生空间指标
    "15min_coverage": 0.82                      // 15分钟生活圈覆盖率
}
```

**关键点**：案例的"问题情境"不只是文字描述，而是**带坐标、带边界、带空间关系**的地理实体。这让"相似"不只是语义相似，更是**空间相似**。

#### 第二层：检索层——空间相似度是检索的核心维度

§6.3.1 的混合相似度公式中（V1.8 收敛后），**属性与语义权重最高（各 0.30），空间权重已下调至 0.15**：

$$\text{Total\_Sim} = \mathbf{0.30 \cdot \text{Attr}} + \mathbf{0.30 \cdot \text{Semantic}} + 0.15 \cdot \text{Spatial} + \mathbf{0.25 \cdot \text{Heritage}}$$

空间相似度的三个子维度都依赖 GIS 算子（见 §6.3.1(4) 的 `gis_spatial_similarity` 函数）：

| 子维度 | GIS 算子 | 含义 |
|--------|----------|------|
| 距离衰减 | `geopy.distance` | 两案例中心点距离越近，空间相似越高（高斯衰减，σ=5km） |
| 几何重叠 | `Shapely intersection/union` | 保护范围 Polygon 的 Jaccard Index（面积重叠率） |
| 缓冲区一致性 | 比值计算 | 缓冲区距离的接近度 |

**分层检索的粗筛阶段也用 GIS**（§6.3.1(3)）：

```
粗筛条件：空间距离 < 50km 或同城市群
```

这一步用 PostGIS 的 `ST_DWithin` 空间索引（§10.3 的 GiST 索引）毫秒级完成。

#### 第三层：改编层——GIS 驱动空间布局调整

§2.2 的改编规则中，空间布局改编直接由 GIS 数据驱动：

- **规则1 保护范围缩放**：新项目面积是历史案例的 α 倍 → 按 GIS 比例缩放缓冲区与节点布局
- **规则2 功能植入适配**：新项目 GIS 数据显示位于商圈 → 增加商业微更新模块
- **规则3 数字设施布局**：根据新项目 GIS 数据密度 → 自动建议边缘计算节点数量和位置

这里 GIS 不只是检索工具，而是**改编算法的输入参数**——用新项目的空间特征去调整从历史案例借用的方案。

#### 第四层：可视化层——GIS 地图是结果呈现的载体

§6.2 系统输出形态：
- GIS 可视化叠加（历史案例保护范围 vs 新方案）
- 显示新项目位置 + 叠加 Top-K 历史案例保护范围 + 高亮推荐节点布局

用 Folium/Kepler.gl 把检索结果直接画在地图上，规划师**看到的不是表格，而是空间叠加图**。

#### 关联的本质：GIS 贯穿 R4 循环

```
┌─────────────────────────────────────────────────────┐
│              CBR 的 R4 循环                          │
│                                                      │
│  Retrieve ──▶ GIS 提供空间相似度维度 + 粗筛过滤      │
│      │                                               │
│      ▼                                               │
│  Reuse ────▶ GIS 数据驱动空间布局改编规则            │
│      │                                               │
│      ▼                                               │
│  Revise ───▶ GIS 叠加分析校验保护红线/缓冲区冲突     │
│      │                                               │
│      ▼                                               │
│  Retain ───▶ 新案例带 GeoJSON 几何入库 + 空间索引    │
│                                                      │
│  可视化 ◀─── GIS 地图叠加展示检索与改编结果          │
└─────────────────────────────────────────────────────┘
```

**一句话总结**：CBR 提供"基于案例的推理范式"，GIS 提供"空间数据、空间算子、空间可视化"。GIS 让 CBR 的"相似"从语义层面延伸到地理层面——两个文物街区即便文字描述不同，只要空间格局相似（保护范围重叠、缓冲区相近、POI 密度一致），CBR 就能检索到并给出可落地的空间方案。

---

### 本节小结

| 要点 | 内容 |
|------|------|
| CBR 的认知基础 | 类比推理，"相似问题有相似解" |
| 核心推理逻辑 | R4 循环：Retrieve → Reuse → Revise → Retain |
| 核心算法 | k-NN 检索 + 分层过滤 + 规则/约束改编 + 案例库演化 |
| CBR 与 GIS 的关联 | 四层耦合：表示层（几何骨架）→ 检索层（空间相似度）→ 改编层（GIS 驱动）→ 可视化层（地图叠加） |
| 与 LLM 的本质差异 | 非参数化 vs 参数化；可解释 vs 黑盒；增量更新 vs 重训 |
| 融合策略 | LLM 做语义/生成，CBR 做检索/约束，规划师做决策 |

下一步可选深化：
- 把 §6.3.1 的检索算法写成可运行的 Python 原型（GeoPandas + FAISS）
- 把 §6.3.2 的改编规则用伪代码/决策表落到可执行形式
- 设计 §6.3.3 的案例库演化机制的具体指标与阈值

---

## 7. 开源 CBR 框架推荐与选型（2026）  [远期]

> **MVP 收敛状态**：本章推荐的 CBRkit 已在 MVP 中移除（`api/requirements.txt` 已删除 `cbrkit`）。MVP 采用手写可配置相似度（`cbr_engine.retrieve_two_stage`）。CBRkit 列为远期增强，引入前置见《整改 Plan》§三。以下保留原选型调研供远期参考。

> 以下为 GitHub 上活跃度较高、文档较完善的开源 CBR 框架，按推荐优先级排序。CBR 不像 LLM 那样热门，但社区仍在持续维护，尤其适合结构化决策、领域知识积累的应用。

### 7.1 CBRkit（最推荐）

- **仓库**：https://github.com/wi2trier/cbrkit
- **特点**：
  - 现代化、可高度自定义的 Python CBR 工具包
  - 支持灵活的案例表示、相似度计算（可轻松集成 GIS 向量）、改编机制
  - 模块化设计，易于扩展（添加 GIS 空间相似度、LLM 辅助改编）
  - 有详细文档和示例
- **适用性**：非常适合文物保护 + GIS 场景，可快速构建混合检索引擎
- **成熟度**：较高，2024 年仍有更新

### 7.2 CaBRNet

- **仓库**：https://github.com/aiser-team/CaBRNet
- **特点**：
  - 专注于 Case-Based Reasoning Networks，模块化、向后兼容
  - 支持神经网络增强的 CBR（可结合深度学习提取特征）
  - 适合需要一定学习能力的复杂场景
- **适用性**：可用于文物图像/空间特征提取 + CBR 推理的混合系统

### 7.3 其他值得关注

| 项目 | 特点 |
|------|------|
| sipemu/case-based-reasoning | 使用统计模型的 CBR 实现，简单易上手 |
| yammadev/cbrs | 基础 CBR 系统（较老，但代码清晰，可作参考） |
| [Case-Based 组织](https://github.com/Case-Based) | CBR 相关项目集合 |

### 7.4 GIS 集成潜力

上述框架大多是 Python 实现，极易与 GeoPandas、Shapely、Folium 结合，实现空间相似度检索。可轻松在相似度函数中加入地理距离、Polygon 重叠等计算。

### 7.5 综合评价

| 维度 | 评价 |
|------|------|
| **优点** | 成熟度足够用于原型开发；轻量级（不需 GPU）；可解释性强，符合合规需求 |
| **局限** | 仍处于工具包阶段，需自行构建案例库和领域规则；开箱即用程度不如 LLM |
| **推荐路径** | CBRkit 起步 → 自定义 GIS 相似度 → LLM 辅助改编 → 案例库逐步扩充 |

> **结论**：CBRkit 是当前最值得优先尝试的开源 CBR 框架，足够灵活地支持 GIS + 文物保护需求，同时避免从零开发。

---

## 8. 基于 CBRkit 的实施路线图（6 阶段）  [远期]

> **MVP 收敛状态**：本路线图依赖 CBRkit，已在 MVP 中移除。MVP 实际落地见 `heritage-cbr/`（普通 PostgreSQL + JSONB + Shapely/geopy + Streamlit/Folium）。本路线图保留为远期参考，待 CBRkit 重新评估引入时再启用（见《整改 Plan》§三）。

### 阶段 1：环境准备与框架搭建（1-2 周）

```bash
# 安装核心依赖
pip install cbrkit
pip install geopandas shapely folium pyproj
```

项目结构初始化：

```
smartplan_cbr/
├── cases/                  # 案例库（JSON/GeoJSON）
├── data/                   # GIS 原始数据
├── src/
│   ├── retrieval.py        # 检索算法
│   ├── adaptation.py       # 改编规则
│   ├── gis_utils.py        # GIS 工具函数
│   └── main.py
├── config.yaml             # 权重、阈值配置
└── ui/                     # Streamlit 或 Gradio 前端
```

### 阶段 2：案例库构建（2-4 周）

- **目标**：首批 30-50 个高质量文物保护案例
- **来源**：已有文档 + 公开文物保护规划 + 历史项目报告
- **标准化**：使用 §9 的文物保护专属模板
- **工具**：编写脚本批量导入 GeoJSON 保护范围

### 阶段 3：检索算法实现（2 周）

- 基于 CBRkit 核心模块扩展 similarity 函数
- 实现混合相似度（属性 + 语义 + GIS 空间）
- 设置相似度阈值（建议 ≥ 0.75 才推荐）

### 阶段 4：改编与修订规则实现（2-3 周）

- 编写规则引擎（优先使用 CBRkit 的 adaptation 模块）
- 集成 LLM（可选）辅助生成自然语言方案描述
- 增加文物保护硬约束（保护级别不可降低、原真性评估等）

### 阶段 5：GIS 可视化与前端集成（2 周）

使用 Folium / Kepler.gl 实现地图交互：
- 显示新项目位置
- 叠加 Top-K 历史案例保护范围
- 高亮推荐节点布局

开发简单 Web 界面（Streamlit 推荐）。

### 阶段 6：测试、评估与迭代（持续）

- **测试指标**：检索准确率、方案可用性、规划师满意度
- 建立"人工审核 + 自动保留"流程
- 后期目标：对接 CIM 平台或文物 GIS 数据库

| 汇总 | 内容 |
|------|------|
| 时间总计 | 原型 3 个月可上线，成熟系统 6-9 个月 |
| 资源需求 | 1-2 名 Python 开发者 + 1 名规划/文物专家 |

---

## 9. 文物保护专属案例模板（优化版）

> 本模板在 §3 初始模板基础上细化字段，更适合直接用于 CBRkit 案例库。

```json
{
  "case_id": "BJ_798_2022",
  "case_name": "北京798艺术区工业遗产活化项目",
  "timestamp": "2022-06-15",

  "data_profile": {
    "area_m2": 60000,                  // 规模（m²），规模改编前提（§13.3 C_data）
    "community_return_ratio": 0.18,    // 社区收益比例（数字地租返还）；见 §13.1 Base_Ratio
    "data_vitality": 0.72,             // 数据活力指数 D（§13.1.1），作 New_Ratio 的 D_hist
    "completion_year": 2022            // 完成年份（§13.3 C_freshness）
  },

  "problem": {
    "heritage_type": "工业遗产",
    "protection_level": "市级",
    "main_challenges": ["建筑老化", "功能衰退", "商业化风险", "居民/艺术家流失"],
    "spatial_conflicts": ["现代功能插入与历史风貌保护冲突"]
  },

  "gis_features": {
    "center_wgs84": [116.48, 39.98],
    "protection_boundary": { "type": "Polygon", "coordinates": [[[...]]] },
    "buffer_zone_m": 200,
    "historical_overlay": true,
    "cultural_poi_density": 45,
    "15min_coverage": 0.82
  },

  "solution": {
    "core_strategies": ["微更新", "文创功能植入", "数字孪生监测"],
    "institutional": ["社区参与机制", "数字地租社区返还"],
    "tech": ["IoT结构监测", "AR虚拟展示"],
    "spatial_design": ["保留历史肌理", "增加公共文化空间"]
  },

  "outcome": {
    "metrics": {
      "protection_rate": 0.95,
      "visitor_growth": 180,
      "community_return_ratio": 0.18,
      "economic_balance_score": 0.85
    },
    "qualitative": "成功实现保护与活化平衡",
    "lessons": "需严格控制商业密度，避免文化失真"
  },

  "c_w_evaluation": {
    "C_score": 0.75,
    "W_score": 1.25,
    "effect": "positive"
  }
}
```

---

## 10. 案例库实现的技术路线  [远期 · MVP 实际见 V1.8]

> **MVP 收敛状态**：本章描述的 PostGIS + pgvector + GiST/ivfflat 存储与索引方案已在 MVP 中裁剪。MVP 实际 DDL 为普通 PostgreSQL + JSONB 几何（`db/init/01_schema.sql`，几何以 JSONB 存 GeoJSON，中心用 center_lon/center_lat，无 GEOGRAPHY/vector）。本章保留为远期架构参考；索引 / 向量库在案例 > 数千且确有需求时再引入（见《整改 Plan》§三）。

> 本节回答"案例库怎么落地"——从存储选型、数据采集、schema 校验、索引构建到版本演化，给出一套可直接执行的工程方案。案例库是 CBR 系统的"知识基底"，其工程质量直接决定检索质量与系统寿命。

### 10.1 技术选型总览

案例库同时承载**结构化属性**、**文本语义**、**GIS 几何**三类数据，单一存储引擎难以兼顾。推荐**分层存储 + 统一主键**的混合架构：

| 层 | 存储引擎 | 承载内容 | 选型理由 |
|----|----------|----------|----------|
| 案例主库 | PostgreSQL + JSONB | 案例 JSON 全文、属性字段、可查询索引 | 关系型 + JSONB 混合，支持结构化查询与 schema 演化 |
| GIS 几何库 | PostGIS 扩展 | protection_boundary、缓冲区、历史图层 | 原生支持空间索引（GiST）与空间算子，与主库同库事务 |
| 语义向量库 | FAISS / Milvus / pgvector | 文本字段的 embedding 向量 | 高维近邻检索；pgvector 可与主库同库简化部署 |
| 文件资产 | 本地 / MinIO 对象存储 | 原始规划图、测绘图、照片、PDF | 大文件不入库，主库只存 URL |
| 缓存层 | Redis | 热点案例、检索结果缓存 | 降低重复检索延迟 |

**推荐起步配置**（单机原型）：PostgreSQL 15 + PostGIS 3 + pgvector 扩展，三库合一，免单独部署向量数据库。规模超 10 万案例时再拆 FAISS/Milvus。

### 10.2 数据采集与标准化流程

案例从原始资料到入库分五步，每步有明确输入输出与质量门：

```
原始资料          标准化案例          入库
   │                 │                │
   ▼                 ▼                ▼
┌─────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐
│ 1.采集  │──▶│ 2.结构化 │──▶│ 3.GIS处理│──▶│ 4.校验   │──▶│ 5.入库   │
│         │   │          │   │          │   │          │   │          │
│ 规划文本 │   │ 填模板   │   │ 边界数字化│   │ schema  │   │ 写主库   │
│ 测绘图  │   │ 字段映射 │   │ 坐标转换 │   │ 几何有效性│   │ 建向量   │
│ 项目报告 │   │ 挑战归类 │   │ 缓冲区生成│   │ 去重     │   │ 建空间索引│
└─────────┘   └──────────┘   └──────────┘   └──────────┘   └──────────┘
```

**(1) 采集**：来源包括保护规划文件、文物普查数据、项目后评估报告、新闻报道。建立"案例征集表"统一入口。

**(2) 结构化**：按 §9 模板逐字段填写。文本字段（main_challenges、lessons）需人工提炼，避免直接粘贴大段原文。

**(3) GIS 处理**：
- 保护范围边界从规划图数字化为 GeoJSON Polygon（WGS84 / EPSG:4326）
- 统一坐标系（原数据若为 CGCS2000 / EPSG:4490，用 pyproj 转换）
- 自动生成缓冲区：`boundary.buffer(distance)` （Shapely）
- 计算 `cultural_poi_density`、`15min_coverage` 等派生指标

**(4) 校验**（详见 §10.4）

**(5) 入库**：写主库 + 构建向量 + 构建空间索引，三步同事务。

### 10.3 案例库 Schema 与 DDL

**主表设计**（PostgreSQL）：

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;  -- pgvector

CREATE TABLE cases (
    case_id            TEXT PRIMARY KEY,          -- 如 'BJ_798_2022'
    case_name          TEXT NOT NULL,
    timestamp          DATE NOT NULL,
    heritage_type      TEXT[],                    -- 遗产类型数组
    protection_level   TEXT,                      -- 国家级/省级/市级
    city_scale         TEXT,
    -- 结构化属性（从 problem 抽取，便于直接查询）
    main_challenges    TEXT[],
    conflicts          TEXT[],
    -- 完整案例 JSON（保留全量字段，支持 schema 演化）
    case_json          JSONB NOT NULL,
    -- GIS 几何
    center_wgs84       GEOGRAPHY(POINT, 4326),
    protection_boundary GEOGRAPHY(POLYGON, 4326),
    buffer_zone_m      INTEGER,
    -- 语义向量（main_challenges + conflicts + lessons 拼接后 embedding）
    text_embedding     vector(1024),              -- BGE-large-zh 维度
    -- 元数据
    source             TEXT,                      -- 数据来源
    curator            TEXT,                      -- 录入人
    quality_score      REAL DEFAULT 0,            -- 质量评分 0-1
    created_at         TIMESTAMPTZ DEFAULT NOW(),
    updated_at         TIMESTAMPTZ DEFAULT NOW(),
    -- 软删除与版本
    is_active          BOOLEAN DEFAULT TRUE,
    version            INTEGER DEFAULT 1
);

-- 核心索引
CREATE INDEX idx_cases_boundary  ON cases USING GIST (protection_boundary);
CREATE INDEX idx_cases_center    ON cases USING GIST (center_wgs84);
CREATE INDEX idx_cases_embedding ON cases USING ivfflat (text_embedding);
CREATE INDEX idx_cases_level     ON cases (protection_level);
CREATE INDEX idx_cases_type      ON cases USING gin (heritage_type);
CREATE INDEX idx_cases_json      ON cases USING gin (case_json jsonb_path_ops);
```

**设计要点**：
- `case_json` 保留完整案例，字段抽取冗余到列上仅为加速查询，二者由触发器保持一致
- 用 `GEOGRAPHY` 而非 `GEOMETRY`，距离计算自动以米为单位
- `ivfflat` 索引适合 10 万级向量；超大规模换 HNSW
- `is_active` 支持软删除（"遗忘"机制不物理删除，保留可追溯）

### 10.4 数据质量保障

四道质量门，入库前必须全通过：

| 门 | 检查项 | 工具 | 失败处理 |
|----|--------|------|----------|
| **Schema 校验** | 字段完整、类型正确、必填项非空 | jsonschema（Python） | 拒绝入库，返回错误清单 |
| **几何有效性** | Polygon 不自交、面积 > 0、坐标系正确 | ST_IsValid / ST_IsValidReason | 人工修复后重试 |
| **去重检查** | 与现有案例的 Total_Sim < 0.95 | 对 Top-1 候选计算相似度 | 合并或标记为版本更新 |
| **语义完整性** | 文本字段非空、embedding 非零向量 | 自定义断言 | 重新生成 embedding |

**Schema 校验模板**（JSON Schema 片段）：

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "required": ["case_id", "case_name", "timestamp", "problem", "gis_features", "solution", "outcome"],
  "properties": {
    "case_id":      { "type": "string", "pattern": "^[A-Z]{2}_.+_\\d{4}$" },
    "case_name":    { "type": "string", "minLength": 4 },
    "timestamp":    { "type": "string", "format": "date" },
    "problem": {
      "type": "object",
      "required": ["heritage_type", "protection_level", "main_challenges"],
      "properties": {
        "heritage_type":    { "type": "string", "enum": ["工业遗产","传统民居","古建筑群","历史街区","其他"] },
        "protection_level": { "type": "string", "enum": ["国家级","省级","市级","区级"] },
        "main_challenges":  { "type": "array", "items": {"type":"string"}, "minItems": 1 }
      }
    },
    "gis_features": {
      "type": "object",
      "required": ["center_wgs84", "protection_boundary", "buffer_zone_m"],
      "properties": {
        "center_wgs84":      { "type": "array", "items": {"type":"number"}, "minItems":2, "maxItems":2 },
        "buffer_zone_m":     { "type": "integer", "minimum": 0, "maximum": 5000 }
      }
    }
  }
}
```

### 10.5 索引构建策略

三类索引并行，支撑 §6.3.1 的分层检索：

| 索引类型 | 作用 | 构建时机 | 重建策略 |
|----------|------|----------|----------|
| **属性索引**（B-tree / GIN） | 粗筛阶段布尔过滤 | 入库时即时建 | 增量，无需重建 |
| **空间索引**（GiST R-Tree） | 距离/范围/叠加查询 | 入库时即时建 | 增量 |
| **向量索引**（IVF / HNSW） | 语义相似度精算 | 批量构建（≥1000 条触发） | 增量重建，夜间任务 |

**向量索引参数建议**（IVF）：
- `lists = sqrt(n)`（n 为案例数）
- `probefind = 10`（召回率与速度的平衡点）
- 案例数 < 1000 时可直接暴力搜索，跳过索引

### 10.6 版本管理与演化

案例库会持续演化（字段增删、模板升级、政策变化），必须有版本管理：

**(1) 案例级版本**：每条案例的 `version` 字段 + `updated_at`。修改时插入新版本行，旧行 `is_active=false` 保留历史。

**(2) Schema 迁移**：用 Alembic（SQLAlchemy 配套）管理 DDL 版本，每次 schema 变更生成迁移脚本，支持回滚。

**(3) 政策时效衰减**：当法规更新（如新版《文物保护法》），给受影响案例打 `policy_stale` 标签，检索时相似度乘以衰减系数（如 0.7），并触发批量重审。

**(4) 案例库快照**：每日全量备份 + 时间标签（对应用户偏好"时间标签精度到分钟"），支持回溯到任意时点状态。

```bash
# 每日快照示例（cron）
pg_dump -Fc heritage_cbr > backups/cases_$(date +%Y%m%d_%H%M).dump
```

### 10.7 与外部系统集成

| 外部系统 | 集成方式 | 用途 |
|----------|----------|------|
| CIM 平台 | WMS/WFS 服务调用 | 拉取最新保护范围、控规图层 |
| 文物 GIS 数据库 | 定时 ETL（Apache Airflow） | 同步文物点、保护级别变更 |
| 规划局审批系统 | REST API 推送 | 新项目结案后自动生成案例候选 |
| LLM 服务 | API 调用 | 文本字段 embedding 生成、方案描述润色 |
| QGIS | PostGIS 直连 | 规划师直接在 QGIS 中查看/编辑案例 |

**集成架构**：

```
┌───────────┐   WMS/WFS    ┌──────────┐
│  CIM 平台 │─────────────▶│          │
└───────────┘              │          │   ┌──────────┐
┌───────────┐   ETL/Airflow│  案例    │──▶│  QGIS    │
│ 文物GIS库 │─────────────▶│  主库    │   └──────────┘
└───────────┘              │ (PG+GIS) │   ┌──────────┐
┌───────────┐   REST API   │  +向量   │──▶│ 审批系统 │
│ 规划审批  │◀─────────────│          │   └──────────┘
└───────────┘              │          │   ┌──────────┐
┌───────────┐   embedding  │          │──▶│ LLM 服务 │
│  前端 UI  │              └──────────┘   └──────────┘
└───────────┘
```

### 10.8 实施里程碑

| 里程碑 | 案例 |  技术 | 产出 |
|--------|------|------|------|
| M1（第2周） | 0 → 10 | PG + PostGIS + pgvector 部署；schema 建立；首批 10 条手工录入 | 可查询的最小案例库 |
| M2（第4周） | 10 → 30 | 入库脚本 + 校验流水线；向量索引首次构建 | 自动化入库流程 |
| M3（第8周） | 30 → 50 | 与 CIM 试点对接；QGIS 直连验证 | 外部数据闭环 |
| M4（第12周） | 50 → 100 | 版本管理 + 快照备份；政策衰减机制 | 生产级案例库 |

### 10.9 关键风险与应对

| 风险 | 应对 |
|------|------|
| 案例数据敏感（涉密文物点位） | 入库前脱敏；库内字段级权限；日志脱敏 |
| 几何数据精度不一 | 强制坐标系统一；记录数据精度等级字段 |
| 案例质量参差 | `quality_score` 字段 + 规划师评分；低分案例检索降权 |
| Schema 频繁变更 | JSONB 兜底 + 列冗余；Alembic 管理迁移 |
| 向量索引重建卡顿 | 夜间批量重建；重建期间用旧索引兜底 |

---

## 11. LLM 在系统中的作用——自然语言交互层  [远期]

> **MVP 收敛状态**：LLM 已从 MVP 主链路移除，系统当前无任何 LLM 调用（无 embedding、无 Function Calling、无方案生成）。LLM 列为远期 UX 增强，优先级为"结果自然语言润色"与"案例抽取辅助（须人审）"，"对话式追问改权重"作为高优先级 UX，"Function Calling 翻译"后置（见《整改 Plan》§三、建议 9）。本章保留原设计供远期参考；MVP 阶段规划师通过 Streamlit 表单 / API 直接检索。

> 本节回答：LLM 在 CBR + GIS 系统中到底扮演什么角色？核心答案是——**LLM 是规划师与系统之间的"自然语言桥梁"**，让规划师不必填表单、不必学查询语法，用日常语言就能表达想法、获取方案、追问调整。CBR 仍是推理主干，LLM 负责把人话翻译成系统能懂的结构，把系统输出翻译成人能读的方案。

### 11.1 核心痛点：传统 CBR 的"表单壁垒"

没有 LLM 时，规划师要用系统必须：

```
规划师想问："我们这片老厂房想搞文创，但怕过度商业化，怎么办？"
                    │
                    ▼
必须手动填写结构化表单：
  - heritage_type: "工业遗产"
  - protection_level: "市级"
  - main_challenges: ["建筑老化","功能衰退","商业化风险"]
  - gis_features: { center_wgs84: [...], protection_boundary: {...} }
  - ...（20+ 字段）
```

这个"翻译"过程**门槛高、易出错、劝退非技术用户**。规划师是领域专家，不是数据录入员。LLM 的第一个、也是最关键的作用，就是消除这座壁垒。

### 11.2 LLM 的六大作用总览

| 作用 | 阶段 | 输入 → 输出 | 价值 |
|------|------|------------|------|
| **① 自然语言→结构化查询** | Retrieve 前 | 用户口述想法 → case query JSON | 消除表单壁垒，零门槛表达 |
| **② 对话式追问与偏好调整** | Retrieve 中 | 用户追问 → 更新检索权重/过滤条件 | 渐进式明确需求 |
| **③ 语义嵌入生成** | Retrieve | 文本字段 → 向量 | 语义相似度的基础 |
| **④ 案例结构化抽取** | Retain | 规划报告/新闻 → 案例 JSON | 降低案例库建设成本 |
| **⑤ 方案自然语言生成** | Reuse/Revise | 结构化改编结果 → 可读方案文本 | 把机器输出变人话 |
| **⑥ 检索解释生成** | Retrieve 后 | 相似度分解 → "为什么推荐"说明 | 增强可解释性 |

**分工原则**（呼应 §6.5）：LLM 做"语义、生成、交互"，CBR 做"检索、约束、可追溯"，规划师做"决策"。

### 11.3 作用①：自然语言 → 结构化查询（核心）

这是 LLM 最具变革性的作用。规划师用自然语言描述项目，LLM 解析为结构化 case query，直接喂给 CBR 检索引擎。

**技术实现**：用 Function Calling / Tool Use，让 LLM 调用一个 `build_case_query` 函数。

```python
# 系统提示词（节选）
SYSTEM_PROMPT = """你是文物保护规划助手。用户会用自然语言描述一个文物保护项目。
请提取结构化信息，调用 build_case_query 函数。无法确定的字段留空，不要编造。
已知选项：
- heritage_type: 工业遗产/传统民居/古建筑群/历史街区/其他
- protection_level: 国家级/省级/市级/区级
- main_challenges: 建筑老化/功能衰退/商业化风险/资金不足/居民外迁/...
"""

# 工具定义
tools = [{
    "name": "build_case_query",
    "description": "根据用户描述构建案例检索查询",
    "parameters": {
        "type": "object",
        "properties": {
            "heritage_type":    {"type": "string", "enum": ["工业遗产","传统民居","古建筑群","历史街区","其他"]},
            "protection_level": {"type": "string", "enum": ["国家级","省级","市级","区级"]},
            "main_challenges":  {"type": "array", "items": {"type": "string"}},
            "location_hint":    {"type": "string", "description": "用户提到的地名，用于地理编码"},
            "preferences":      {"type": "object", "description": "用户侧重的维度，如'更重视活化利用'"}
        }
    }
}]
```

**交互示例**：

```
👤 规划师：
   "我们区有片 50 年代的老纺织厂，市保单位，现在厂房空置衰败，
    想搞文创但又怕变成第二个南锣鼓巷那种过度商业化，附近有地铁站。"

🤖 LLM 解析后调用：
   build_case_query({
       "heritage_type": "工业遗产",
       "protection_level": "市级",
       "main_challenges": ["功能衰退", "商业化风险"],
       "location_hint": "地铁站附近",      ← 触发地理编码补全坐标
       "preferences": {"权重调整": "提高 Heritage_Sim，降低商业密度"}
   })

🔧 系统后续自动：
   1. 地理编码：location_hint → center_wgs84（调用地图 API）
   2. 检索：用 case query 去案例库跑 §6.3.1 的混合相似度
   3. 返回 Top-5 案例
```

**关键设计**：
- LLM **不编造数据**：无法确定的字段留空，由系统后续补全或追问
- LLM **不直接检索**：只负责"翻译"，检索仍由 CBR 引擎执行（保证可追溯）
- **地理编码兜底**：用户说"地铁站附近"，系统调用地图 API 补全坐标，不让 LLM 猜

### 11.4 作用②：对话式追问与偏好调整

规划师看到检索结果后，可以用自然语言追问或调整方向，LLM 动态更新检索参数：

```
👤 "第二个案例不错，但那个数字地租比例对我们太高了，能不能找返还比例低一点的？"

🤖 LLM 识别意图 → 更新查询参数：
   - 新增过滤条件：community_return_ratio < 0.15
   - 提高该维度权重
   - 重新检索 → 返回新的 Top-5

👤 "再看看北方城市的案例，南方的不太参考。"

🤖 LLM → 新增空间过滤：latitude > 33°
   - 重新检索
```

**价值**：规划师不必知道"community_return_ratio"这个字段名，只需用自然语言表达"返还比例低一点"，LLM 映射到正确字段。这让**非技术用户也能精准操控检索**。

### 11.5 作用③：语义嵌入生成

LLM（更准确地说是嵌入模型）把文本字段转为向量，支撑 §6.3.1 的 Semantic_Sim：

```
main_challenges: ["建筑老化","功能衰退","商业化风险"]
                    │
                    ▼  BGE-large-zh 模型
              [0.12, -0.34, 0.56, ..., 0.78]  ← 1024 维向量
                    │
                    ▼  存入 cases.text_embedding
              用于余弦相似度计算
```

这部分是"无感"的，规划师看不到，但它是语义检索的基础。

### 11.6 作用④：案例结构化抽取（降低建库成本）

§10.2 的"结构化"步骤是建库瓶颈。LLM 能从非结构化文本自动抽取案例字段：

```
输入：一篇关于"福州三坊七巷保护项目"的新闻报道（2000 字）
                    │
                    ▼  LLM 抽取
输出：
{
  "case_name": "福州三坊七巷历史街区保护项目",
  "heritage_type": "历史街区",
  "protection_level": "国家级",
  "main_challenges": ["建筑老化", "商业化风险", "居民外迁"],
  "core_strategies": ["微更新", "功能植入", "社区参与"],
  "lessons": "需控制商业密度，保留原住民"
}
                    │
                    ▼  规划师审核 + GIS 数据补全
              完整案例入库
```

**关键约束**：LLM 抽取后**必须经规划师审核**才能入库——LLM 可能漏抽或误抽，文物保护领域不可冒险。这呼应 §6.6 的"人在环路"原则。

### 11.7 作用⑤：方案自然语言生成

CBR 引擎输出的是结构化改编结果（JSON），规划师难以直接阅读。LLM 把它转成自然语言方案：

```
CBR 输出（结构化）：
{
  "base_case": "BJ_798_2022",
  "adaptations": [
    {"rule": "规则2", "change": "增加数字展示模块", "reason": "新项目位于商圈"},
    {"rule": "规则4", "change": "数字地租比例 0.18→0.12", "reason": "数据活力较低"}
  ]
}
                    │
                    ▼  LLM 生成
自然语言方案：
"基于北京 798 艺术区的经验，建议采用微更新 + 文创植入策略。
 鉴于您的项目位于商圈，相比 798 案例，我们建议额外增加数字展示模块。
 数字地租社区返还比例建议从 798 的 18% 下调至 12%，因当前地块数据活力
 评估较低。需特别注意控制商业密度，避免文化失真。"
```

### 11.8 作用⑥：检索解释生成

CBR 能给出相似度分解（各维度得分），但规划师想看的是"人话解释"。LLM 把数值转成可读理由：

```
CBR 输出：
  Total_Sim = 0.82
  分解：Attr=0.90, Semantic=0.85, Spatial=0.75, Heritage=0.78

LLM 生成解释：
"推荐此案例，因为：
 1. 遗产类型和保护级别高度匹配（属性相似 0.90）
 2. 面临的挑战描述语义相近，都涉及'商业化风险'（语义 0.85）
 3. 空间距离约 3km，同属一个文化片区（空间 0.75）
 4. 活化利用模式一致，均采用文创植入（文物专属 0.78）
 主要差异：该案例面积比您项目大 1.5 倍，缓冲区已按比例缩放。"
```

### 11.9 端到端交互流程

把六个作用串起来，规划师的完整使用体验：

```
┌─────────────────────────────────────────────────────────────┐
│  规划师                    LLM 层               CBR+GIS 引擎 │
│                                                             │
│  ① 自然语言描述项目 ──▶ 解析为 case query ──▶ 检索 Top-K   │
│                                                             │
│  ② 看结果 + 追问   ──▶ 更新查询参数    ──▶ 重新检索       │
│                                                             │
│  ③ 选定方向        ──▶ 触发改编        ──▶ 规则改编+约束校验│
│                                                             │
│  ④ 读方案          ◀── 自然语言生成    ◀── 结构化改编结果  │
│                                                             │
│  ⑤ 看解释          ◀── 解释生成        ◀── 相似度分解     │
│                                                             │
│  ⑥ 反馈"这个好"    ──▶ 抽取结构化字段  ──▶ Retain 入库    │
│                                                             │
│  ⑦ 上传报告        ──▶ 自动抽取案例    ──▶ 待审核入库     │
└─────────────────────────────────────────────────────────────┘
```

**全程零表单**——规划师用自然语言完成"描述→检索→追问→决策→反馈"全流程。

### 11.10 LLM 的风险与约束

LLM 引入便利，也引入风险，必须用 CBR 的约束机制兜底：

| 风险 | 约束机制 |
|------|----------|
| LLM 编造字段值（如瞎编保护级别） | Function Calling 强制枚举值；未知字段留空而非编造 |
| LLM 生成的方案违规 | CBR 硬约束校验（保护红线）兜底，LLM 输出只作参考 |
| LLM 抽取案例有误 | 规划师审核后才入库（人在环路） |
| LLM 解释"过度合理化" | 解释必须基于 CBR 的相似度数值，不可自由发挥 |
| 地理编码错误 | LLM 只传 location_hint，由地图 API 精确编码 |

**核心原则**：**LLM 负责"翻译"和"表达"，CBR 负责"事实"和"约束"**。任何涉及保护标准、法规合规的判断，以 CBR 引擎为准，LLM 不可越权。

### 11.11 技术选型建议

| 用途 | 推荐模型 | 理由 |
|------|----------|------|
| 自然语言交互 + 方案生成 | Claude / GPT-4 级模型 | 中文理解强、Function Calling 稳定 |
| 语义嵌入 | BGE-large-zh / E5-large-zh | 中文文物领域表现好，可本地部署 |
| 案例抽取 | 同交互模型，配 Few-shot 示例 | 结构化抽取能力 |
| 本地部署备选 | Qwen / GLM 系列开源模型 | 涉密数据场景，数据不出域 |

**部署策略**：交互层可用云端 API（通用能力强）；嵌入模型建议本地部署（频繁调用 + 数据安全）；涉密场景全部本地化。

---

## 12. 开源 GIS + CBR 平台的互联实现  [远期]

> **MVP 收敛状态**：本章的 PostGIS + pgvector 数据层、GeoServer 服务层、QGIS 插件桌面端、CBRkit 算子层已在 MVP 中裁剪。MVP 实际为普通 PostgreSQL(JSONB 几何) + Shapely/geopy 算子 + Streamlit/Folium 展示（`docker-compose.yml` 仅含 db / api / web 三服务，无 geoserver）。本章保留为远期互联架构参考；GeoServer / QGIS 仅作为"对接既有规划院 CIM 工作台"的可选增强单独评估 ROI（见《整改 Plan》§三、建议 8）。

> §7 推荐了 CBR 框架，§10 选定了存储方案，但"CBR 引擎如何调用 GIS 算子""GIS 前端如何展示 CBR 结果"这两个工程问题尚未展开。本节给出具体的开源平台选型与五层互联实现方案，是系统落地的关键工程章节。

### 12.1 平台选型总览

#### 开源 GIS 平台

| 平台 | 层级 | 角色 | 选型理由 |
|------|------|------|----------|
| **PostGIS 3.x** | 数据层 | 空间数据库引擎 | PostgreSQL 扩展，原生支持空间索引（GiST）、空间算子（ST_DWithin/ST_Intersection）、坐标变换；与 §10.3 主库同库事务 |
| **GeoServer 2.x** | 服务层 | WMS/WFS/WCS 服务发布 | OGC 标准服务，把 PostGIS 数据发布为地图瓦片与矢量服务，供前端与 CBR 引擎调用 |
| **QGIS 3.x** | 桌面端 | 规划师工作台 + 二次开发 | 开源 GIS 桌面软件，支持 Python 插件，可直连 PostGIS；规划师在此查看/编辑案例、运行 CBR 检索 |
| **Folium / Leaflet.js** | Web 前端 | 交互式地图组件 | Python 友好（Folium），轻量级，适合在 Streamlit/Gradio 中嵌入 CBR 检索结果地图 |
| **Kepler.gl** | Web 前端 | 大规模地理可视化 | 支持海量点/线/面高性能渲染，适合展示案例库全局分布 |
| **Shapely 2.x** | 算子库 | Python 几何运算 | CBR 相似度函数的核心依赖，提供 Polygon 交集/并集/缓冲区计算 |
| **GeoPandas 0.14+** | 算子库 | 空间数据 DataFrame | Pandas 扩展，支持矢量列操作，简化批量 GIS 处理 |
| **pyproj** | 算子库 | 坐标变换 | CGCS2000→WGS84 等坐标系转换 |

#### 开源 CBR 平台

| 平台 | 角色 | 选型理由 |
|------|------|----------|
| **CBRkit**（https://github.com/wi2trier/cbrkit） | CBR 引擎主体 | 模块化 Python 工具包，支持自定义相似度函数（可嵌入 Shapely/GeoPandas）、改编规则、案例库管理；§7.1 首推 |
| **pgvector** | 向量检索 | PostgreSQL 扩展，与 PostGIS 同库，语义向量检索无需额外服务 |
| **FAISS**（备选） | 向量检索 | 规模超 10 万案例时替换 pgvector，更高性能 |

#### 选型决策矩阵

```
                    GIS 侧                    CBR 侧
                    ────────                  ────────
数据层      PostGIS ◀────────────────────▶ pgvector
              │  (同库事务，空间+向量统一存储)
              │
服务层      GeoServer ──WMS/WFS──▶ CBRkit 检索函数
              │                        │
              │                   Shapely/GeoPandas
              │                   (空间相似度算子)
              │                        │
桌面端      QGIS ──Python插件──▶ CBRkit API
              │
Web端    Folium/Leaflet ◀──JSON/GeoJSON── CBRkit 检索结果
```

### 12.2 互联实现：五层架构

CBR 与 GIS 的互联分五层，自底向上逐层封装：

```
┌──────────────────────────────────────────────────────────┐
│  第五层：Web 可视化层（Folium + Leaflet）                 │
│  CBR 检索结果 → GeoJSON → 地图叠加                        │
├──────────────────────────────────────────────────────────┤
│  第四层：桌面端层（QGIS Python 插件）                     │
│  规划师在 QGIS 中直接调用 CBR 检索                        │
├──────────────────────────────────────────────────────────┤
│  第三层：服务层（GeoServer + REST API）                   │
│  WMS/WFS 发布案例地图 / REST API 对外提供 CBR 服务        │
├──────────────────────────────────────────────────────────┤
│  第二层：算子层（Shapely + GeoPandas ← CBRkit）           │
│  CBRkit 相似度函数调用 GIS 算子                           │
├──────────────────────────────────────────────────────────┤
│  第一层：数据层（PostGIS + pgvector 同库）                │
│  空间几何 + 语义向量统一存储、统一事务                    │
└──────────────────────────────────────────────────────────┘
```

### 12.3 第一层：数据层互联（PostGIS + pgvector）

**核心思想**：空间数据和向量数据存同一个 PostgreSQL 数据库，用同一主键关联，确保事务一致性。

```sql
-- §10.3 已定义的 cases 表同时承载 GIS 几何与语义向量
-- 关键互联字段：
--   protection_boundary  GEOGRAPHY(POLYGON)  ← PostGIS 管理
--   text_embedding       vector(1024)        ← pgvector 管理
--   center_wgs84         GEOGRAPHY(POINT)    ← PostGIS 管理

-- 互联查询示例：空间过滤 + 向量近邻 在同一 SQL 中完成
SELECT case_id, case_name,
       ST_Distance(center_wgs84, ST_MakePoint(116.4, 39.9)::geography) AS dist_m,
       text_embedding <=> '[0.1, 0.2, ...]'::vector AS vector_dist
FROM cases
WHERE is_active = TRUE
  AND protection_level >= '市级'
  AND ST_DWithin(center_wgs84, ST_MakePoint(116.4, 39.9)::geography, 50000)  -- 50km 内
ORDER BY vector_dist ASC
LIMIT 20;
```

**互联关键点**：
- `ST_DWithin`（PostGIS 空间过滤）和 `<=>`（pgvector 向量距离）在**同一 SQL** 中执行
- 无需跨数据库 JOIN，无数据同步延迟
- 事务保证：案例入库时几何与向量同时写入，要么都成功要么都回滚

### 12.4 第二层：算子层互联（CBRkit ← Shapely/GeoPandas）

**核心思想**：CBRkit 的相似度函数直接 import Shapely/GeoPandas，在 Python 进程内调用 GIS 算子，无需跨服务调用。

```python
# cbr_gis_bridge.py — CBRkit 与 GIS 算子的桥接模块

from shapely.geometry import shape, Point
from shapely.ops import unary_union
import geopy.distance
from math import exp
import geopandas as gpd

def gis_spatial_similarity(gis_a: dict, gis_b: dict, sigma: float = 5000) -> float:
    """
    CBRkit 自定义相似度函数：调用 GIS 算子计算空间相似度。
    此函数注册到 CBRkit 的 similarity function registry。
    """
    # (a) 距离衰减 — geopy 计算椭球距离
    dist_m = geopy.distance.distance(
        (gis_a['center_wgs84'][1], gis_a['center_wgs84'][0]),
        (gis_b['center_wgs84'][1], gis_b['center_wgs84'][0])
    ).meters
    dist_score = exp(-dist_m / sigma)

    # (b) Polygon Jaccard — Shapely 计算面积重叠率
    poly_a = shape(gis_a['protection_boundary'])
    poly_b = shape(gis_b['protection_boundary'])
    intersection = poly_a.intersection(poly_b).area
    union = poly_a.union(poly_b).area
    jaccard = intersection / union if union > 0 else 0

    # (c) 缓冲区一致性
    buf_a = poly_a.buffer(gis_a['buffer_zone_m'])
    buf_b = poly_b.buffer(gis_b['buffer_zone_m'])
    buf_intersection = buf_a.intersection(buf_b).area
    buf_union = buf_a.union(buf_b).area
    buf_jaccard = buf_intersection / buf_union if buf_union > 0 else 0

    return 0.4 * dist_score + 0.35 * jaccard + 0.25 * buf_jaccard


def batch_spatial_similarity(query_gdf: gpd.GeoDataFrame,
                              candidates_gdf: gpd.GeoDataFrame) -> list:
    """
    批量空间相似度计算 — 用 GeoPandas 向量化加速。
    适合一次检索 Top-K 时的批量精算。
    """
    results = []
    for _, cand in candidates_gdf.iterrows():
        sim = gis_spatial_similarity(
            query_gdf.iloc[0]['gis_features'],
            cand['gis_features']
        )
        results.append((cand['case_id'], sim))
    return sorted(results, key=lambda x: -x[1])
```

**注册到 CBRkit**：

```python
# 在 CBRkit 配置中注册自定义 GIS 相似度函数
from cbrkit import sim

similarity_config = {
    "gis_features": sim.custom(gis_spatial_similarity),  # 注册 GIS 相似度
    "heritage_type": sim.jaccard(),                       # 内置 Jaccard
    "main_challenges": sim.embedding(model="bge-large-zh"),  # 语义相似度
    # ... 其他字段
}
```

**互联关键点**：
- CBRkit 的 `sim.custom()` 接口允许注册任意 Python 函数作为相似度度量
- Shapely/GeoPandas 在同进程内调用，**零网络开销**
- GeoPandas 的向量化操作可批量加速（比逐条循环快 10-50 倍）

### 12.5 第三层：服务层互联（GeoServer + REST API）

**核心思想**：GeoServer 把 PostGIS 案例数据发布为 OGC 标准服务（WMS/WFS），CBR 引擎通过 REST API 对外提供检索服务。两层服务独立部署、标准协议通信。

#### GeoServer 配置

```
1. 在 GeoServer 中添加 PostGIS 数据存储
   - Store Type: PostGIS
   - Host: localhost
   - Database: heritage_cbr
   - 表: cases (含 protection_boundary 列)

2. 发布 WMS/WFS 图层
   - 图层名: heritage:cases
   - 坐标系: EPSG:4326 (WGS84)
   - 样式: 按保护级别着色（国家级红/省级橙/市级黄）

3. 生成瓦片缓存（GeoWebCache）
   - 适合案例库全局分布图的快速浏览
```

#### CBR REST API 设计（FastAPI 实现）

```python
# cbr_api.py — CBR 引擎对外服务

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional
import asyncpg

app = FastAPI(title="HeritagePlan CBR API")

class CaseQuery(BaseModel):
    heritage_type: Optional[str] = None
    protection_level: Optional[str] = None
    main_challenges: Optional[list[str]] = None
    center_lon: Optional[float] = None
    center_lat: Optional[float] = None
    max_distance_km: float = 50.0
    top_k: int = 5

@app.post("/retrieve")
async def retrieve(query: CaseQuery):
    """CBR 检索：空间过滤 + 向量近邻 + 属性匹配"""
    conn = await asyncpg.connect(
        host="localhost", database="heritage_cbr", user="cbr"
    )

    # 构建 SQL：PostGIS 空间过滤 + pgvector 向量近邻
    sql = """
        SELECT case_id, case_name,
               ST_Distance(center_wgs84,
                   ST_MakePoint($1, $2)::geography) AS dist_m,
               case_json
        FROM cases
        WHERE is_active = TRUE
          AND ($3::text IS NULL OR protection_level = $3)
          AND ST_DWithin(center_wgs84,
               ST_MakePoint($1, $2)::geography, $4 * 1000)
        ORDER BY dist_m ASC
        LIMIT $5
    """
    rows = await conn.fetch(sql,
        query.center_lon, query.center_lat,
        query.protection_level, query.max_distance_km, query.top_k * 3
    )
    await conn.close()

    # 对粗筛结果调用 CBRkit 精算相似度
    from cbrkit import retrieve as cbr_retrieve
    results = cbr_retrieve(query.dict(), [dict(r) for r in rows],
                           similarity_config=similarity_config)

    return {"top_k": results[:query.top_k], "total_candidates": len(rows)}


@app.get("/cases/{case_id}/geojson")
async def get_case_geojson(case_id: str):
    """返回单个案例的 GeoJSON（供前端地图渲染）"""
    conn = await asyncpg.connect(
        host="localhost", database="heritage_cbr", user="cbr"
    )
    row = await conn.fetchrow(
        """SELECT case_id, case_name,
                  ST_AsGeoJSON(protection_boundary) as boundary,
                  ST_AsGeoJSON(center_wgs84) as center,
                  case_json
           FROM cases WHERE case_id = $1""", case_id)
    await conn.close()

    if not row:
        raise HTTPException(404, "Case not found")

    import json
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {"case_id": row['case_id'],
                          "case_name": row['case_name'],
                          **row['case_json']},
            "geometry": json.loads(row['boundary'])
        }]
    }
```

**互联关键点**：
- GeoServer 提供 WMS/WFS 给前端/QGIS 直接消费（地图渲染）
- CBR API 提供 `/retrieve` 给前端调用（检索逻辑）
- `/cases/{id}/geojson` 端点把 CBR 结果转为 GeoJSON，前端可直接用 Folium 渲染
- 两类服务共享同一个 PostGIS 数据库，数据一致

### 12.6 第四层：桌面端互联（QGIS Python 插件）

**核心思想**：开发 QGIS 插件，规划师在 QGIS 中选中一块区域，右键"CBR 检索相似案例"，插件调用 CBR API，结果直接叠加到 QGIS 图层。

```python
# heritage_cbr_plugin.py — QGIS 插件核心逻辑（简化版）

from qgis.PyQt.QtWidgets import QAction, QMessageBox
from qgis.core import QgsVectorLayer, QgsFeature, QgsGeometry
import requests

class HeritageCBRPlugin:
    def __init__(self, iface):
        self.iface = iface

    def initGui(self):
        self.action = QAction("CBR 检索相似案例", self.iface.mainWindow())
        self.action.triggered.connect(self.run_retrieval)
        self.iface.addToolBarIcon(self.action)

    def run_retrieval(self):
        # 1. 获取当前选中要素的几何
        layer = self.iface.activeLayer()
        selected = layer.selectedFeatures()
        if not selected:
            QMessageBox.warning(None, "提示", "请先选中一个保护范围")
            return
        feat = selected[0]
        centroid = feat.geometry().centroid().asPoint()

        # 2. 调用 CBR REST API
        resp = requests.post("http://localhost:8000/retrieve", json={
            "center_lon": centroid.x(),
            "center_lat": centroid.y(),
            "protection_level": feat["protection_level"],
            "top_k": 5
        })
        results = resp.json()["top_k"]

        # 3. 把检索结果作为新图层加载到 QGIS
        for i, case in enumerate(results):
            geojson_resp = requests.get(
                f"http://localhost:8000/cases/{case['case_id']}/geojson"
            )
            # 用 QGIS 内存图层加载 GeoJSON
            result_layer = QgsVectorLayer(
                f"Polygon?crs=EPSG:4326",
                f"CBR结果_{case['case_id']}", "memory"
            )
            # ... 添加要素到图层
            QgsProject.instance().addMapLayer(result_layer)

        QMessageBox.information(None, "完成",
            f"检索到 {len(results)} 个相似案例，已加载到地图")
```

**互联关键点**：
- QGIS 插件用 Python 开发，与 CBRkit 同语言生态
- 通过 HTTP REST 调用 CBR API，**松耦合**，CBR 引擎可独立升级
- 结果作为 QGIS 图层叠加，规划师可直接在熟悉的工作台中分析

### 12.7 第五层：Web 可视化互联（Folium + CBR API）

**核心思想**：Web 前端（Streamlit/Gradio）调用 CBR API 获取检索结果，用 Folium 渲染交互式地图。

```python
# app.py — Streamlit + Folium Web 前端

import streamlit as st
import folium
from streamlit_folium import st_folium
import requests

st.title("HeritagePlan CBR — 文物保护规划案例推理")

# 用户输入（可对接 §11 的 LLM 自然语言入口）
col1, col2 = st.columns(2)
with col1:
    lon = st.number_input("经度", value=116.48)
    lat = st.number_input("纬度", value=39.98)
with col2:
    level = st.selectbox("保护级别", ["国家级", "省级", "市级", "区级"])
    top_k = st.slider("返回案例数", 3, 10, 5)

if st.button("检索相似案例"):
    # 1. 调用 CBR API
    resp = requests.post("http://localhost:8000/retrieve", json={
        "center_lon": lon, "center_lat": lat,
        "protection_level": level, "top_k": top_k
    })
    cases = resp.json()["top_k"]

    # 2. 用 Folium 渲染地图
    m = folium.Map(location=[lat, lon], zoom_start=12)

    # 新项目位置（红色标记）
    folium.Marker([lat, lon], popup="新项目",
                  icon=folium.Icon(color="red", icon="star")
    ).add_to(m)

    # 历史案例保护范围（蓝色多边形）
    for case in cases:
        gj = requests.get(
            f"http://localhost:8000/cases/{case['case_id']}/geojson"
        ).json()
        folium.GeoJson(gj, name=f"{case['case_name']} (相似度:{case['sim']:.2f})",
                       style_function=lambda x: {
                           "fillColor": "blue", "color": "blue",
                           "fillOpacity": 0.2, "weight": 2
                       }).add_to(m)
        # 案例中心标记
        folium.Marker(
            [case['center_lat'], case['center_lon']],
            popup=f"{case['case_name']}\n相似度: {case['sim']:.2f}",
            icon=folium.Icon(color="blue", icon="info-sign")
        ).add_to(m)

    folium.LayerControl().add_to(m)
    st_folium(m, width=700, height=500)

    # 3. 展示案例详情表
    st.subheader("检索结果")
    for case in cases:
        with st.expander(f"{case['case_name']} — 相似度 {case['sim']:.2f}"):
            st.json(case)
```

**互联关键点**：
- CBR API 返回结构化 JSON + GeoJSON 端点，Folium 直接消费
- 新项目与历史案例在同一地图叠加，视觉直观
- LayerControl 允许规划师勾选/隐藏特定案例

### 12.8 互联数据流全景

把五层串起来，一次完整检索的数据流：

```
规划师
  │
  ├─[Web] Streamlit 输入坐标 → POST /retrieve
  │                                    │
  │  ┌─────────────────────────────────┘
  │  ▼
  │  CBR API (FastAPI)
  │  │
  │  │  ① SQL 粗筛
  │  ├──▶ PostGIS: ST_DWithin 空间过滤 (50km内)
  │  │                       + pgvector 向量近邻排序
  │  │                       ↓ 候选 50 条
  │  │
  │  │  ② CBRkit 精算
  │  ├──▶ CBRkit retrieve()
  │  │       ├─ gis_spatial_similarity() ← Shapely/GeoPandas
  │  │       ├─ sim.jaccard()            ← CBRkit 内置
  │  │       └─ sim.embedding()          ← BGE 模型
  │  │                       ↓ Top-5
  │  │
  │  │  ③ 结果转 GeoJSON
  │  └──▶ GET /cases/{id}/geojson
  │          ↓ ST_AsGeoJSON(protection_boundary)
  │
  ├─[Web] Folium 渲染 GeoJSON → 地图叠加
  │
  └─[QGIS] 插件调用同一 API → 图层叠加

GeoServer 同时把全量案例发布为 WMS 服务
  └─▶ QGIS / Web 可直接加载底图（不依赖 CBR API）
```

### 12.9 部署拓扑

```
┌─────────────────────────────────────────────┐
│              单机部署（原型期）               │
│                                             │
│  Docker Compose                             │
│  ├── db (PostgreSQL 15 + PostGIS 3 +        │
│  │        pgvector)                          │
│  ├── geoserver (GeoServer 2.x)              │
│  ├── cbr-api (FastAPI + CBRkit)             │
│  ├── web (Streamlit)                        │
│  └── llm-proxy (本地嵌入模型)                │
│                                             │
│  端口：5432 / 8080 / 8000 / 8501            │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│              集群部署（生产期）               │
│                                             │
│  ├── PG 主从集群 (PostGIS + pgvector)        │
│  ├── GeoServer 集群 (×2)                    │
│  ├── CBR API 集群 (×3, Nginx 负载均衡)      │
│  ├── FAISS 向量服务 (案例 > 10万时引入)      │
│  ├── Redis 缓存                             │
│  └── MinIO 对象存储 (规划图/PDF)             │
└─────────────────────────────────────────────┘
```

### 12.10 关键工程决策与权衡

| 决策点 | 选择 | 理由 | 替代方案 |
|--------|------|------|----------|
| 空间数据存储 | PostGIS（而非 shapefile） | 支持空间索引+SQL查询+事务 | GeoPackage（单文件，但不支持并发） |
| CBR-GIS 算子通信 | Python 进程内调用（而非微服务） | 零网络开销，Shapely 直调 | 拆独立 GIS 微服务（过度工程） |
| 案例地图服务 | GeoServer WMS/WFS | OGC 标准，QGIS 原生支持 | 直接 API 返回 GeoJSON（更轻量，但无标准服务） |
| 向量检索 | pgvector（而非 FAISS） | 与 PostGIS 同库，原型期免运维 | FAISS（>10万案例时迁移） |
| 前端地图 | Folium（而非 OpenLayers） | Python 生态，Streamlit 集成简单 | OpenLayers（功能更强但学习成本高） |
| CBR API 框架 | FastAPI（而非 Flask） | 异步、自动文档、类型校验 | Flask（同步，简单场景可用） |

### 12.11 互联实现的验证清单

| 验证项 | 方法 | 通过标准 |
|--------|------|----------|
| PostGIS 空间过滤 | `SELECT count(*) FROM cases WHERE ST_DWithin(...)` | 50km 内案例 < 1s 返回 |
| pgvector 向量检索 | `ORDER BY text_embedding <=> query_vec LIMIT 10` | 1 万案例 < 100ms |
| CBRkit 调用 Shapely | 单元测试 `test_gis_spatial_similarity()` | Jaccard/距离值正确 |
| CBR API /retrieve | curl POST 测试 | 返回 Top-K + 相似度分解 |
| GeoJSON 端点 | curl GET /cases/{id}/geojson | 合法 GeoJSON，QGIS 可加载 |
| Folium 渲染 | Streamlit 页面加载 | 地图显示新项目 + 历史案例叠加 |
| QGIS 插件 | 选中要素 → 右键检索 | 结果图层加载到 QGIS |
| GeoServer WMS | QGIS 添加 WMS 图层 | 案例底图正确渲染 |

### 12.12 五层互联的详细实现过程（操作手册）

> 本节是"从零搭建"的操作手册。按自底向上顺序，每一步标注所属层、前置依赖、操作命令、验证方法。完成全部 25 步后，五层互联系统即可运行。

#### 实施总览

```
阶段 A：环境准备（步骤 1-3）          ── 所有层的前置
阶段 B：第一层 数据层（步骤 4-8）      ── PostGIS + pgvector
阶段 C：第二层 算子层（步骤 9-12）     ── CBRkit + Shapely
阶段 D：第三层 服务层（步骤 13-17）    ── GeoServer + FastAPI
阶段 E：第四层 桌面端（步骤 18-21）    ── QGIS 插件
阶段 F：第五层 Web 可视化（步骤 22-25）── Streamlit + Folium
```

---

#### 阶段 A：环境准备

##### 步骤 1：创建项目目录结构

```bash
mkdir -p heritage-cbr/{db,api,web,qgis-plugin,geoserver,docker}
cd heritage-cbr
```

**目录用途**：

| 目录 | 内容 |
|------|------|
| `db/` | DDL 脚本、迁移脚本、种子数据 |
| `api/` | FastAPI + CBRkit 服务代码 |
| `web/` | Streamlit 前端代码 |
| `qgis-plugin/` | QGIS 插件代码 |
| `geoserver/` | GeoServer 配置与样式文件 |
| `docker/` | docker-compose.yml 与 Dockerfile |

##### 步骤 2：编写 docker-compose.yml

```yaml
# docker/docker-compose.yml
version: "3.9"

services:
  db:
    image: postgis/postgis:15-3.4
    container_name: heritage-db
    environment:
      POSTGRES_DB: heritage_cbr
      POSTGRES_USER: cbr
      POSTGRES_PASSWORD: cbr_dev_2026
    ports:
      - "5432:5432"
    volumes:
      - pg_data:/var/lib/postgresql/data
      - ../db/init:/docker-entrypoint-initdb.d  # 自动执行初始化脚本
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U cbr"]
      interval: 5s
      timeout: 3s
      retries: 10

  # pgvector 需要在 PostGIS 容器中编译安装
  # postgis/postgis 镜像不含 pgvector，需自定义 Dockerfile
  # 或使用 pgvector/pgvector:pg15 作为基础

  geoserver:
    image: kartoza/geoserver:2.23.0
    container_name: heritage-geoserver
    environment:
      GEOSERVER_ADMIN_USER: admin
      GEOSERVER_ADMIN_PASSWORD: geoserver
    ports:
      - "8080:8080"
    depends_on:
      db:
        condition: service_healthy
    volumes:
      - geoserver_data:/opt/geoserver/data_dir

  api:
    build:
      context: ../api
      dockerfile: Dockerfile
    container_name: heritage-api
    ports:
      - "8000:8000"
    depends_on:
      db:
        condition: service_healthy
    environment:
      DATABASE_URL: postgresql://cbr:cbr_dev_2026@db:5432/heritage_cbr

  web:
    build:
      context: ../web
      dockerfile: Dockerfile
    container_name: heritage-web
    ports:
      - "8501:8501"
    depends_on:
      - api
    environment:
      CBR_API_URL: http://api:8000

volumes:
  pg_data:
  geoserver_data:
```

##### 步骤 3：构建带 pgvector 的 PostGIS 镜像

```dockerfile
# db/Dockerfile
FROM postgis/postgis:15-3.4

# 编译安装 pgvector
RUN apt-get update && apt-get install -y git build-essential postgresql-server-dev-15 \
    && cd /tmp && git clone https://github.com/pgvector/pgvector.git \
    && cd pgvector && make && make install \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
```

```bash
cd docker
docker-compose build db
docker-compose up -d db
# 等待 10 秒让数据库初始化完成
sleep 10
docker-compose ps  # 确认 db 状态为 healthy
```

**验证**：
```bash
docker exec heritage-db psql -U cbr -d heritage_cbr -c "SELECT PostGIS_full_version();"
# 应输出版本信息

docker exec heritage-db psql -U cbr -d heritage_cbr -c "CREATE EXTENSION IF NOT EXISTS vector; SELECT extversion FROM pg_extension WHERE extname='vector';"
# 应输出 pgvector 版本号
```

---

#### 阶段 B：第一层 数据层（PostGIS + pgvector）

##### 步骤 4：编写 DDL 初始化脚本

```sql
-- db/init/01_schema.sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgvector;

-- 案例主表（§10.3 的精简版，含 GIS 几何与向量）
CREATE TABLE IF NOT EXISTS cases (
    case_id              TEXT PRIMARY KEY,
    case_name            TEXT NOT NULL,
    heritage_type        TEXT NOT NULL,
    protection_level     TEXT NOT NULL,
    main_challenges      JSONB NOT NULL DEFAULT '[]',
    core_strategies      JSONB NOT NULL DEFAULT '[]',
    case_json            JSONB NOT NULL,
    -- GIS 字段（PostGIS 管理）
    center_wgs84         GEOGRAPHY(POINT, 4326) NOT NULL,
    protection_boundary  GEOGRAPHY(POLYGON, 4326),
    buffer_zone_m        INTEGER DEFAULT 200,
    -- 向量字段（pgvector 管理）
    text_embedding       vector(1024),
    -- 元数据
    is_active            BOOLEAN DEFAULT TRUE,
    created_at           TIMESTAMPTZ DEFAULT NOW(),
    updated_at           TIMESTAMPTZ DEFAULT NOW()
);

-- 空间索引（GiST）
CREATE INDEX IF NOT EXISTS idx_cases_center
    ON cases USING GIST (center_wgs84);
CREATE INDEX IF NOT EXISTS idx_cases_boundary
    ON cases USING GIST (protection_boundary);

-- 向量索引（IVF-Flat，list=100 适合 1 万案例）
CREATE INDEX IF NOT EXISTS idx_cases_embedding
    ON cases USING ivfflat (text_embedding vector_cosine_ops)
    WITH (lists = 100);

-- 属性索引
CREATE INDEX IF NOT EXISTS idx_cases_heritage_type
    ON cases (heritage_type);
CREATE INDEX IF NOT EXISTS idx_cases_protection_level
    ON cases (protection_level);
CREATE INDEX IF NOT EXISTS idx_cases_active
    ON cases (is_active) WHERE is_active = TRUE;
```

```bash
# 脚本已挂载到 /docker-entrypoint-initdb.d，容器启动时自动执行
# 若容器已运行，手动执行：
docker exec -i heritage-db psql -U cbr -d heritage_cbr < db/init/01_schema.sql
```

**验证**：
```bash
docker exec heritage-db psql -U cbr -d heritage_cbr -c "\d cases"
# 应显示表结构，含 center_wgs84 (geography) 和 text_embedding (vector)
```

##### 步骤 5：插入种子案例数据

```sql
-- db/init/02_seed_cases.sql
-- 插入 3 个种子案例（§4 的简化版）
INSERT INTO cases (case_id, case_name, heritage_type, protection_level,
                   main_challenges, core_strategies, case_json,
                   center_wgs84, protection_boundary, buffer_zone_m)
VALUES
('BJ_798_2022', '北京798艺术区活化项目', '工业遗产', '国家级',
 '["功能衰退","商业化风险"]'::jsonb,
 '["微更新","文创植入","数字地租"]'::jsonb,
 '{"area_m2": 60000, "community_return_ratio": 0.18}'::jsonb,
 ST_MakePoint(116.4956, 39.9847)::geography,
 ST_GeomFromText('POLYGON((116.49 39.98, 116.50 39.98, 116.50 39.99, 116.49 39.99, 116.49 39.98))', 4326)::geography,
 200),

('FZ_3F7X_2019', '福州三坊七巷保护项目', '历史街区', '国家级',
 '["建筑老化","居民外迁","商业化风险"]'::jsonb,
 '["微更新","社区参与","功能植入"]'::jsonb,
 '{"area_m2": 40000, "community_return_ratio": 0.15}'::jsonb,
 ST_MakePoint(119.2965, 26.0795)::geography,
 ST_GeomFromText('POLYGON((119.29 26.07, 119.30 26.07, 119.30 26.08, 119.29 26.08, 119.29 26.07))', 4326)::geography,
 150),

('CD_KUANZHAI_2020', '成都宽窄巷子更新项目', '历史街区', '省级',
 '["建筑老化","商业化风险","资金不足"]'::jsonb,
 '["微更新","文旅融合","数字地租"]'::jsonb,
 '{"area_m2": 30000, "community_return_ratio": 0.12}'::jsonb,
 ST_MakePoint(104.0594, 30.6697)::geography,
 ST_GeomFromText('POLYGON((104.05 30.66, 104.06 30.66, 104.06 30.67, 104.05 30.67, 104.05 30.66))', 4326)::geography,
 100);

-- 暂不插入 text_embedding，步骤 12 中由嵌入模型生成
```

```bash
docker exec -i heritage-db psql -U cbr -d heritage_cbr < db/init/02_seed_cases.sql
```

**验证**：
```bash
docker exec heritage-db psql -U cbr -d heritage_cbr -c "SELECT case_id, case_name, heritage_type FROM cases;"
# 应显示 3 条案例
```

##### 步骤 6：验证空间过滤（PostGIS）

```bash
docker exec heritage-db psql -U cbr -d heritage_cbr -c "
SELECT case_id, case_name,
       ST_Distance(center_wgs84, ST_MakePoint(116.48, 39.98)::geography) AS dist_m
FROM cases
WHERE ST_DWithin(center_wgs84, ST_MakePoint(116.48, 39.98)::geography, 50000)
ORDER BY dist_m;
"
# 应返回 BJ_798_2022（约 1.5km），其余两条因距离 > 50km 不返回
```

##### 步骤 7：生成并写入语义向量

```python
# db/generate_embeddings.py — 为案例生成向量
import asyncpg
import asyncio
from sentence_transformers import SentenceTransformer

async def main():
    model = SentenceTransformer('BAAI/bge-large-zh')  # 1024 维

    conn = await asyncpg.connect(
        host='localhost', port=5432,
        database='heritage_cbr', user='cbr', password='cbr_dev_2026'
    )

    # 读取未生成向量的案例
    rows = await conn.fetch(
        "SELECT case_id, case_json->>'main_challenges' as text FROM cases WHERE text_embedding IS NULL"
    )

    for row in rows:
        # 用挑战描述生成向量（实际可用更多字段拼接）
        text = row['text'] or row['case_id']
        embedding = model.encode(text).tolist()

        await conn.execute(
            "UPDATE cases SET text_embedding = $1 WHERE case_id = $2",
            str(embedding), row['case_id']
        )
        print(f"  ✓ {row['case_id']}: 向量已生成")

    await conn.close()
    print(f"完成，共处理 {len(rows)} 条案例")

asyncio.run(main())
```

```bash
pip install sentence-transformers asyncpg
python db/generate_embeddings.py
```

##### 步骤 8：验证向量检索（pgvector）

```bash
docker exec heritage-db psql -U cbr -d heritage_cbr -c "
SELECT case_id, case_name,
       text_embedding <=> (SELECT text_embedding FROM cases WHERE case_id='BJ_798_2022')::vector AS dist
FROM cases
WHERE case_id != 'BJ_798_2022'
ORDER BY dist ASC;
"
# 应返回按语义相似度排序的结果
```

**阶段 B 完成标志**：PostGIS 空间过滤 + pgvector 向量检索均在同一 SQL 中可用。

---

#### 阶段 C：第二层 算子层（CBRkit + Shapely）

##### 步骤 9：创建 Python 虚拟环境与依赖

```bash
cd api
python -m venv venv
source venv/bin/activate

# requirements.txt
cat > requirements.txt << 'EOF'
cbrkit>=0.1.0
shapely>=2.0
geopandas>=0.14
geopy>=2.4
pyproj>=3.6
fastapi>=0.104
uvicorn>=0.24
asyncpg>=0.29
sentence-transformers>=2.2
EOF

pip install -r requirements.txt
```

##### 步骤 10：实现 GIS 相似度桥接模块

```python
# api/cbr_gis_bridge.py

from shapely.geometry import shape
import geopy.distance
from math import exp

def gis_spatial_similarity(gis_a: dict, gis_b: dict, sigma: float = 5000) -> float:
    """CBRkit 自定义相似度函数：调用 GIS 算子计算空间相似度"""

    # (a) 距离衰减
    dist_m = geopy.distance.distance(
        (gis_a['center_wgs84'][1], gis_a['center_wgs84'][0]),
        (gis_b['center_wgs84'][1], gis_b['center_wgs84'][0])
    ).meters
    dist_score = exp(-dist_m / sigma)

    # (b) Polygon Jaccard
    poly_a = shape(gis_a['protection_boundary'])
    poly_b = shape(gis_b['protection_boundary'])
    intersection = poly_a.intersection(poly_b).area
    union = poly_a.union(poly_b).area
    jaccard = intersection / union if union > 0 else 0

    # (c) 缓冲区一致性
    buf_a = poly_a.buffer(gis_a['buffer_zone_m'] / 111000)  # 度→米近似
    buf_b = poly_b.buffer(gis_b['buffer_zone_m'] / 111000)
    buf_intersection = buf_a.intersection(buf_b).area
    buf_union = buf_a.union(buf_b).area
    buf_jaccard = buf_intersection / buf_union if buf_union > 0 else 0

    return 0.4 * dist_score + 0.35 * jaccard + 0.25 * buf_jaccard
```

##### 步骤 11：编写单元测试验证算子

```python
# api/test_bridge.py
import pytest
from cbr_gis_bridge import gis_spatial_similarity

def test_identical_location():
    """相同位置应返回 1.0"""
    gis = {
        'center_wgs84': [116.49, 39.98],
        'protection_boundary': {
            'type': 'Polygon',
            'coordinates': [[[116.49, 39.98], [116.50, 39.98],
                             [116.50, 39.99], [116.49, 39.99], [116.49, 39.98]]]
        },
        'buffer_zone_m': 200
    }
    assert gis_spatial_similarity(gis, gis) == pytest.approx(1.0, abs=0.01)

def test_distant_location():
    """相距 1000km 应返回接近 0"""
    gis_a = {'center_wgs84': [116.49, 39.98], 'buffer_zone_m': 200,
             'protection_boundary': {'type': 'Polygon',
                'coordinates': [[[116.49,39.98],[116.50,39.98],[116.50,39.99],[116.49,39.99],[116.49,39.98]]]}}
    gis_b = {'center_wgs84': [121.47, 31.23], 'buffer_zone_m': 200,
             'protection_boundary': {'type': 'Polygon',
                'coordinates': [[[121.47,31.23],[121.48,31.23],[121.48,31.24],[121.47,31.24],[121.47,31.23]]]}}
    sim = gis_spatial_similarity(gis_a, gis_b)
    assert sim < 0.05  # 距离衰减后应接近 0
```

```bash
pytest test_bridge.py -v
# 两个测试应通过
```

##### 步骤 12：注册到 CBRkit 并验证检索

```python
# api/cbr_engine.py
from cbrkit import sim, retrieve
from cbr_gis_bridge import gis_spatial_similarity

# 相似度配置：GIS 自定义 + 内置函数混合
similarity_config = {
    "gis_features": sim.custom(gis_spatial_similarity),    # 第二层：GIS 算子
    "heritage_type": sim.equal(),                           # 属性相等
    "protection_level": sim.ordered(["区级","市级","省级","国家级"]),
    "main_challenges": sim.embedding(model="bge-large-zh"), # 语义向量
}

# 权重配置（§6.3.1）
weights = {
    "gis_features": 0.30,
    "heritage_type": 0.15,
    "protection_level": 0.10,
    "main_challenges": 0.25,
    # heritage_sim 0.20 由 case_json 内部字段计算
}

async def retrieve_cases(query: dict, candidates: list, top_k: int = 5):
    """CBRkit 检索入口"""
    result = await retrieve(
        casebase=candidates,
        query=query,
        similarity=similarity_config,
        weights=weights,
        top_k=top_k
    )
    return result
```

```python
# 快速验证脚本
# api/quick_test.py
import asyncio
from cbr_engine import retrieve_cases

query = {
    'heritage_type': '工业遗产',
    'protection_level': '市级',
    'main_challenges': ['功能衰退', '商业化风险'],
    'gis_features': {
        'center_wgs84': [116.48, 39.98],
        'protection_boundary': {'type': 'Polygon',
            'coordinates': [[[116.48,39.98],[116.49,39.98],[116.49,39.99],[116.48,39.99],[116.48,39.98]]]},
        'buffer_zone_m': 200
    }
}

candidates = [
    # 从数据库加载的案例列表（此处用 mock）
    {'case_id': 'BJ_798_2022', **query['gis_features'], 'heritage_type': '工业遗产',
     'protection_level': '国家级', 'main_challenges': ['功能衰退','商业化风险']},
    # ...
]

result = asyncio.run(retrieve_cases(query, candidates, top_k=3))
print(result)
```

```bash
python quick_test.py
# 应输出按相似度排序的案例列表
```

**阶段 C 完成标志**：CBRkit 能调用 Shapely GIS 算子完成混合相似度检索。

---

#### 阶段 D：第三层 服务层（GeoServer + FastAPI）

##### 步骤 13：启动 GeoServer 并配置数据存储

```bash
# GeoServer 已在 docker-compose 中启动
# 访问 http://localhost:8080/geoserver (admin/geoserver)

# 1. 添加数据存储
#    Stores → Add new store → PostGIS
#    - Host: db
#    - Port: 5432
#    - Database: heritage_cbr
#    - User: cbr
#    - Password: cbr_dev_2026

# 2. 发布图层
#    Layers → Add new resource
#    - Name: heritage:cases
#    - Title: 文物保护案例
#    - CRS: EPSG:4326
#    - 在 "Publishing" 标签页配置样式（按 protection_level 着色）

# 3. 验证 WMS 服务
curl "http://localhost:8080/geoserver/wms?service=WMS&version=1.1.1&request=GetCapabilities"
# 应返回 XML，包含 heritage:cases 图层
```

##### 步骤 14：实现 FastAPI 服务

```python
# api/main.py
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional
import asyncpg
import json

app = FastAPI(title="HeritagePlan CBR API")

DB_CONFIG = {
    "host": "localhost", "port": 5432,
    "database": "heritage_cbr", "user": "cbr", "password": "cbr_dev_2026"
}

class CaseQuery(BaseModel):
    heritage_type: Optional[str] = None
    protection_level: Optional[str] = None
    center_lon: Optional[float] = None
    center_lat: Optional[float] = None
    max_distance_km: float = 50.0
    top_k: int = 5

@app.post("/retrieve")
async def retrieve(query: CaseQuery):
    """CBR 检索：PostGIS 粗筛 → CBRkit 精算"""
    conn = await asyncpg.connect(**DB_CONFIG)

    # 第一阶段：PostGIS 空间粗筛
    rows = await conn.fetch("""
        SELECT case_id, case_name, heritage_type, protection_level,
               main_challenges, core_strategies, case_json,
               ST_Distance(center_wgs84,
                   ST_MakePoint($1, $2)::geography) AS dist_m,
               ST_AsGeoJSON(protection_boundary) AS boundary_geojson,
               ST_Y(center_wgs84::geometry) AS center_lat,
               ST_X(center_wgs84::geometry) AS center_lon,
               buffer_zone_m
        FROM cases
        WHERE is_active = TRUE
          AND ($3::text IS NULL OR protection_level = $3)
          AND ST_DWithin(center_wgs84,
               ST_MakePoint($1, $2)::geography, $4 * 1000)
        ORDER BY dist_m ASC
        LIMIT $5
    """, query.center_lon, query.center_lat,
        query.protection_level, query.max_distance_km, query.top_k * 5)

    await conn.close()

    # 第二阶段：CBRkit 精算（调用第二层的算子）
    from cbr_engine import retrieve_cases
    candidates = [dict(r) for r in rows]
    query_dict = query.dict()

    if candidates:
        results = await retrieve_cases(query_dict, candidates, query.top_k)
    else:
        results = []

    return {"top_k": results, "total_candidates": len(rows)}


@app.get("/cases/{case_id}/geojson")
async def get_case_geojson(case_id: str):
    """返回案例 GeoJSON（供前端地图渲染）"""
    conn = await asyncpg.connect(**DB_CONFIG)
    row = await conn.fetchrow("""
        SELECT case_id, case_name, case_json,
               ST_AsGeoJSON(protection_boundary) AS boundary,
               ST_Y(center_wgs84::geometry) AS lat,
               ST_X(center_wgs84::geometry) AS lon
        FROM cases WHERE case_id = $1
    """, case_id)
    await conn.close()

    if not row:
        raise HTTPException(404, "Case not found")

    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {
                "case_id": row['case_id'],
                "case_name": row['case_name'],
                **json.loads(row['case_json']) if row['case_json'] else {}
            },
            "geometry": json.loads(row['boundary']) if row['boundary'] else None
        }]
    }


@app.get("/health")
async def health():
    return {"status": "ok"}
```

##### 步骤 15：编写 API Dockerfile

```dockerfile
# api/Dockerfile
FROM python:3.11-slim

RUN apt-get update && apt-get install -y gcc libgeos-dev \
    && apt-get clean

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

##### 步骤 16：启动 API 服务

```bash
# 本地开发模式
cd api
uvicorn main:app --reload --port 8000

# 或 Docker 模式
cd docker
docker-compose up -d api
```

##### 步骤 17：验证服务层

```bash
# 健康检查
curl http://localhost:8000/health
# 应返回 {"status":"ok"}

# 检索测试
curl -X POST http://localhost:8000/retrieve \
  -H "Content-Type: application/json" \
  -d '{"center_lon": 116.48, "center_lat": 39.98, "protection_level": "国家级", "top_k": 3}'
# 应返回 Top-3 案例列表

# GeoJSON 端点
curl http://localhost:8000/cases/BJ_798_2022/geojson | python -m json.tool
# 应返回合法 GeoJSON

# GeoServer WMS 验证（在 QGIS 中添加 WMS 图层）
# URL: http://localhost:8080/geoserver/wms
# 应能加载 heritage:cases 图层
```

**阶段 D 完成标志**：REST API 可检索，GeoServer WMS 可渲染，GeoJSON 端点可用。

---

#### 阶段 E：第四层 桌面端（QGIS 插件）

##### 步骤 18：创建 QGIS 插件骨架

```bash
mkdir -p qgis-plugin/heritage_cbr
cd qgis-plugin/heritage_cbr
```

```python
# qgis-plugin/heritage_cbr/__init__.py
def classFactory(iface):
    from .main_plugin import HeritageCBRPlugin
    return HeritageCBRPlugin(iface)
```

```ini
# qgis-plugin/heritage_cbr/metadata.txt
[general]
name=HeritagePlan CBR
description=文物保护规划案例推理检索
version=0.1
qgisMinimumVersion=3.16
author=HeritagePlan Team
classifier=plugins
icon=icon.png
experimental=False

[dependencies]
```

##### 步骤 19：实现插件核心逻辑

```python
# qgis-plugin/heritage_cbr/main_plugin.py
from qgis.PyQt.QtWidgets import QAction, QMessageBox, QInputDialog
from qgis.PyQt.QtGui import QIcon
from qgis.core import QgsProject, QgsVectorLayer, QgsFeature, QgsGeometry
from qgis.core import QgsJsonUtils
import requests
import json

CBR_API = "http://localhost:8000"

class HeritageCBRPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None

    def initGui(self):
        self.action = QAction("CBR 检索相似案例", self.iface.mainWindow())
        self.action.triggered.connect(self.run_retrieval)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        self.iface.removeToolBarIcon(self.action)

    def run_retrieval(self):
        # 1. 获取选中要素
        layer = self.iface.activeLayer()
        if not layer:
            QMessageBox.warning(None, "提示", "请先选中一个保护范围图层")
            return
        selected = layer.selectedFeatures()
        if not selected:
            QMessageBox.warning(None, "提示", "请先在图层中选中一个要素")
            return

        feat = selected[0]
        centroid = feat.geometry().centroid().asPoint()

        # 2. 输入检索参数
        top_k, ok = QInputDialog.getInt(
            None, "CBR 检索", "返回案例数：", 5, 1, 20
        )
        if not ok:
            return

        # 3. 调用 CBR API
        try:
            resp = requests.post(f"{CBR_API}/retrieve", json={
                "center_lon": centroid.x(),
                "center_lat": centroid.y(),
                "top_k": top_k
            }, timeout=10)
            resp.raise_for_status()
            cases = resp.json().get("top_k", [])
        except Exception as e:
            QMessageBox.critical(None, "错误", f"API 调用失败：{e}")
            return

        # 4. 加载结果到 QGIS
        result_group = QgsProject.instance().layerTreeRoot().insertGroup(
            0, "CBR 检索结果"
        )

        for case in cases:
            case_id = case.get("case_id", "unknown")
            # 获取 GeoJSON
            gj_resp = requests.get(f"{CBR_API}/cases/{case_id}/geojson")
            gj = gj_resp.json()

            # 创建内存图层
            layer_name = f"案例_{case_id}"
            mem_layer = QgsVectorLayer(
                "Polygon?crs=EPSG:4326", layer_name, "memory"
            )
            provider = mem_layer.dataProvider()

            # 添加字段
            from qgis.PyQt.QtCore import QVariant
            provider.addAttributes([
                QgsField("case_id", QVariant.String),
                QgsField("case_name", QVariant.String),
                QgsField("similarity", QVariant.Double)
            ])
            mem_layer.updateFields()

            # 添加要素
            feat = QgsFeature()
            feat.setFields(provider.fields())
            feat.setAttribute("case_id", case_id)
            feat.setAttribute("case_name", case.get("case_name", ""))
            feat.setAttribute("similarity", case.get("similarity", 0))

            geom = QgsJsonUtils.geometryFromGeoJson(
                gj["features"][0]["geometry"]
            )
            feat.setGeometry(geom)
            provider.addFeature(feat)

            mem_layer.updateExtents()
            QgsProject.instance().addMapLayer(mem_layer, False)
            result_group.addLayer(mem_layer)

        QMessageBox.information(
            None, "完成",
            f"检索到 {len(cases)} 个相似案例，已加载到 'CBR 检索结果' 组"
        )
```

##### 步骤 20：安装插件到 QGIS

```bash
# 方式一：软链接到 QGIS 插件目录
ln -s $(pwd)/qgis-plugin/heritage_cbr \
      ~/Library/Application\ Support/QGIS/QGIS3/profiles/default/python/plugins/heritage_cbr

# 方式二：打包 zip 后通过 QGIS 插件管理器安装
cd qgis-plugin
zip -r heritage_cbr.zip heritage_cbr/
# QGIS → 插件 → 管理并安装插件 → 从 ZIP 安装
```

##### 步骤 21：验证桌面端

```
1. 打开 QGIS
2. 插件 → 管理并安装插件 → 确认 HeritagePlan CBR 已启用
3. 添加 PostGIS 图层（cases 表）或加载一个保护范围 shapefile
4. 选中一个要素
5. 点击工具栏 "CBR 检索相似案例" 图标
6. 输入返回案例数 → 确定
7. 验证："CBR 检索结果" 组下出现新图层，包含检索到的案例多边形
```

**阶段 E 完成标志**：在 QGIS 中选中要素可触发 CBR 检索，结果作为图层叠加显示。

---

#### 阶段 F：第五层 Web 可视化（Streamlit + Folium）

##### 步骤 22：编写 Web 前端

```python
# web/app.py
import streamlit as st
import folium
from streamlit_folium import st_folium
import requests

st.set_page_config(page_title="HeritagePlan CBR", layout="wide")
st.title("HeritagePlan CBR — 文物保护规划案例推理")

CBR_API = "http://localhost:8000"

# 侧边栏：检索参数
with st.sidebar:
    st.header("检索参数")
    lon = st.number_input("项目经度", value=116.48, format="%.4f")
    lat = st.number_input("项目纬度", value=39.98, format="%.4f")
    level = st.selectbox("保护级别", ["", "国家级", "省级", "市级", "区级"])
    htype = st.selectbox("遗产类型", ["", "工业遗产", "传统民居", "古建筑群", "历史街区"])
    max_dist = st.slider("最大搜索半径(km)", 10, 200, 50)
    top_k = st.slider("返回案例数", 3, 10, 5)
    search = st.button("🔍 检索相似案例")

# 主区域：地图 + 结果
col_map, col_info = st.columns([3, 2])

if search:
    with st.spinner("检索中..."):
        resp = requests.post(f"{CBR_API}/retrieve", json={
            "center_lon": lon, "center_lat": lat,
            "protection_level": level or None,
            "heritage_type": htype or None,
            "max_distance_km": max_dist, "top_k": top_k
        }, timeout=15)
        cases = resp.json().get("top_k", [])

    if not cases:
        st.warning("未找到相似案例，请扩大搜索半径或调整筛选条件")
    else:
        # 地图渲染
        with col_map:
            m = folium.Map(location=[lat, lon], zoom_start=12)

            # 新项目（红色星标）
            folium.Marker([lat, lon], popup="📍 新项目",
                icon=folium.Icon(color="red", icon="star")
            ).add_to(m)

            # 历史案例（蓝色多边形 + 标记）
            for case in cases:
                case_id = case.get("case_id")
                sim = case.get("similarity", 0)
                name = case.get("case_name", case_id)

                # 获取 GeoJSON
                gj = requests.get(f"{CBR_API}/cases/{case_id}/geojson").json()

                folium.GeoJson(gj, name=f"{name} (相似度:{sim:.2f})",
                    style_function=lambda x: {
                        "fillColor": "blue", "color": "blue",
                        "fillOpacity": 0.15, "weight": 2
                    }).add_to(m)

                c_lat = case.get("center_lat", 0)
                c_lon = case.get("center_lon", 0)
                folium.Marker([c_lat, c_lon],
                    popup=f"{name}\n相似度: {sim:.2f}",
                    icon=folium.Icon(color="blue", icon="info-sign")
                ).add_to(m)

            folium.LayerControl().add_to(m)
            st_folium(m, width=600, height=500)

        # 结果详情
        with col_info:
            st.subheader(f"检索结果（{len(cases)} 个）")
            for i, case in enumerate(cases, 1):
                sim = case.get("similarity", 0)
                name = case.get("case_name", case.get("case_id"))
                with st.expander(f"#{i} {name} — 相似度 {sim:.2f}"):
                    st.json(case)

else:
    with col_map:
        st.info("点击左侧'检索相似案例'开始")
    with col_info:
        st.markdown("""
        **使用说明**：
        1. 在左侧输入新项目坐标和筛选条件
        2. 点击"检索相似案例"
        3. 地图上红色标记为新项目，蓝色区域为匹配的历史案例
        4. 点击案例名称查看详情
        """)
```

##### 步骤 23：编写 Web Dockerfile

```dockerfile
# web/Dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
```

```txt
# web/requirements.txt
streamlit>=1.28
folium>=0.15
streamlit-folium>=0.17
requests>=2.31
```

##### 步骤 24：启动 Web 服务

```bash
# 本地开发模式
cd web
pip install -r requirements.txt
streamlit run app.py --server.port 8501

# 或 Docker 模式
cd docker
docker-compose up -d web
```

##### 步骤 25：验证 Web 可视化

```
1. 打开浏览器访问 http://localhost:8501
2. 在左侧输入：经度 116.48，纬度 39.98，保护级别 国家级
3. 点击"检索相似案例"
4. 验证：
   ✓ 地图正确显示，红色标记为新项目位置
   ✓ 蓝色多边形为匹配的历史案例保护范围
   ✓ 右侧显示案例列表，含相似度分数
   ✓ 点击案例名称可展开详情
   ✓ 地图右上角图层控制可切换案例显示
```

**阶段 F 完成标志**：Web 页面能完成检索全流程，地图叠加展示结果。

---

#### 全链路验证清单

完成全部 25 步后，执行以下端到端验证：

| # | 验证项 | 操作 | 预期结果 |
|---|--------|------|----------|
| 1 | 数据层 | `psql` 执行空间+向量混合查询 | 同一 SQL 返回结果 |
| 2 | 算子层 | `pytest test_bridge.py` | 2 个测试通过 |
| 3 | 服务层-API | `curl POST /retrieve` | 返回 Top-K JSON |
| 4 | 服务层-GeoJSON | `curl GET /cases/{id}/geojson` | 合法 GeoJSON |
| 5 | 服务层-GeoServer | QGIS 添加 WMS 图层 | 案例底图渲染 |
| 6 | 桌面端 | QGIS 选中要素→点击 CBR 插件 | 结果图层叠加 |
| 7 | Web 端 | 浏览器输入坐标→检索 | 地图 + 列表展示 |
| 8 | 全链路 | Web 检索 → API → DB → CBRkit → GeoJSON → Folium | 端到端 < 2s |

#### 实施时间线建议

| 阶段 | 步骤 | 预估工作量 |
|------|------|------------|
| A 环境准备 | 1-3 | 0.5 天 |
| B 数据层 | 4-8 | 1 天 |
| C 算子层 | 9-12 | 1.5 天 |
| D 服务层 | 13-17 | 2 天 |
| E 桌面端 | 18-21 | 2 天 |
| F Web 可视化 | 22-25 | 1.5 天 |
| **合计** | **25 步** | **约 8.5 天** |

---

## 13. P1 文档整改：可执行公式与质量评分算法

> 本节落实《整改 Plan》§四遗留项，把 §2.2 改编规则中"数字地租""C×W 评估""New_Ratio"以及 §10.9 中仅列字段未给算法的 `quality_score` 补成可执行公式、输入字段与标定样本。代码侧可直接照此实现。

### 13.1 数字地租返还比例调整（规则4 可执行化）

#### 公式

```
New_Ratio = Base_Ratio × (D_new / D_hist) × α × β
```

#### 输入字段

| 字段 | 来源 | 类型 | 说明 |
|------|------|------|------|
| `Base_Ratio` | 历史案例 `case_json.community_return_ratio` | float [0,1] | 检索到的 Top-1 案例的社区返还比例 |
| `D_new` | 新项目 GIS 数据 + 规划输入 | float ≥ 0 | 新项目"数据活力指数"，见 §13.1.1 |
| `D_hist` | 历史案例 `case_json.data_vitality` | float ≥ 0 | 历史案例入库时记录的数据活力指数 |
| `α` | 规划师手动调整 | float [0.8, 1.2] | 调整系数，默认 1.0 |
| `β` | 政策环境 | float [0.9, 1.1] | 政策激励因子（鼓励返还时 1.1，限制时 0.9） |

#### 13.1.1 数据活力指数 D 的计算

```
D = 0.3 × P_density + 0.3 × T_flow + 0.2 × I_coverage + 0.2 × D_asset
```

| 子项 | 来源 | 归一化方式 |
|------|------|------------|
| `P_density` | 新项目缓冲区内 POI 密度（个/km²） | min(P / 500, 1.0) |
| `T_flow` | 缓冲区内日均人流量估算（人次/日） | min(T / 50000, 1.0) |
| `I_coverage` | 5G/物联网覆盖率 | 直接取值 [0,1] |
| `D_asset` | 已有数字资产（数字孪生模型、BIM 等）完备度 | 人工评级 0/0.5/1.0 |

#### 标定样本

以北京 798 艺术区为标定基准（`D_hist = 0.72`，`Base_Ratio = 0.18`）：

| 新项目场景 | D_new | D_new/D_hist | α | β | New_Ratio |
|------------|-------|-------------|-----|-----|-----------|
| 核心商圈旁老厂房 | 0.85 | 1.18 | 1.0 | 1.0 | 0.18 × 1.18 = **0.212** |
| 远郊工业遗址 | 0.35 | 0.49 | 1.0 | 1.0 | 0.18 × 0.49 = **0.088** |
| 政策鼓励区 | 0.65 | 0.90 | 1.0 | 1.1 | 0.18 × 0.90 × 1.1 = **0.178** |
| 规划师保守偏好 | 0.72 | 1.00 | 0.8 | 1.0 | 0.18 × 1.00 × 0.8 = **0.144** |

#### 约束

- `New_Ratio` 钳位到 [0.05, 0.30]：下限保障社区最低收益，上限防止过度商业化
- 若 `D_new < 0.20`（数据活力极低），直接返回 0.05 并提示"数据活力不足，建议先做数字化基础设施"

### 13.2 C×W 评估（Revise 阶段可执行化）

#### 公式

```
W = C × W_factor
```

其中：
- `C` = 方案完整度（Completeness），衡量方案是否覆盖必要模块
- `W_factor` = 思想先进性因子（Wisdom factor），衡量方案是否融入数实耦合/人本理念

#### 13.2.1 方案完整度 C

```
C = (Σ M_i) / N,  i = 1..N
```

| 模块 M_i | 判定条件 | 分值 |
|-----------|----------|------|
| M1 保护范围界定 | `protection_boundary` 非空 | 0/1 |
| M2 缓冲区设定 | `buffer_zone_m` > 0 | 0/1 |
| M3 功能定位 | `core_strategies` 至少 1 项 | 0/1 |
| M4 数字技术方案 | `wisdom_tech` 至少 1 项 | 0/1 |
| M5 社区收益机制 | `community_return_ratio` > 0 | 0/1 |
| M6 风险预案 | `risk_mitigation` 至少 1 项 | 0/1 |

`N = 6`（MVP 阶段），`C ∈ [0, 1]`

#### 13.2.2 思想先进性因子 W_factor

```
W_factor = 0.4 × R_digital + 0.35 × R_human + 0.25 × R_sustain
```

| 子项 | 判定条件 | 分值 |
|------|----------|------|
| `R_digital` | 方案含"数字孪生"或"AR/VR"或"数字地租" | 0/0.5/1.0（0=无，0.5=部分，1.0=深度） |
| `R_human` | 方案含"社区参与"或"公众协商"或"居民返还" | 0/0.5/1.0 |
| `R_sustain` | 方案含"生态修复"或"低碳"或"可持续运营" | 0/0.5/1.0 |

#### 标定样本

| 方案 | C | W_factor | W = C×W_factor | 判定 |
|------|---|----------|----------------|------|
| 798 完整方案（6模块全有，数字+社区+可持续） | 1.0 | 1.0 | **1.0** | 通过 |
| 远郊仅保护无活化 | 0.33 | 0.0 | **0.0** | W<1，需改进 |
| 有文创无数字无社区 | 0.67 | 0.0 | **0.0** | W<1，建议补数字+社区模块 |
| 有数字+社区无可持续 | 0.83 | 0.75 | **0.62** | W<1，建议补可持续 |

#### 告警规则

- `W < 1.0`：系统提示"方案先进性不足"，并列出缺失模块
- `W < 0.5`：系统提示"方案严重不足，建议回溯检索更优案例"
- `W ≥ 1.0`：通过，进入 Retain 候选

### 13.3 quality_score 具体算法

#### 公式

```
quality_score = 0.3 × C_data + 0.25 × C_review + 0.25 × C_outcome + 0.2 × C_freshness
```

#### 13.3.1 数据完整性 C_data

```
C_data = (Σ F_i) / K,  i = 1..K
```

| 必填字段 F_i | 权重说明 |
|---------------|----------|
| `protection_boundary` 非空 | 几何是空间检索前提 |
| `main_challenges` 至少 1 项 | 语义检索前提 |
| `core_strategies` 至少 1 项 | 改编规则前提 |
| `case_json.community_return_ratio` 有值 | 遗产相似度前提 |
| `case_json.area_m2` > 0 | 规模改编前提 |
| `buffer_zone_m` > 0 | 空间相似度前提 |

`K = 6`，`C_data ∈ [0, 1]`

#### 13.3.2 评审分 C_review

```
C_review = avg(review_scores) / 5.0
```

- `review_scores`：由 ≥ 2 位规划师各打 1-5 分取平均
- 入库时若无评审，`C_review = 0.5`（默认中性分），待评审后更新

#### 13.3.3 实施效果 C_outcome

```
C_outcome = 0.5 × S_status + 0.5 × S_feedback
```

| 子项 | 取值 |
|------|------|
| `S_status` | 已落地=1.0 / 实施中=0.7 / 规划审批中=0.4 / 仅方案=0.2 |
| `S_feedback` | 运营良好=1.0 / 一般=0.6 / 未知=0.5 / 负面=0.0 |

#### 13.3.4 时效性 C_freshness

```
C_freshness = max(0, 1 - (Y_now - Y_case) / 10)
```

- `Y_now`：当前年份
- `Y_case`：案例完成年份（`case_json.completion_year`）
- 超过 10 年的案例 `C_freshness = 0`，需重新评审或标注 `policy_stale`

#### 标定样本

| 案例 | C_data | C_review | C_outcome | C_freshness | quality_score |
|------|--------|----------|-----------|-------------|---------------|
| 798（2022，全字段，评审4.5，已落地运营良好） | 1.0 | 0.9 | 1.0 | 0.9 | **0.30+0.225+0.25+0.18 = 0.955** |
| 三坊七巷（2019，缺2字段，评审4.0，已落地一般） | 0.67 | 0.8 | 0.8 | 0.6 | **0.20+0.20+0.20+0.12 = 0.72** |
| 某远郊仅方案（2024，缺4字段，无评审，仅方案） | 0.33 | 0.5 | 0.1 | 1.0 | **0.10+0.125+0.05+0.20 = 0.475** |

#### 检索降权规则

- `quality_score < 0.4`：检索结果标注"低质量"，相似度 × 0.5 惩罚
- `quality_score < 0.2`：不进入检索候选池
- `quality_score ≥ 0.8`：可标记为"标杆案例"，检索时优先展示

### 13.4 实现位置与落地状态（V1.9 已落地）

| 公式 | 代码位置 | 实现状态 | 对外端点 |
|------|----------|----------|----------|
| 数字地租 New_Ratio | `api/adaptation_rules.py` | 已实现（V1.9） | `POST /adapt/return-ratio`、`POST /adapt/data-vitality` |
| C×W 评估 | `api/revise_evaluator.py` | 已实现（V1.9） | `POST /revise/evaluate` |
| quality_score | `api/quality_scorer.py`（写入新列 `composite_quality_score`） | 已实现（V1.9） | `POST /quality/score`、`GET /quality/recompute-all` |

> 注意：原 1–5 的 `quality_score` 列仍保留，仅供 `strategy/case_freshness` 的 quality_boost 使用；§13.3 的 0–1 综合分写入新列 `composite_quality_score`（见 `db/init/07_composite_quality.sql`），二者互不干扰。检索降权由 `similarity_config.ENABLE_QUALITY_DOWNWEIGHT` 控制（默认关闭，需先经 `/quality/recompute-all` 回填该列）。单元校验见 `api/test_formulas.py`，四类场景全部对齐公式。

#### §13.4.1 文档标定勘误（doc 表中间值四舍五入导致）

| 公式 | doc 表值 | 忠实公式值 | 说明 |
|------|----------|------------|------|
| New_Ratio 远郊工业遗址 | 0.088 | 0.087 | doc 用四舍五入的 `D_new/D_hist=0.49` 中间值；精确值 0.4861 |
| New_Ratio 政策鼓励区 | 0.178 | 0.179 | doc 用四舍五入的 `0.90`；精确值 0.9028 |
| quality_score 远郊仅方案 | 0.475 | 0.4625 | doc 用 `C_outcome=0.1`（隐含 feedback=负面）；按 §13.3.3 映射（仅方案+未知反馈）得 `C_outcome=0.35` |

以上三处为文档算术笔误，代码一律按公式忠实实现；`api/test_formulas.py` 已对公式值做断言校验。

---

## 14. Tier 1 / Tier 2 工程能力详解（V1.9 补专章）

> MVP 收敛后，系统在手写两阶段检索之外，已落地一批从五层架构移植并加以简化的工程能力，分为 **Tier 1（检索 / 推理增强）** 与 **Tier 2（治理 / 可观测）**。本章是 V1.8.4「代码已具备、文档原未描述的能力」的正式展开。
>
> 设计原则：全部能力在 `api/similarity_config.py` 以单开关启用 / 停用，**默认全开（权限检查除外）且互不耦合**——关闭任一不影响 `/retrieve` 主链路；任何字段缺失均按中性值兜底，保证向后兼容。

### 14.1 能力总览

| 能力 | 模块 | 配置开关 | 对外端点 |
|------|------|----------|----------|
| 冷启动判定 | `strategy/cold_start.py` | `ENABLE_COLD_START_CHECK` | `POST /cold-start` |
| 案例新鲜度衰减 | `strategy/case_freshness.py` | `ENABLE_FRESHNESS_DECAY` | （`/retrieve` 阶段二内部） |
| 参数比例改编器 | `core/adaptation_mapper.py` | `ENABLE_ADAPTATION` | `POST /adapt` |
| 修订校验与自动修正 | `core/revision_engine.py` | `ENABLE_REVISION` | `POST /revise` |
| 审计（链式哈希） | `audit/` | `ENABLE_AUDIT` | `GET /audit/recent`、`/audit/verify`、`/audit/stats` |
| 权限检查 | `audit/permissions.py` | `ENABLE_PERMISSION_CHECK`（默认关） | — |
| 检索计数反馈环 | `main.py` | `ENABLE_AUTO_RETRIEVAL_COUNT` | （`/retrieve` 内部） |
| 子条目检索 | `sub_item_retrieval.py` | `ENABLE_SUB_ITEM_RETRIEVAL` | `POST /sub-items/retrieve`、`GET /cases/{id}/sub-items`、`POST /sub-items` |
| 采纳追踪 | `adoption_tracker.py` | `ENABLE_ADOPTION_TRACKER` | `POST /adoption/record`、`GET /adoption/stats/{id}`、`GET /adoption/recent` |
| 质量降权 | `quality_scorer.py` | `ENABLE_QUALITY_DOWNWEIGHT`（默认关） | （`/retrieve` 内部，§13.3.4） |

### 14.2 冷启动判定（Tier 1）

目的：案例库规模或类型覆盖度不足时，自动降级检索模式，避免向规划师返回不可靠的相似案例。由 `HeritageColdStartManager.assess_coverage_async` 返回 `CoverageAssessment`。

阶段判定（阈值见 `ColdStartManager.THRESHOLDS`）：

- `RULES_ONLY`：全局案例 < 50，检索不可靠，退回规则引擎（相似度阈值 0.85，置信度 low）
- `DEGRADED_B`：同类型 < 2 或全局 < 20，覆盖严重不足，建议跨类型迁移 + 阈值下调至 0.65
- `DEGRADED_A`：同类型 < 5 或全局 < 50，覆盖一般，混合检索 + 规则兜底，阈值 0.70
- `NORMAL`：覆盖达标，标准 CBR 检索，阈值 0.75

跨类型迁移：`HERITAGE_TYPE_MIGRATION_MATRIX` 给出「工业遗产 / 历史街区 / 传统民居 / 古建筑群」两两可迁移权重（缺省 0.15，同群组如历史街区↔传统民居为 0.80）。端点 `POST /cold-start` 返回 `system_mode`、类型 / 等级覆盖度、`retrieval_threshold`、`confidence_level`、`recommended_strategy`。`/retrieve` 带 `include_cold_start=true` 时自动评估；`ENABLE_AUTO_COLD_GUARD=true`（默认关）时阶段一半径随模式放大（DEGRADED_A ×1.5、DEGRADED_B ×2）。

### 14.3 案例新鲜度衰减（Tier 1）

`CaseFreshnessDecay` 在 `/retrieve` 阶段二对每候选乘 `freshness = time_factor × adoption_factor × quality_factor`（约 [0.27, 1.25]）：

- `time_factor`：指数半衰期 5 年（`2^(-age/5)`），下限 0.3
- `adoption_factor`：`retrieval_count < 3` 不惩罚；`adoption_rate < 0.1 → 0.7`，`< 0.3 → 0.85`，否则 1.0
- `quality_factor`：`verified=True` 时 `1.0 + (quality_score-3.0)×0.1`（上限 1.25）；未审 0.9；pending 1.0

任一 `meta` 字段缺失 → 对应因子取 1.0（中性），保证向后兼容。该系数作用于相似度总分，使过老 / 低使用率 / 未审核案例在精排时自动降权。

### 14.4 参数比例改编器（Tier 1，Reuse）

`AdaptationMapper.adapt` 对 `/retrieve` top-1 的 `review_items` / `lessons_learned` 按参数差异做改编，输出 `AdaptedSuggestion`（含改编值、策略、置信度、是否需人工复核）。策略含 `PROPORTIONAL`（按参考参数比缩放，受法规底限 / 上限约束）、`ABSOLUTE`（保持原值）、`RULE_BOUND`（钳到法规底限，如绿地率 ≥ 30%）、`EXPERT_OVERRIDE`、`NO_ADAPTATION`。规则底限见 `AdaptationRule` 列表（退线 ≥ 10m、建筑间距 ≥ 13m 等）。置信度 < 0.7 或 new/历史 参数差异 > 50% 时标记 `requires_human_review`。端点 `POST /adapt` 输入 `new_case` + `matched_case`，返回改编建议列表。

### 14.5 修订校验与自动修正（Tier 1，Revise）

`RevisionEngine.revise` 对 §14.4 产出逐条做三层校验：

1. 法规底限：改编值低于 `MIN_REQUIREMENTS`（退线 10 / 消防间距 6 / 日照 2 / 绿地率 0.30）时 **自动修正** 为 `≥min`，`action_required=自动修正`
2. 合理值域：超出 `REASONABLE_RANGES`（退线 [0,100]、建筑高度 [3,500]、容积率 [0.1,15]、停车位 [0,10000]）标记 `需人工判断`
3. 组合约束：超高层（>100m）+ 高密度（>35%）+ 退线调整 → 标记 `需人工判断`（建议评估消防救援面）

端点 `POST /revise` 接收 `/adapt` 输出，返回每条 `original_suggestion` / `revised_suggestion` / `revision_type` / `action_required`。`regulatory_checker` 暂未引入（置 None，仅走硬编码规则）。

### 14.6 审计（Tier 2）

`AuditLogger` 采用 **链式哈希 + append-only**：每条日志写入 `entry_hash`（含前一条哈希），`/audit/verify` 可验证整表链完整性，任何篡改都会破坏链。`audit_decorator` 自动捕获 `user_id` / `ip_address` / 入参 / 结果 / 异常并写入。端点：`GET /audit/recent`（按事件类型 / 条数）、`GET /audit/verify`（链完整性）、`GET /audit/stats`（近 7 天聚合）。与 §13.4 `quality_score` 的 1–5 列无关，仅使用 `cases.quality_score` 作为 freshness 输入。

### 14.7 权限检查（Tier 2，默认关）

`ENABLE_PERMISSION_CHECK` 默认 `False`（保持向后兼容）。`UserRole` / `check_permission` 提供角色分级；开启后端点按角色鉴权。当前 MVP 不强制鉴权，预留给对接规划院统一身份认证。

### 14.8 检索计数反馈环（Tier 2）

`ENABLE_AUTO_RETRIEVAL_COUNT`（默认开）：`/retrieve` 命中案例后自动 `UPDATE cases SET retrieval_count = retrieval_count + 1`。该计数经 DB 触发器以 EWMA 方式汇入 `cases.adoption_rate`，并最终影响 §14.3 的 `adoption_factor`，形成"被检索越多 → 越被信任"的反馈环（VIEW 事件不更新 adoption_rate）。

### 14.9 子条目检索（Tier 2）

`SubItemRetriever` 把检索粒度从"整个案例"细化到具体 `review_item` / `lesson_learned` / `strategy_hint` / `constraint` / `suggestion`，按 `similarity_tags` 的 Jaccard 匹配（语义维度权重提到 0.35，因为子条目主要是文本 / 标签相似）。端点：`POST /sub-items/retrieve`（按类型 / 标签 / 坐标粗筛）、`GET /cases/{id}/sub-items`（列某案例全部子条目）、`POST /sub-items`（创建 / 更新子条目）。

### 14.10 采纳追踪（Tier 2）

`AdoptionTracker` 记录 `ADOPT` / `REJECT` / `VIEW` / `ADAPT` 事件（来源 web / qgis / api / mobile）。`POST /adoption/record` 写入事件并由 DB 触发器以 EWMA 更新 `cases.adoption_rate`（VIEW 不更新）。`GET /adoption/stats/{id}` 返回某案例采纳统计，`GET /adoption/recent` 列出最近事件。该数据是 §14.3 `adoption_factor` 与 §14.8 反馈环的源头。

---

## 文档版本说明

| 版本 | 内容 |
|------|------|
| V1.0 | 初始系统设计 + 案例模板 + 检索/改编规则 |
| V1.1 | 新增 §6 CBR 核心推理逻辑与算法原理（与 LLM 对比） |
| V1.2 | 整合开源框架推荐（§7）、实施路线图（§8）、优化案例模板（§9）；清理重复草稿 |
| V1.3 | 新增 §10 案例库实现的技术路线（存储选型、schema、质量保障、版本演化、外部集成） |
| V1.4 | 新增 §11 LLM 在系统中的作用——自然语言交互层（NL→查询、对话追问、方案生成、解释、抽取） |
| V1.5 | 新增 §12 开源 GIS + CBR 平台的互联实现（五层架构、PostGIS+pgvector、CBRkit+Shapely、GeoServer、QGIS 插件、Folium） |
| V1.6 | 新增 §12.12 五层互联的详细实现过程（25 步操作手册：环境→数据→算子→服务→桌面→Web） |
| V1.7 | 新增 §13 P1 文档整改：数字地租 New_Ratio / C×W 评估 / quality_score 可执行公式 + 标定样本 |
| V1.8 | 文档与代码对齐修订（MVP 收敛）：新增"V1.8 修订"权威说明，更正维度权重（spatial 0.30→0.15）、空间子权重（0.5/0.3/0.2→0.4/0.35/0.25）、检索算法（CBRkit+embedding→`retrieve_two_stage` 两阶段+Jaccard）、存储（PostGIS/GEOGRAPHY→普通 PG+JSONB）；为 §7/§10/§11/§12 重度章节加 [远期] 横幅；补充 Tier1/Tier2 能力与 MVP 边界 |
| V1.9 | §13 三公式落成真实模块（`api/adaptation_rules.py`/`revise_evaluator.py`/`quality_scorer.py`）+ main.py 端点 + 单测；新增 `composite_quality_score` 列与质量降权开关；种子补 `data_vitality`/`completion_year`（area_m2 已有）；§3/§9 模板补三字段；新增 §14 Tier1/Tier2 能力专章；§13.4 标定勘误 |

**下一步可选深化**：
- 把 §6.3.2 的改编规则用伪代码/决策表落到可执行形式
- 设计 §6.3.3 的案例库演化机制的具体指标与阈值
- 编写 §7 CBRkit 的 GIS 相似度函数完整实现（含单元测试）
- 构建首批 5-10 个真实文物保护案例的完整 JSON
- 落地 §10.3 的 DDL 与 §10.4 的校验脚本为可运行代码
- 实现 §11.3 的自然语言→结构化查询原型（含 Function Calling 完整代码）
- 编写 §12 的 docker-compose.yml 与可运行的五层互联原型
- 实现 §13 的三个公式为可运行 Python 模块（adaptation_rules / revise_evaluator / quality_scorer）

