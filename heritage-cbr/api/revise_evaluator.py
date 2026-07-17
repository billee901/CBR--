"""C×W 先进性评估（§13.2，Revise 阶段可执行化）

公式（文档 §13.2）：
    W = C × W_factor

方案完整度 C（§13.2.1）：
    C = (Σ M_i) / N,  N = 6（MVP 阶段）

思想先进性因子 W_factor（§13.2.2）：
    W_factor = 0.4 · R_digital + 0.35 · R_human + 0.25 · R_sustain

模块对应文档 §13.4 的 ``api/revise_evaluator.py``（P1 已落地，原状态「待新建」）。
纯数值 / 关键词判定，不依赖外部服务，可独立单测。
"""

from __future__ import annotations

from typing import Dict, List, Optional

# 完整度模块数（§13.2.1）
N_MODULES: int = 6

# W_factor 子项权重（§13.2.2，求和为 1）
W_FACTOR_WEIGHTS: Dict[str, float] = {
    "digital": 0.4,
    "human": 0.35,
    "sustain": 0.25,
}

# 先进性关键词（§13.2.2 判定条件展开）
DIGITAL_KW: List[str] = ["数字孪生", "数字地租", "数实耦合", "数字平台", "AR/VR", "AR", "VR"]
HUMAN_KW: List[str] = ["社区参与", "公众协商", "居民返还", "居民受益", "公众参与"]
SUSTAIN_KW: List[str] = ["生态修复", "低碳", "可持续运营", "可持续", "绿色运营"]

# 深度判定词：命中则视为 1.0，否则仅 0.5
DEEP_KW: List[str] = ["深度", "系统", "融合", "全面", "一体化"]


# ---------------------------------------------------------------------------
# 完整度 C
# ---------------------------------------------------------------------------

def _present(value) -> bool:
    if value is None:
        return False
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) > 0
    if isinstance(value, str):
        return value.strip() != ""
    if isinstance(value, (int, float)):
        return value > 0
    return bool(value)


def evaluate_completeness(
    *,
    protection_boundary=None,
    buffer_zone_m: Optional[float] = None,
    core_strategies=None,
    wisdom_tech=None,
    community_return_ratio: Optional[float] = None,
    risk_mitigation=None,
) -> Dict[str, object]:
    """方案完整度 C（§13.2.1）。返回 C、已覆盖模块、缺失模块。"""
    modules = {
        "M1_保护范围界定": _present(protection_boundary),
        "M2_缓冲区设定": _present(buffer_zone_m) and (buffer_zone_m or 0) > 0,
        "M3_功能定位": _present(core_strategies),
        "M4_数字技术方案": _present(wisdom_tech),
        "M5_社区收益机制": _present(community_return_ratio) and (community_return_ratio or 0) > 0,
        "M6_风险预案": _present(risk_mitigation),
    }
    passed = [k for k, v in modules.items() if v]
    missing = [k for k, v in modules.items() if not v]
    return {
        "C": round(len(passed) / N_MODULES, 4),
        "passed_modules": passed,
        "missing_modules": missing,
    }


# ---------------------------------------------------------------------------
# 先进性因子 W_factor
# ---------------------------------------------------------------------------

def detect_level(text: Optional[str], keywords: List[str]) -> float:
    """依据关键词命中返回 0 / 0.5 / 1.0（§13.2.2 判定条件）。"""
    if not text:
        return 0.0
    if not any(kw in text for kw in keywords):
        return 0.0
    if any(kw in text for kw in DEEP_KW):
        return 1.0
    return 0.5


def evaluate_wisdom_factor(
    *,
    r_digital: Optional[float] = None,
    r_human: Optional[float] = None,
    r_sustain: Optional[float] = None,
    digital_text: Optional[str] = None,
    human_text: Optional[str] = None,
    sustain_text: Optional[str] = None,
) -> Dict[str, object]:
    """思想先进性因子 W_factor（§13.2.2）。

    可显式传入 r_digital / r_human / r_sustain（0/0.5/1.0），
    也可传入 *text 让系统按关键词自动判定；两者都给时以显式值为准。
    """
    def _resolve(explicit, text, kws) -> float:
        if explicit is not None:
            return float(max(0.0, min(explicit, 1.0)))
        return detect_level(text, kws)

    rd = _resolve(r_digital, digital_text, DIGITAL_KW)
    rh = _resolve(r_human, human_text, HUMAN_KW)
    rs = _resolve(r_sustain, sustain_text, SUSTAIN_KW)
    wf = (
        W_FACTOR_WEIGHTS["digital"] * rd
        + W_FACTOR_WEIGHTS["human"] * rh
        + W_FACTOR_WEIGHTS["sustain"] * rs
    )
    return {
        "W_factor": round(wf, 4),
        "detail": {"R_digital": rd, "R_human": rh, "R_sustain": rs},
    }


