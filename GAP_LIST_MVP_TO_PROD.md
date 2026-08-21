# Gap List：从 MVP 到生产（heritage-cbr / CBR+GIS 文物保护辅助决策系统）

> 基准：当前代码为 V1.9 MVP（轻量架构：普通 PostgreSQL + JSONB 几何 + Shapely/geopy + Streamlit/Folium）。
> 本文按「安全 → 数据 → 智能能力 → 工程化/运维 → 测试 → 部署/高可用 → 前端/UX → 合规审计」归类，标注优先级（P0 必做 / P1 重要 / P2 增强）与现状证据。

## 1. 安全与鉴权（P0）

| 缺口 | 现状 | 生产要求 |
|------|------|----------|
| 路由级鉴权未接入 | `api/audit/permissions.py` 定义了 `guest/planner/reviewer/admin` 角色与 `ENABLE_PERMISSION_CHECK` 开关，但 `main.py` 中 0 处使用 `Depends()` 或 `check_permission`；所有端点匿名可访问 | 至少对写操作（/adapt、/revise、/quality/recompute-all、配置修改）强制角色校验 |
| 密钥明文 | `main.py` 默认 `DB_PASSWORD="cbr_dev_2026"`，`docker-compose.yml` 明文写死同一密码；无 `.env` / Secret Manager | 密钥经环境变量/Secret 注入，禁止入库；生产口令独立且强随机 |
| CORS | `main.py` 无 `CORSMiddleware`，前端跨域将受阻或被迫全开 | 显式白名单来源，区分 dev/prod |
| 传输安全 | 仅 HTTP（8000/8501），无 TLS 终止 | 反向代理（Nginx）做 HTTPS + HSTS |
| 限流 / 防刷 | 无 rate limit | 接入 slowapi 或网关层限流，保护 /retrieve 等重计算端点 |
| 输入消毒 | 依赖 Pydantic 基础校验，几何/坐标无深层校验 | 坐标范围、GeoJSON 结构、SQL 注入（参数化已做，需复查动态拼接） |

## 2. 数据规模与质量（P0/P1）

| 缺口 | 现状 | 生产要求 |
|------|------|----------|
| 案例库体量 | `02_seed_cases.sql` 仅 5 条种子案例 | 文档规划 MVP 起步 30–50 条；生产需数百–数千条且持续更新 |
| 案例更新机制 | 无批量导入/校验工具，依赖手改 SQL | 提供 ETL/批量导入 + schema 校验脚本 + 动态更新机制（文档"长期"目标） |
| 数据治理 | 无去重、版本、来源溯源字段约束 | 案例唯一键、来源、置信度、更新时间、人工复核状态 |
| 空间数据精度 | 中心用 `center_lon/center_lat` 双精度 + JSONB GeoJSON，无 PostGIS 空间索引 | 评估是否回引 PostGIS（ST_DWithin 粗筛 + GIST 索引）以应对大规模空间查询 |

## 3. 智能 / 语义能力（P1）

| 缺口 | 现状 | 生产要求 |
|------|------|----------|
| 语义相似度 | 主挑战列表 Jaccard，无文本嵌入 | 引入 BGE/E5 embedding + pgvector/余弦，提升"语义"维度召回质量 |
| LLM 主链路 | 已从 MVP 移出（NL→查询、方案生成、解释） | 远期补回：Function Calling 生成结构化查询 + 方案解释，需做幻觉约束与可审计 |
| 检索可解释性 | 返回相似度分数，但无权重/维度拆解透出 | 端点返回各子维度得分（attr/semantic/spatial/heritage）便于审查 |

## 4. 工程化与运维（P0/P1）

| 缺口 | 现状 | 生产要求 |
|------|------|----------|
| CI/CD | 无 `.github/`、无流水线 | 加 GitHub Actions：lint + 单测 + 构建镜像 + 部署 |
| 密钥管理 | 见 §1 | `.env.example` + 运行时注入 |
| 日志与可观测 | 仅 `try/except` 局部捕获，无统一日志/链路追踪 | 结构化日志（json）、请求 ID、指标（Prometheus）、告警 |
| 迁移工具 | 裸 `db/init/*.sql`（01–07），顺序靠约定 | 引入 Alembic 管理版本化迁移，支持升级/回滚 |
| 依赖锁定 | `api/requirements.txt` 仅 6 行、无 pin 版本 | 精确版本锁定 + lockfile，避免供应链漂移 |
| 代码卫生 | 工作区 `**/__pycache__/*.pyc` 被 git 跟踪（status 中有 pyc 改动） | 补 `.gitignore` 排除 `__pycache__/`、`*.pyc`、`.venv/`、`.env` |

