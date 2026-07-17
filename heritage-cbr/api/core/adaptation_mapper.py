"""核心层 — Reuse 阶段：参数比例改编器（移植自五层架构 core/adaptation_mapper.py）

CBR Reuse 阶段不是简单复制历史审批意见，而是按新旧案例的参数差异
做比例映射、绝对值保留或法规底限约束，并生成改编说明供审批人员审核。

适配 heritage-cbr：
  - 原代码从 case['review_items'] / case['lessons_learned'] 提取；
    heritage-cbr 案例主存 case_json（目前不含这两个字段）。
  - 当 review_items / lessons_learned 缺失时返回空列表，不抛错，
    由调用方根据 ENABLE_ADAPTATION 决定是否启用。

启动开关：similarity_config.ENABLE_ADAPTATION
"""

from __future__ import annotations

from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass
from enum import Enum


class AdaptationStrategy(Enum):
    """改编策略。"""
    PROPORTIONAL = "proportional"       # 按参数比比例缩放
    ABSOLUTE = "absolute"               # 保持绝对值不变
    RULE_BOUND = "rule_bound"           # 法规底限约束
    EXPERT_OVERRIDE = "expert_override" # 专家规则覆盖
    NO_ADAPTATION = "no_adaptation"     # 直接复用（参数足够近似）


@dataclass
class AdaptationRule:
    """单条改编规则。"""
    parameter: str                       # 目标参数名
    reference_parameter: str             # 参考参数名（用于比例计算）
    strategy: AdaptationStrategy
    min_value: Optional[float] = None    # 法规底限
    max_value: Optional[float] = None    # 上限
    scale_factor: float = 1.0            # 缩放因子
    unit: str = ""                       # 单位
    description_template: str = ""       # 改编说明模板


@dataclass
class AdaptedSuggestion:
    """改编后的建议。"""
    item_name: str                       # 审批子项名称
    historical_value: Any                # 历史案例中的值
    historical_case_id: str              # 历史案例 ID
    original_suggestion: str             # 历史原文
    adapted_value: Any                   # 改编后的值
    adaptation_strategy: AdaptationStrategy
    adaptation_rationale: str            # 改编逻辑说明
    confidence: float                    # 改编置信度 (0.0-1.0)
    regulation_basis: Optional[str]      # 法规依据
    requires_human_review: bool          # 是否需要人工复核


