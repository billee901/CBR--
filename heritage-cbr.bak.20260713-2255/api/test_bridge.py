"""第二层：算子层单元测试"""

import pytest
from cbr_gis_bridge import gis_spatial_similarity, heritage_similarity


TEST_GIS = {
    "center_wgs84": [116.49, 39.98],
    "protection_boundary": {
        "type": "Polygon",
        "coordinates": [[[116.49, 39.98], [116.50, 39.98],
                         [116.50, 39.99], [116.49, 39.99], [116.49, 39.98]]],
    },
    "buffer_zone_m": 200,
}

TEST_GIS_DISTANT = {
    "center_wgs84": [121.47, 31.23],
    "protection_boundary": {
        "type": "Polygon",
        "coordinates": [[[121.47, 31.23], [121.48, 31.23],
                         [121.48, 31.24], [121.47, 31.24], [121.47, 31.23]]],
    },
    "buffer_zone_m": 200,
}


def test_identical_location():
    """相同位置应返回 1.0"""
    sim = gis_spatial_similarity(TEST_GIS, TEST_GIS)
    assert sim == pytest.approx(1.0, abs=0.01)


def test_distant_location():
    """相距约 1000km 应返回接近 0"""
    sim = gis_spatial_similarity(TEST_GIS, TEST_GIS_DISTANT)
    assert sim < 0.05


def test_nearby_location():
    """相距约 5km 应返回中等值"""
    nearby = {
        "center_wgs84": [116.54, 39.98],
        "protection_boundary": {
            "type": "Polygon",
            "coordinates": [[[116.54, 39.98], [116.55, 39.98],
                             [116.55, 39.99], [116.54, 39.99], [116.54, 39.98]]],
        },
        "buffer_zone_m": 200,
    }
    sim = gis_spatial_similarity(TEST_GIS, nearby)
    assert 0.1 < sim < 0.9


def test_heritage_similarity_identical():
    """相同策略应返回 1.0"""
    case_a = {"core_strategies": ["微更新", "文创植入"], "community_return_ratio": 0.15}
    case_b = {"core_strategies": ["微更新", "文创植入"], "community_return_ratio": 0.15}
    assert heritage_similarity(case_a, case_b) == pytest.approx(1.0, abs=0.01)


def test_heritage_similarity_different():
    """完全不同策略应返回低值"""
    case_a = {"core_strategies": ["微更新"], "community_return_ratio": 0.15}
    case_b = {"core_strategies": ["文旅融合"], "community_return_ratio": 0.25}
    sim = heritage_similarity(case_a, case_b)
    assert sim < 0.5
