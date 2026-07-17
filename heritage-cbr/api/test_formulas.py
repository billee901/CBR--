"""§13 三公式单元测试（对齐文档标定样本）。

运行：python3 -m pytest test_formulas.py -q
或：python3 test_formulas.py

注：文档 §13.4 勘误指出 doc 表中有 3 处算术笔误（中间值四舍五入）：
  - New_Ratio「远郊工业遗址」doc 写 0.088，精确值为 0.087
  - New_Ratio「政策鼓励区」doc 写 0.178，精确值为 0.179
  - quality_score「远郊仅方案」doc 写 0.475，忠实公式（仅方案+未知反馈）为 0.4625
本测试以忠实公式值为准，doc 笔误见 §13.4 勘误表。
"""

from __future__ import annotations

from adaptation_rules import (
    compute_data_vitality,
    compute_new_return_ratio,
)
from revise_evaluator import evaluate_cw
from quality_scorer import (
    compute_quality_score,
    evaluate_freshness,
    apply_retrieval_downweight,
)

_BOUNDARY = {"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}


def test_data_vitality_normalized_all_max():
    assert compute_data_vitality(
        poi_density=1.0, traffic_flow=1.0, iot_coverage=1.0, digital_asset_level=1.0,
        normalized=True,
    ) == 1.0


def test_data_vitality_raw_normalization():
    # POI 500→1.0, 流量 50000→1.0, iot 1.0, asset 1.0 → D=1.0
    d = compute_data_vitality(
        poi_density=500, traffic_flow=50000, iot_coverage=1.0, digital_asset_level=1.0,
    )
    assert abs(d - 1.0) < 1e-9


def test_new_return_ratio_core():
    r = compute_new_return_ratio(0.18, 0.85, 0.72)
    assert r["new_ratio"] == 0.212
    assert r["low_vitality"] is False


def test_new_return_ratio_low_vitality_floor():
    r = compute_new_return_ratio(0.18, 0.10, 0.72)
    assert r["low_vitality"] is True
    assert r["new_ratio"] == 0.05


def test_new_return_ratio_upper_clamp():
    r = compute_new_return_ratio(0.30, 10.0, 1.0)
    assert r["new_ratio"] == 0.30
    assert r["clamped"] is True


def test_cw_full_pass():
    res = evaluate_cw(
        protection_boundary=_BOUNDARY, buffer_zone_m=200, core_strategies=["微更新"],
        wisdom_tech=["数字孪生"], community_return_ratio=0.18, risk_mitigation=["预案"],
        r_digital=1.0, r_human=1.0, r_sustain=1.0,
    )
    assert res["W"] == 1.0
    assert res["passed"] is True


def test_cw_protection_only_severe():
    res = evaluate_cw(
        protection_boundary=_BOUNDARY, buffer_zone_m=200,
        core_strategies=None, wisdom_tech=None,
        community_return_ratio=None, risk_mitigation=None,
        r_digital=0.0, r_human=0.0, r_sustain=0.0,
    )
    assert abs(res["C"] - 0.3333) < 1e-3
    assert res["W"] == 0.0
    assert res["alert_level"] == "severe"


def test_cw_digital_community_no_sustain():
    res = evaluate_cw(
        protection_boundary=_BOUNDARY, buffer_zone_m=200, core_strategies=["微更新"],
        wisdom_tech=["数字孪生"], community_return_ratio=0.18, risk_mitigation=None,
        r_digital=1.0, r_human=1.0, r_sustain=0.0,
    )
    assert abs(res["C"] - 0.8333) < 1e-3
    assert abs(res["W"] - 0.625) < 1e-6


def test_quality_score_798():
    res = compute_quality_score(
        protection_boundary=_BOUNDARY, main_challenges=["功能衰退"], core_strategies=["微更新"],
        community_return_ratio=0.18, area_m2=60000, buffer_zone_m=200,
        review_scores=[4.5, 4.5], status="已落地", feedback="运营良好",
        completion_year=2022, current_year=2023,
    )
    assert res["quality_score"] == 0.955


def test_quality_score_sanfang():
    res = compute_quality_score(
        protection_boundary=_BOUNDARY, main_challenges=["建筑老化"], core_strategies=["微更新"],
        community_return_ratio=0.15, area_m2=None, buffer_zone_m=None,
        review_scores=[4.0, 4.0], status="已落地", feedback="一般",
        completion_year=2019, current_year=2023,
    )
    assert res["quality_score"] == 0.72


def test_freshness_future_clamped():
    assert evaluate_freshness(2024, current_year=2023) == 1.0
    assert evaluate_freshness(2018, current_year=2023) == 0.5


def test_downweight_flags():
    assert apply_retrieval_downweight(0.15, 0.9)["exclude"] is True
    lo = apply_retrieval_downweight(0.30, 0.9)
    assert lo["penalized"] is True and lo["similarity"] == 0.45
    hi = apply_retrieval_downweight(0.90, 0.9)
    assert hi["benchmark"] is True and hi["similarity"] == 0.9
    # None → 不惩罚、不排除
    assert apply_retrieval_downweight(None, 0.9)["exclude"] is False


if __name__ == "__main__":
    test_data_vitality_normalized_all_max()
    test_data_vitality_raw_normalization()
    test_new_return_ratio_core()
    test_new_return_ratio_low_vitality_floor()
    test_new_return_ratio_upper_clamp()
    test_cw_full_pass()
    test_cw_protection_only_severe()
    test_cw_digital_community_no_sustain()
    test_quality_score_798()
    test_quality_score_sanfang()
    test_freshness_future_clamped()
    test_downweight_flags()
    print("ALL TESTS PASSED")
