"""数字地租返还比例调整（§13.1，可执行化）

公式（文档 §13.1）：
    New_Ratio = Base_Ratio × (D_new / D_hist) × α × β

数据活力指数 D（§13.1.1）：
    D = 0.3 · P_density + 0.3 · T_flow + 0.2 · I_coverage + 0.2 · D_asset

模块对应文档 §13.4 的 ``api/adaptation_rules.py``（P1 已落地，原状态「待新建」）。
本模块不依赖任何外部 GIS / 向量服务，纯数值计算，可独立单测。
"""

from __future__ import annotations

from typing import Dict, List, Optional

# ---------------------------------------------------------------------------
# 数据活力指数 D 子项权重（§13.1.1，求和为 1）
# ---------------------------------------------------------------------------
VITALITY_WEIGHTS: Dict[str, float] = {
    "poi_density": 0.3,     # 缓冲区内 POI 密度（个/km²）
    "traffic_flow": 0.3,    # 缓冲区内日均人流量（人次/日）
    "iot_coverage": 0.2,    # 5G / 物联网覆盖率 [0,1]
    "digital_asset": 0.2,   # 已有数字资产完备度 {0, 0.5, 1.0}
}

# 归一化上限（§13.1.1）
POI_DENSITY_MAX: float = 500.0     # 个/km²
TRAFFIC_FLOW_MAX: float = 50000.0  # 人次/日

# New_Ratio 钳位区间与触发阈值（§13.1 约束）
NEW_RATIO_MIN: float = 0.05
NEW_RATIO_MAX: float = 0.30
LOW_VITALITY_THRESHOLD: float = 0.20  # D_new < 0.20 直接返回下限并告警

# §13.1.1 标定基准（北京 798 艺术区）
CALIBRATION_BASE: Dict[str, float] = {
    "case_id": "BJ_798_2022",
    "D_hist": 0.72,
    "Base_Ratio": 0.18,
}


# ---------------------------------------------------------------------------
# 数据活力指数 D
# ---------------------------------------------------------------------------

def normalize_vitality_inputs(
    raw_poi_density: Optional[float] = None,
    raw_traffic_flow: Optional[float] = None,
    iot_coverage: Optional[float] = None,
    digital_asset_level: Optional[float] = None,
) -> Dict[str, float]:
    """把原始输入归一化到 [0,1]（min(x / max, 1.0)）。"""
    p = min(raw_poi_density / POI_DENSITY_MAX, 1.0) if raw_poi_density is not None else 0.0
    t = min(raw_traffic_flow / TRAFFIC_FLOW_MAX, 1.0) if raw_traffic_flow is not None else 0.0
    i = max(0.0, min(float(iot_coverage), 1.0)) if iot_coverage is not None else 0.0
    d = max(0.0, min(float(digital_asset_level), 1.0)) if digital_asset_level is not None else 0.0
    return {"poi_density": p, "traffic_flow": t, "iot_coverage": i, "digital_asset": d}


def compute_data_vitality(
    *,
    poi_density: Optional[float] = None,
    traffic_flow: Optional[float] = None,
    iot_coverage: Optional[float] = None,
    digital_asset_level: Optional[float] = None,
    normalized: bool = False,
) -> float:
    """数据活力指数 D（§13.1.1）。

    Parameters
    ----------
    normalized : bool
        False（默认）：``poi_density`` / ``traffic_flow`` 视为原始值，内部自动归一化；
        ``iot_coverage`` / ``digital_asset_level`` 视为 [0,1]。
        True：四个入参均为已归一化 [0,1]，直接加权求和。
    """
    if not normalized:
        v = normalize_vitality_inputs(poi_density, traffic_flow, iot_coverage, digital_asset_level)
    else:
        v = {
            "poi_density": max(0.0, min(float(poi_density), 1.0)) if poi_density is not None else 0.0,
            "traffic_flow": max(0.0, min(float(traffic_flow), 1.0)) if traffic_flow is not None else 0.0,
            "iot_coverage": max(0.0, min(float(iot_coverage), 1.0)) if iot_coverage is not None else 0.0,
            "digital_asset": max(0.0, min(float(digital_asset_level), 1.0)) if digital_asset_level is not None else 0.0,
        }
    return round(
        VITALITY_WEIGHTS["poi_density"] * v["poi_density"]
        + VITALITY_WEIGHTS["traffic_flow"] * v["traffic_flow"]
        + VITALITY_WEIGHTS["iot_coverage"] * v["iot_coverage"]
        + VITALITY_WEIGHTS["digital_asset"] * v["digital_asset"],
        4,
    )