## 5. 测试覆盖（P1）

| 缺口 | 现状 | 生产要求 |
|------|------|----------|
| 测试范围 | `test_formulas.py`（12 项）+ `test_bridge.py`（5 项），仅覆盖公式与 GIS 桥接 | 补端点集成测试（FastAPI TestClient）、DB 集成测试、E2E 关键链路 |
| 质量门禁 | 无覆盖率门槛 | CI 设最低覆盖率（如 70%）与失败即阻断 |
| 回归样例 | 无标定快照测试 | 对 §13 标定样本做快照回归，防公式回归 |

## 6. 部署与高可用（P1/P2）

| 缺口 | 现状 | 生产要求 |
|------|------|----------|
| 容器编排 | `docker-compose.yml` 三服务（db/api/web）存在，但密码明文、无资源限制/健康检查探针对接 | 生产用 K8s/托管容器，配资源 quota、liveness/readiness、Secret |
| 数据库高可用 | 单 PostgreSQL 实例 | 主从/托管 RDS + 备份（PITR）+ 连接池（pgbouncer） |
| 伸缩 | 无水平扩展设计；`/retrieve` 重计算 | 无状态 API 多副本 + 负载均衡；耗时任务异步化（Celery/队列） |
| 优雅启停 | `uvicorn` 直接 `nohup` 启动，无信号处理 | 健康检查端点 + 优雅 shutdown + 启动迁移幂等 |

## 7. 前端 / UX（P1/P2）

| 缺口 | 现状 | 生产要求 |
|------|------|----------|
| 前端形态 | `web/app.py` Streamlit 原型 | 评估是否需正式 Web 前端（RBAC 界面、案例管理后台、地图交互） |
| 地图与可视化 | Folium 静态/轻交互 | 生产级地图（Mapbox/Leaflet + 矢量瓦片）、方案对比视图 |
| 结果呈现 | API JSON 直出 | 结构化报告导出（PDF/Word）、方案对比表、采纳工作流 |

## 8. 合规与审计（P0/P1）

| 缺口 | 现状 | 生产要求 |
|------|------|----------|
| 审计链 | `api/audit/audit_logger.py` + `02_audit_log.sql` + 验链端点已具备（骨架） | 确认审计覆盖全部写操作，且日志防篡改（哈希链）在生产数据库落地 |
| 权限最小化 | 角色模型已定义但未强制 | 接 §1 鉴权后，审计与权限联动 |
| 数据合规 | 无个人隐私/涉密数据评估 | 文物数据若含敏感地理坐标，需分级脱敏与访问控制 |
| 可解释与责任 | CBR 为决策辅助，无"人工复核"硬关卡 | 关键决策留痕 + 人工采纳/驳回（adoption_events 已有，需与流程绑定） |

## 建议的推进顺序（里程碑）

- **M1 生产准入（P0，约 2–3 周）**：路由鉴权接入 + 密钥外置 + CORS/HTTPS + `.gitignore` + Alembic 迁移 + CI 骨架 + 审计链落地验证。
- **M2 数据与质量（P0/P1，约 3–4 周）**：案例批量导入与校验、扩充至 30–50+ 条、数据治理字段、检索子维度透出。
- **M3 工程加固（P1，约 2–3 周）**：测试补全 + 覆盖率门禁、日志/指标/告警、Docker 生产化、DB 高可用与备份。
- **M4 智能增强（P1/P2，按需）**：embedding 语义召回、LLM 方案生成与解释（带幻觉约束）、前端升级、地图可视化。

## 已具备的（不必重复造）

- 真实可运行后端：FastAPI 多端点、`/retrieve` 两阶段检索、§13 三公式模块已落地并实测通过。
- 持久化：PostgreSQL + 7 个迁移脚本，`composite_quality_score` 已回填。
- 审计骨架：`audit_logger.py` / `permissions.py` / `decorators.py` 与验链端点。
- 容器化雏形：api/web/db 三个 Dockerfile + docker-compose。
- 单测基线：17 项测试全绿。
