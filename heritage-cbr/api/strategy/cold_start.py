"""策略层 — 冷启动管理（移植自五层架构 strategy/cold_start.py）

针对案例库规模/类型覆盖度，自动判断系统当前所处阶段：
  RULES_ONLY   案例库 < 50，检索结果不可靠，应回退规则引擎
  DEGRADED_B   全局或目标类型覆盖严重不足，建议跨类型迁移
  DEGRADED_A   部分类型/专业覆盖不足，建议混合检索 + 规则兜底
  NORMAL       覆盖度达标，使用标准 CBR 检索

适配 heritage-cbr schema：
  - 五层架构原代码使用 project_type / stage / discipline 三列 + sqlite `?` 占位符
  - heritage-cbr 表结构：heritage_type / protection_level，无 discipline 列
  - 本实现通过 HeritageColdStartManager 子类重写 SQL 方法，asyncpg 占位符 $1/$2

启动开关：similarity_config.ENABLE_COLD_START_CHECK
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# 枚举 / 数据类
# ---------------------------------------------------------------------------

class SystemMode(Enum):
    """CBR 引擎所处阶段。"""
    NORMAL = auto()       # 案例库充足 → 标准 CBR 检索
    DEGRADED_A = auto()   # 部分类型覆盖不足 → 检索 + 规则兜底
    DEGRADED_B = auto()   # 全局或目标类型严重不足 → 跨类型迁移 + 阈值下调
    RULES_ONLY = auto()   # 案例库 < 50 → 仅规则引擎


@dataclass
class CoverageAssessment:
    """冷启动覆盖度评估结果。"""
    total_cases: int = 0
    cases_by_type: Dict[str, int] = field(default_factory=dict)
    cases_by_level: Dict[str, int] = field(default_factory=dict)  # 保护等级分布
    system_mode: SystemMode = SystemMode.RULES_ONLY
    type_coverage: int = 0
    level_coverage: int = 0
    recommended_strategy: str = ""
    retrieval_threshold: float = 0.0
    confidence_level: str = "low"


# ---------------------------------------------------------------------------
# 跨类型迁移矩阵（heritage-cbr 版：工业遗产/历史街区/传统民居/古建筑群）
# 行 = 查询侧类型，列 = 候选类型，值 = 可迁移权重
# ---------------------------------------------------------------------------

HERITAGE_TYPE_MIGRATION_MATRIX: Dict[str, Dict[str, float]] = {
    "工业遗产": {
        "工业遗产": 1.0,
        "历史街区": 0.30,
        "传统民居": 0.20,
        "古建筑群": 0.25,
    },
    "历史街区": {
        "历史街区": 1.0,
        "传统民居": 0.80,   # 同群组：可互检
        "工业遗产": 0.20,
        "古建筑群": 0.35,
    },
    "传统民居": {
        "传统民居": 1.0,
        "历史街区": 0.80,
        "工业遗产": 0.15,
        "古建筑群": 0.40,
    },
    "古建筑群": {
        "古建筑群": 1.0,
        "历史街区": 0.35,
        "传统民居": 0.40,
        "工业遗产": 0.20,
    },
}


def get_migration_weight(source_type: str, target_type: str) -> float:
    """查 source_type → target_type 的可迁移权重，缺省 0.15。"""
    if source_type in HERITAGE_TYPE_MIGRATION_MATRIX:
        row = HERITAGE_TYPE_MIGRATION_MATRIX[source_type]
        return row.get(target_type, 0.15)
    return 0.15


# ---------------------------------------------------------------------------
# 通用基类（保留原五层架构的接口形态，便于后续扩展）
# ---------------------------------------------------------------------------

class ColdStartManager:
    """冷启动检测基类。

    子类需要实现 _execute_query() 以适配不同的 DB 驱动。
    """

    THRESHOLDS: Dict[str, int] = {
        "type_min_for_normal": 5,        # 同类型 ≥ 5 例 → NORMAL
        "type_critical": 2,              # 同类型 < 2 → DEGRADED_B
        "global_min_normal": 50,
        "global_min_degraded": 20,
    }

    def __init__(self) -> None:
        self.db_conn: Optional[Any] = None

    def _execute_query(self, sql: str, params: tuple = ()) -> List[Tuple]:
        """子类必须重写：执行 SQL 并返回行列表。"""
        raise NotImplementedError

    # 公共 API
    def assess_coverage(self, new_case: Dict[str, Any]) -> CoverageAssessment:
        """对 new_case 做覆盖度评估，返回 CoverageAssessment。"""
        total = self._count_cases()
        type_counts = self._all_type_counts()
        level_counts = self._all_level_counts()

        case_type = new_case.get("project_type") or new_case.get("heritage_type", "unknown")
        case_level = new_case.get("stage") or new_case.get("protection_level", "unknown")

        type_cov = type_counts.get(case_type, 0)
        level_cov = level_counts.get(case_level, 0)

        mode, threshold, confidence = self._determine_mode(total, type_cov)
        strategy = self._recommend_strategy(mode, type_cov, case_type)

        return CoverageAssessment(
            total_cases=total,
            cases_by_type=type_counts,
            cases_by_level=level_counts,
            system_mode=mode,
            type_coverage=type_cov,
            level_coverage=level_cov,
            recommended_strategy=strategy,
            retrieval_threshold=threshold,
            confidence_level=confidence,
        )

    # 阶段判定
    def _determine_mode(
        self,
        global_count: int,
        type_count: int,
    ) -> Tuple[SystemMode, float, str]:
        if global_count < 50:
            return SystemMode.RULES_ONLY, 0.85, "low"
        if global_count < self.THRESHOLDS["global_min_degraded"] or \
           type_count < self.THRESHOLDS["type_critical"]:
            return SystemMode.DEGRADED_B, 0.65, "low"
        if global_count < self.THRESHOLDS["global_min_normal"] or \
           type_count < self.THRESHOLDS["type_min_for_normal"]:
            return SystemMode.DEGRADED_A, 0.70, "medium"
        return SystemMode.NORMAL, 0.75, "high"

    def _recommend_strategy(
        self,
        mode: SystemMode,
        type_count: int,
        case_type: str,
    ) -> str:
        if mode == SystemMode.RULES_ONLY:
            return (
                "案例库总数 < 50，检索结果不可靠；"
                "建议仅使用规则引擎，并优先积累至少 50 个跨类型典型案例。"
            )
        if mode == SystemMode.DEGRADED_B:
            return (
                f"目标类型「{case_type}」仅 {type_count} 例，覆盖严重不足；"
                "建议启用跨类型迁移（HERITAGE_TYPE_MIGRATION_MATRIX），"
                "并将相似度阈值下调至 0.65。"
            )
        if mode == SystemMode.DEGRADED_A:
            return (
                f"目标类型「{case_type}」{type_count} 例，覆盖一般；"
                "建议混合检索 + 领域规则兜底，跨类型迁移权重下限 0.15，"
                "相似度阈值 0.70。"
            )
        return (
            f"目标类型「{case_type}」{type_count} 例，覆盖达标；"
            "使用标准 CBR 检索，阈值 0.75。"
        )

    # 计数方法（由子类或本类默认实现提供）
    def _count_cases(self) -> int:
        rows = self._execute_query("SELECT COUNT(*) FROM cases")
        return int(rows[0][0]) if rows else 0

    def _all_type_counts(self) -> Dict[str, int]:
        rows = self._execute_query(
            "SELECT heritage_type, COUNT(*) FROM cases WHERE is_active = TRUE "
            "GROUP BY heritage_type"
        )
        return {r[0]: int(r[1]) for r in rows}

    def _all_level_counts(self) -> Dict[str, int]:
        rows = self._execute_query(
            "SELECT protection_level, COUNT(*) FROM cases WHERE is_active = TRUE "
            "GROUP BY protection_level"
        )
        return {r[0]: int(r[1]) for r in rows}


# ---------------------------------------------------------------------------
# heritage-cbr 适配：asyncpg 连接（async 路径，避免 'coroutine' 错误）
# ---------------------------------------------------------------------------

class HeritageColdStartManager(ColdStartManager):
    """适配 heritage-cbr schema（asyncpg 连接）。

    所有查询方法覆盖为 async 版本，与 FastAPI 异步端点配套。
    """

    def __init__(self, db_conn: Any) -> None:
        super().__init__()
        self.db_conn = db_conn

    async def _execute_query(self, sql: str, params: tuple = ()) -> List[Tuple]:
        """async 版本：await asyncpg fetch。"""
        converted_sql, converted_params = self._convert_placeholders(sql, params)
        rows = await self.db_conn.fetch(converted_sql, *converted_params)
        return [tuple(r) for r in rows]

    # 公共 API 也改为 async
    async def assess_coverage_async(self, new_case: Dict[str, Any]) -> CoverageAssessment:
        total = await self._count_cases()
        type_counts = await self._all_type_counts()
        level_counts = await self._all_level_counts()

        case_type = new_case.get("project_type") or new_case.get("heritage_type", "unknown")
        case_level = new_case.get("stage") or new_case.get("protection_level", "unknown")

        type_cov = type_counts.get(case_type, 0)
        level_cov = level_counts.get(case_level, 0)

        mode, threshold, confidence = self._determine_mode(total, type_cov)
        strategy = self._recommend_strategy(mode, type_cov, case_type)

        return CoverageAssessment(
            total_cases=total,
            cases_by_type=type_counts,
            cases_by_level=level_counts,
            system_mode=mode,
            type_coverage=type_cov,
            level_coverage=level_cov,
            recommended_strategy=strategy,
            retrieval_threshold=threshold,
            confidence_level=confidence,
        )

    # async 计数方法
    async def _count_cases(self) -> int:
        rows = await self._execute_query("SELECT COUNT(*) FROM cases")
        return int(rows[0][0]) if rows else 0

    async def _all_type_counts(self) -> Dict[str, int]:
        rows = await self._execute_query(
            "SELECT heritage_type, COUNT(*) FROM cases WHERE is_active = TRUE "
            "GROUP BY heritage_type"
        )
        return {r[0]: int(r[1]) for r in rows}

    async def _all_level_counts(self) -> Dict[str, int]:
        rows = await self._execute_query(
            "SELECT protection_level, COUNT(*) FROM cases WHERE is_active = TRUE "
            "GROUP BY protection_level"
        )
        return {r[0]: int(r[1]) for r in rows}

    @staticmethod
    def _convert_placeholders(sql: str, params: tuple) -> Tuple[str, tuple]:
        """将 sqlite `?` 占位符转换为 asyncpg `$1, $2, ...`。"""
        if not params:
            return sql, params
        idx = [0]
        def repl(_match):
            idx[0] += 1
            return f"${idx[0]}"
        import re
        new_sql = re.sub(r"\?", repl, sql)
        return new_sql, params