# ---------------------------------------------------------------------------
# 综合评估
# ---------------------------------------------------------------------------

def evaluate_cw(
    *,
    protection_boundary=None,
    buffer_zone_m: Optional[float] = None,
    core_strategies=None,
    wisdom_tech=None,
    community_return_ratio: Optional[float] = None,
    risk_mitigation=None,
    r_digital: Optional[float] = None,
    r_human: Optional[float] = None,
    r_sustain: Optional[float] = None,
    digital_text: Optional[str] = None,
    human_text: Optional[str] = None,
    sustain_text: Optional[str] = None,
) -> Dict[str, object]:
    """C×W 综合评估（§13.2），返回 W 与告警规则。

    告警（§13.2 告警规则）：
      - W ≥ 1.0：通过，进入 Retain 候选
      - W < 0.5：方案严重不足，建议回溯检索更优案例
      - 0.5 ≤ W < 1.0：方案先进性不足，并列出缺失模块
    """
    comp = evaluate_completeness(
        protection_boundary=protection_boundary,
        buffer_zone_m=buffer_zone_m,
        core_strategies=core_strategies,
        wisdom_tech=wisdom_tech,
        community_return_ratio=community_return_ratio,
        risk_mitigation=risk_mitigation,
    )
    wf = evaluate_wisdom_factor(
        r_digital=r_digital, r_human=r_human, r_sustain=r_sustain,
        digital_text=digital_text, human_text=human_text, sustain_text=sustain_text,
    )
    W = round(comp["C"] * wf["W_factor"], 4)

    if W >= 1.0:
        alert, level = "通过，进入 Retain 候选", "pass"
    elif W < 0.5:
        alert, level = "方案严重不足，建议回溯检索更优案例", "severe"
    else:
        alert, level = "方案先进性不足", "warn"

    return {
        "C": comp["C"],
        "W_factor": wf["W_factor"],
        "W": W,
        "passed_modules": comp["passed_modules"],
        "missing_modules": comp["missing_modules"],
        "wisdom_detail": wf["detail"],
        "alert": alert,
        "alert_level": level,
        "passed": W >= 1.0,
    }


# ---------------------------------------------------------------------------
# 标定自测（复算 §13.2 标定样本）
# ---------------------------------------------------------------------------

def run_calibration() -> List[Dict[str, object]]:
    """复算文档 §13.2 标定样本。输入严格对应 doc 的「模块/先进性」描述。"""
    samples = [
        # 798 完整方案：6 模块全有，数字+社区+可持续 均深度 → C=1.0, W=1.0
        ("798完整方案", dict(
            protection_boundary={"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}, buffer_zone_m=200, core_strategies=["微更新"],
            wisdom_tech=["数字孪生"], community_return_ratio=0.18, risk_mitigation=["预案"],
            r_digital=1.0, r_human=1.0, r_sustain=1.0)),
        # 远郊仅保护无活化：仅 M1+M2 → C=0.33；无先进性 → W=0.0
        ("远郊仅保护无活化", dict(
            protection_boundary={"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}, buffer_zone_m=200,
            core_strategies=None, wisdom_tech=None,
            community_return_ratio=None, risk_mitigation=None,
            r_digital=0.0, r_human=0.0, r_sustain=0.0)),
        # 有文创无数字无社区：M1+M2+M3+M6 → C=0.67；无先进性 → W=0.0
        ("有文创无数字无社区", dict(
            protection_boundary={"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}, buffer_zone_m=200, core_strategies=["文创"],
            wisdom_tech=None, community_return_ratio=None, risk_mitigation=["预案"],
            r_digital=0.0, r_human=0.0, r_sustain=0.0)),
        # 有数字+社区无可持续：M1+M2+M3+M4+M5 → C=0.83；W_factor=0.75 → W=0.62
        ("有数字+社区无可持续", dict(
            protection_boundary={"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}, buffer_zone_m=200, core_strategies=["微更新"],
            wisdom_tech=["数字孪生"], community_return_ratio=0.18, risk_mitigation=None,
            r_digital=1.0, r_human=1.0, r_sustain=0.0)),
    ]
    out: List[Dict[str, object]] = []
    for name, kw in samples:
        res = evaluate_cw(**kw)
        out.append({"scenario": name, "C": res["C"], "W_factor": res["W_factor"], "W": res["W"]})
    return out


if __name__ == "__main__":
    for row in run_calibration():
        print(row)
