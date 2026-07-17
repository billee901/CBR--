"""核心层 — Revise 阶段：规则验证与自动修正引擎（移植自五层架构 core/revision_engine.py）

CBR Revise 阶段对 Reuse 阶段产出的改编建议做三层校验：
  1. 法规底限：改编值是否低于法规最小值（自动修正为底限）
  2. 合理值域：改编值是否在工程合理范围（标记为"需人工判断"）
  3. 组合约束：多参数联动是否存在风险（标记为"需人工判断"）

适配 heritage-cbr：
  - 原 RevisionEngine 构造函数接受 regulatory_checker；
    heritage-cbr 暂未引入 RKB（regulatory_checker 在 Tier 2 范围内），
    本实现把 RKB 引用置为可选（None 时仅走硬编码规则）。
  - 规则底限采用国标/行标常用阈值，与 adaptation_mapper 的 min_value 保持一致。

启动开关：similarity_config.ENABLE_REVISION
"""

from __future__ import annotations

from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum


class RevisionType(Enum):
    """修订类型。"""
    REGULATION_CONFLICT = "regulation_conflict"     # 改编与法规冲突，已自动修正
    REGULATION_CONSISTENT = "regulation_consistent" # 改编与法规一致
    EXPERT_JUDGMENT = "expert_judgment"             # 需专家判断
    VALUE_OUT_OF_RANGE = "value_out_of_range"       # 改编值超出合理范围
    NO_ISSUE = "no_issue"                           # 无需修订


@dataclass
class RevisionResult:
    """修订结果。"""
    original_suggestion: str           # 原始（Reuse 后）建议
    revised_suggestion: str            # 修订后建议
    revision_type: RevisionType
    regulation_ref: Optional[str]      # 涉及的法规引用
    conflict_description: Optional[str] # 冲突说明
    action_required: str               # "自动修正" / "需人工判断" / "无需操作"


class RevisionEngine:
    """改编规则引擎。

    Parameters
    ----------
    regulatory_checker : Optional[Any]
        法规知识库查询器（来自 knowledge/regulatory_checker.py）。
        暂未引入时传 None，本类仅使用硬编码规则。
    """

    # 法规底限：审批项关键词 → 最低值
    MIN_REQUIREMENTS = {
        "退线": 10.0,
        "消防间距": 6.0,
        "日照": 2.0,
        "绿地率": 0.30,
    }

    # 合理值域：审批项关键词 → (低, 高)
    REASONABLE_RANGES = {
        "退线": (0, 100),
        "建筑高度": (3, 500),
        "容积率": (0.1, 15),
        "停车位": (0, 10000),
    }

    def __init__(self, regulatory_checker: Optional[Any] = None) -> None:
        self.rkb = regulatory_checker

    def revise(self, adapted_suggestions: List, new_case: Dict) -> List[RevisionResult]:
        """对 Reuse 阶段产出的改编建议逐条做规则校验。"""
        return [self._revise_single(s, new_case) for s in adapted_suggestions]

    def _revise_single(self, suggestion: Any, new_case: Dict) -> RevisionResult:
        original = suggestion.original_suggestion
        adapted = getattr(suggestion, "adapted_value", None)
        item_name = getattr(suggestion, "item_name", "")

        # 检查 1：法规底限
        reg_conflict = self._check_regulation_conflict(item_name, adapted, new_case)
        if reg_conflict:
            return RevisionResult(
                original_suggestion=original,
                revised_suggestion=reg_conflict["corrected_value"],
                revision_type=RevisionType.REGULATION_CONFLICT,
                regulation_ref=reg_conflict["regulation_ref"],
                conflict_description=reg_conflict["description"],
                action_required="自动修正",
            )

        # 检查 2：值域合理性
        range_issue = self._check_value_range(item_name, adapted)
        if range_issue:
            return RevisionResult(
                original_suggestion=original,
                revised_suggestion=original,
                revision_type=RevisionType.VALUE_OUT_OF_RANGE,
                regulation_ref=None,
                conflict_description=range_issue,
                action_required="需人工判断",
            )

        # 检查 3：组合约束
        combo_issue = self._check_combination_constraints(item_name, new_case)
        if combo_issue:
            return RevisionResult(
                original_suggestion=original,
                revised_suggestion=original,
                revision_type=RevisionType.EXPERT_JUDGMENT,
                regulation_ref=None,
                conflict_description=combo_issue,
                action_required="需人工判断",
            )

        return RevisionResult(
            original_suggestion=original,
            revised_suggestion=original,
            revision_type=RevisionType.NO_ISSUE,
            regulation_ref=None,
            conflict_description=None,
            action_required="无需操作",
        )

    def _check_regulation_conflict(self, item_name: str, adapted_value: Any,
                                   new_case: Dict) -> Optional[Dict]:
        """检查改编值是否低于法规底限。"""
        for keyword, min_val in self.MIN_REQUIREMENTS.items():
            if keyword in (item_name or "") and min_val is not None:
                if isinstance(adapted_value, (int, float)) and adapted_value < min_val:
                    return {
                        "corrected_value": f"≥{min_val}",
                        "regulation_ref": f"相关技术管理规定（{keyword} 底限 {min_val}）",
                        "description": (
                            f"改编建议值({adapted_value})低于法规底限({min_val})，"
                            f"已自动修正为法规最小值"
                        ),
                    }
        return None

    def _check_value_range(self, item_name: str, value: Any) -> Optional[str]:
        """检查值是否在合理工程范围内。"""
        if not isinstance(value, (int, float)):
            return None
        for keyword, (low, high) in self.REASONABLE_RANGES.items():
            if keyword in (item_name or ""):
                if value < low or value > high:
                    return f"改编值 {value} 超出合理范围 [{low}, {high}]，建议人工确认"
        return None

    def _check_combination_constraints(self, item_name: str, new_case: Dict) -> Optional[str]:
        """多参数组合约束：超高层 + 高密度 + 退线收紧 = 需专家评估。"""
        if "退线" not in (item_name or ""):
            return None

        height = self._get_param(new_case, "height") or self._get_param(new_case, "building_height_m")
        density = self._get_param(new_case, "density") or self._get_param(new_case, "building_density")
        if height and height > 100 and density and density > 0.35:
            return (
                "超高层(>100m) + 高密度(>35%) + 退线调整："
                "建议额外评估消防救援面和消防车道可行性"
            )
        return None

    def _get_param(self, case: Dict, param: str) -> Optional[float]:
        """从案例中提取参数。"""
        if not case:
            return None
        declared = (case.get("input") or {}).get("declared_params") or {}
        val = declared.get(param)
        if val is None:
            val = (case.get("project_profile") or {}).get(param)
        if val is None:
            val = (case.get("case_json") or {}).get(param)
        try:
            return float(val) if val is not None else None
        except (TypeError, ValueError):
            return None