class AdaptationMapper:
    """参数映射改编器。

    包含建设报批中常见参数的改编规则，规则基于审批实践经验和法规约束。
    """

    # 改编规则配置
    ADAPTATION_RULES: List[AdaptationRule] = [
        # 退线改编
        AdaptationRule(
            parameter="setback_distance",
            reference_parameter="plot_ratio",
            strategy=AdaptationStrategy.PROPORTIONAL,
            min_value=10.0,         # 主干道退线 ≥ 10m
            max_value=50.0,
            scale_factor=1.0,
            unit="m",
            description_template=(
                "新案例容积率{new_ref}高于参考案例{hist_ref}{pct_diff}%，"
                "按比例收紧退线要求"
            ),
        ),
        # 建筑间距
        AdaptationRule(
            parameter="building_spacing",
            reference_parameter="building_height_m",
            strategy=AdaptationStrategy.PROPORTIONAL,
            min_value=13.0,         # 高层防火间距 ≥ 13m
            max_value=None,
            scale_factor=1.0,
            unit="m",
            description_template=(
                "新案例建筑高度{new_ref}m，参考案例{hist_ref}m，"
                "按高度比调整间距要求"
            ),
        ),
        # 停车位
        AdaptationRule(
            parameter="parking_spaces",
            reference_parameter="total_floor_area_m2",
            strategy=AdaptationStrategy.PROPORTIONAL,
            min_value=None,
            max_value=None,
            scale_factor=1.0,
            unit="个",
            description_template=(
                "按建筑面积比例({new_ref}/{hist_ref})缩放停车位建议数量"
            ),
        ),
        # 绿地率
        AdaptationRule(
            parameter="green_ratio",
            reference_parameter=None,
            strategy=AdaptationStrategy.RULE_BOUND,
            min_value=0.30,         # 住宅绿地率 ≥ 30%
            max_value=None,
            scale_factor=1.0,
            unit="",
            description_template="绿地率按法规要求≥{min}%，与参考案例保持一致标准",
        ),
        # 建筑高度
        AdaptationRule(
            parameter="building_height_m",
            reference_parameter=None,
            strategy=AdaptationStrategy.ABSOLUTE,
            min_value=0,
            max_value=None,
            scale_factor=1.0,
            unit="m",
            description_template="建筑高度须符合控规限高要求，参考案例仅作参考不能直接套用",
        ),
    ]

    # ------------------------------------------------------------------
    def adapt(self, new_case: Dict, matched_case: Dict) -> List[AdaptedSuggestion]:
        """对匹配案例的审批意见进行改编。

        Args:
            new_case: 新申报案例
            matched_case: 检索到的相似案例（含 similarity / case 字段）

        Returns:
            改编后建议列表；若 matched_case 缺少 review_items / lessons_learned 则返回空。
        """
        case = matched_case.get("case", matched_case)
        similarity = matched_case.get("similarity", 0.0)

        suggestions: List[AdaptedSuggestion] = []

        # 提取历史案例中的审批调整要求
        for review_item in (case.get("review_items") or []):
            adjustments = review_item.get("adjustments_required", []) or []
            for adjustment in adjustments:
                suggestion = self._adapt_single(
                    new_case=new_case,
                    historical_case=case,
                    review_item=review_item,
                    adjustment=adjustment,
                    base_confidence=similarity,
                )
                if suggestion:
                    suggestions.append(suggestion)

        # 提取可复用的解决方案
        lessons = (case.get("lessons_learned") or {}).get("reusable_solutions", []) or []
        for solution in lessons:
            suggestions.append(AdaptedSuggestion(
                item_name=solution.get("problem", ""),
                historical_value=None,
                historical_case_id=case.get("case_id", ""),
                original_suggestion=solution.get("solution", ""),
                adapted_value=None,
                adaptation_strategy=AdaptationStrategy.NO_ADAPTATION,
                adaptation_rationale="历史经验方案，参数与当前案例近似，直接复用",
                confidence=similarity * solution.get("success_rate", 0.7),
                regulation_basis=None,
                requires_human_review=True,
            ))

        return suggestions

    # ------------------------------------------------------------------
    def _adapt_single(self, new_case: Dict, historical_case: Dict,
                     review_item: Dict, adjustment: Dict,
                     base_confidence: float) -> Optional[AdaptedSuggestion]:
        """改编单条审批调整要求。"""
        item_name = review_item.get("item_name", "")
        description = adjustment.get("description", "")

        rule = self._find_rule(item_name, description)
        if rule is None:
            return AdaptedSuggestion(
                item_name=item_name,
                historical_value=adjustment.get("suggested_value"),
                historical_case_id=historical_case.get("case_id", ""),
                original_suggestion=description,
                adapted_value=adjustment.get("suggested_value"),
                adaptation_strategy=AdaptationStrategy.NO_ADAPTATION,
                adaptation_rationale="未找到匹配的改编规则，原文复用",
                confidence=base_confidence * 0.7,
                regulation_basis=None,
                requires_human_review=True,
            )

        new_ref = self._extract_param(new_case, rule.reference_parameter) if rule.reference_parameter else None
        hist_ref = self._extract_param(historical_case, rule.reference_parameter) if rule.reference_parameter else None

        adapted_value, rationale, confidence = self._apply_strategy(
            rule=rule,
            historical_value=adjustment.get("suggested_value"),
            new_ref=new_ref,
            hist_ref=hist_ref,
            base_confidence=base_confidence,
        )

        requires_review = (
            confidence < 0.7
            or rule.strategy in (AdaptationStrategy.EXPERT_OVERRIDE, AdaptationStrategy.NO_ADAPTATION)
            or (new_ref and hist_ref and abs(new_ref - hist_ref) / max(hist_ref, 1e-8) > 0.5)
        )

        return AdaptedSuggestion(
            item_name=item_name,
            historical_value=adjustment.get("suggested_value"),
            historical_case_id=historical_case.get("case_id", ""),
            original_suggestion=description,
            adapted_value=adapted_value,
            adaptation_strategy=rule.strategy,
            adaptation_rationale=rationale,
            confidence=confidence,
            regulation_basis=None,
            requires_human_review=requires_review,
        )

    def _find_rule(self, item_name: str, description: str) -> Optional[AdaptationRule]:
        """根据审批项名称和描述找到匹配的改编规则。"""
        keywords_map = {
            "退线": "setback_distance",
            "间距": "building_spacing",
            "停车": "parking_spaces",
            "车位": "parking_spaces",
            "绿地": "green_ratio",
            "绿化": "green_ratio",
            "高度": "building_height_m",
            "容积率": "plot_ratio",
            "密度": "building_density",
        }

        combined = item_name + description
        for keyword, param in keywords_map.items():
            if keyword in combined:
                for rule in self.ADAPTATION_RULES:
                    if rule.parameter == param:
                        return rule
        return None

    def _extract_param(self, case: Dict, param: str) -> Optional[float]:
        """从案例中提取参数值（兼容 input.declared_params / project_profile / 根级）。"""
        if not case or not param:
            return None
        # 多个可能的路径
        paths = [
            ["input", "declared_params", param],
            ["project_profile", param],
            ["case_json", param],
        ]
        # 特殊字段名映射
        field_map = {
            "setback_distance": "setback_east",
            "total_floor_area_m2": "total_floor_area_m2",
            "plot_ratio": "plot_ratio",
            "building_height_m": "height",
            "building_density": "density",
            "green_ratio": "green_ratio",
            "building_spacing": "building_spacing_min",
            "parking_spaces": "parking_spaces",
        }
        actual_field = field_map.get(param, param)

        for path in paths:
            obj: Any = case
            for key in path:
                if not isinstance(obj, dict):
                    obj = None
                    break
                obj = obj.get(key)
            if obj is None:
                continue
            if isinstance(obj, dict) and actual_field in obj:
                val = obj[actual_field]
                if isinstance(val, (int, float)):
                    return float(val)
            if not isinstance(obj, dict) and isinstance(obj, (int, float)) and path[-1] == actual_field:
                return float(obj)
        return None

    def _apply_strategy(self, rule: AdaptationRule, historical_value: Any,
                       new_ref: Optional[float], hist_ref: Optional[float],
                       base_confidence: float) -> Tuple[Any, str, float]:
        """根据改编策略计算改编后的值。"""
        if rule.strategy == AdaptationStrategy.PROPORTIONAL:
            if new_ref is None or hist_ref is None or hist_ref == 0:
                return (historical_value, "参考参数缺失，无法按比例改编", base_confidence * 0.5)

            ratio = new_ref / hist_ref
            adapted = historical_value * ratio * rule.scale_factor
            if isinstance(adapted, (int, float)):
                if rule.min_value is not None:
                    adapted = max(adapted, rule.min_value)
                if rule.max_value is not None:
                    adapted = min(adapted, rule.max_value)

            pct = abs(ratio - 1) * 100
            rationale = rule.description_template.format(
                new_ref=f"{new_ref:.1f}",
                hist_ref=f"{hist_ref:.1f}",
                pct_diff=f"{pct:.1f}",
                adapted=f"{adapted:.1f}{rule.unit}",
                hist_val=f"{historical_value}",
                min=rule.min_value,
            )
            ratio_confidence = max(0.3, 1.0 - abs(ratio - 1))
            confidence = base_confidence * ratio_confidence
            return (adapted, rationale, confidence)

        if rule.strategy == AdaptationStrategy.ABSOLUTE:
            return (historical_value, rule.description_template, base_confidence)

        if rule.strategy == AdaptationStrategy.RULE_BOUND:
            adapted = historical_value
            if rule.min_value is not None and isinstance(historical_value, (int, float)):
                adapted = max(historical_value, rule.min_value)
            rationale = rule.description_template.format(
                min=rule.min_value,
                hist_val=historical_value,
            )
            return (adapted, rationale, base_confidence * 0.9)

        return (historical_value, "直接复用原建议", base_confidence * 0.7)

    def format_for_display(self, suggestion: AdaptedSuggestion) -> Dict:
        """将改编结果格式化为前端可展示的结构。"""
        strategy_labels = {
            AdaptationStrategy.PROPORTIONAL: "参数比例改编",
            AdaptationStrategy.ABSOLUTE: "保持原建议",
            AdaptationStrategy.RULE_BOUND: "法规底限约束",
            AdaptationStrategy.EXPERT_OVERRIDE: "专家规则覆盖",
            AdaptationStrategy.NO_ADAPTATION: "直接复用",
        }

        return {
            "item_name": suggestion.item_name,
            "historical_case_id": suggestion.historical_case_id,
            "flow": [
                {
                    "label": "历史原文",
                    "value": f"{suggestion.original_suggestion}（参考案例: {suggestion.historical_case_id}）",
                },
                {
                    "label": strategy_labels.get(suggestion.adaptation_strategy, "未知策略"),
                    "value": suggestion.adaptation_rationale,
                },
                {
                    "label": "改编建议",
                    "value": (
                        str(suggestion.adapted_value)
                        if suggestion.adapted_value is not None
                        else suggestion.original_suggestion
                    ),
                },
            ],
            "confidence": f"{suggestion.confidence:.0%}",
            "requires_human_review": suggestion.requires_human_review,
            "warning": "⚠️ 改编建议需人工确认" if suggestion.requires_human_review else None,
        }