# ---------------------------------------------------------------------------
# New_Ratio
# ---------------------------------------------------------------------------

def compute_new_return_ratio(
    base_ratio: float,
    d_new: float,
    d_hist: float,
    alpha: float = 1.0,
    beta: float = 1.0,
) -> Dict[str, object]:
    """数字地租返还比例 New_Ratio（§13.1）。

    Parameters
    ----------
    base_ratio : float
        历史案例 ``case_json.community_return_ratio`` [0,1]
    d_new : float
        新项目数据活力指数（``compute_data_vitality`` 输出）
    d_hist : float
        历史案例 ``case_json.data_vitality``
    alpha : float
        规划师调整系数，默认 1.0（允许 0.8–1.2）
    beta : float
        政策激励因子，默认 1.0（允许 0.9–1.1）

    Returns
    -------
    dict 含 ``new_ratio``（已钳位）、``raw``、``clamped``、``low_vitality``、``components``
    """
    if base_ratio is None or d_new is None or d_hist is None:
        raise ValueError("base_ratio / d_new / d_hist 均为必填")

    # 约束：数据活力极低，直接返回下限并提示
    if d_new < LOW_VITALITY_THRESHOLD:
        return {
            "new_ratio": round(NEW_RATIO_MIN, 3),
            "raw": None,
            "clamped": True,
            "low_vitality": True,
            "note": "数据活力不足，建议先做数字化基础设施",
            "components": {
                "base_ratio": base_ratio,
                "d_new": round(d_new, 4),
                "d_hist": round(d_hist, 4),
                "ratio_dnew_dhist": None,
                "alpha": alpha,
                "beta": beta,
            },
        }

    ratio = d_new / d_hist if d_hist else 0.0
    raw = base_ratio * ratio * alpha * beta
    clamped = max(NEW_RATIO_MIN, min(raw, NEW_RATIO_MAX))
    return {
        "new_ratio": round(clamped, 3),
        "raw": round(raw, 4),
        "clamped": clamped != raw,
        "low_vitality": False,
        "components": {
            "base_ratio": base_ratio,
            "d_new": round(d_new, 4),
            "d_hist": round(d_hist, 4),
            "ratio_dnew_dhist": round(ratio, 4),
            "alpha": alpha,
            "beta": beta,
        },
    }


# ---------------------------------------------------------------------------
# 标定自测（复算 §13.1.1 标定样本）
# ---------------------------------------------------------------------------

def run_calibration() -> List[Dict[str, object]]:
    """复算文档 §13.1.1 标定样本（基准 D_hist=0.72, Base_Ratio=0.18）。

    注：doc 表中「政策鼓励区」一行写作 0.178，是用四舍五入后的
    D_new/D_hist=0.90 中间值计算的；本实现按精确值 0.65/0.72 计算，
    结果为 0.179，属公式忠实实现，doc 表数值见 §13.4 勘误。
    """
    base = CALIBRATION_BASE["Base_Ratio"]
    d_hist = CALIBRATION_BASE["D_hist"]
    samples = [
        ("核心商圈旁老厂房", 0.85, 1.0, 1.0),
        ("远郊工业遗址", 0.35, 1.0, 1.0),
        ("政策鼓励区", 0.65, 1.0, 1.1),
        ("规划师保守偏好", 0.72, 0.8, 1.0),
    ]
    out: List[Dict[str, object]] = []
    for name, d_new, alpha, beta in samples:
        r = compute_new_return_ratio(base, d_new, d_hist, alpha, beta)
        out.append({"scenario": name, **r})
    return out


if __name__ == "__main__":
    for row in run_calibration():
        print(row)
