"""transforms.py — 坐标转换核心（WGS84 / GCJ-02 / BD-09 + 高斯投影反算）

所有坐标数学在此模块完成，每个关键步骤都有 logger.debug 日志。
"""
import logging
import math
from typing import Callable, List, Tuple, Optional

try:
    import pyproj
    HAS_PYPROJ = True
except Exception:
    HAS_PYPROJ = False

logger = logging.getLogger('geo_upload')

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
_PI = 3.1415926535897932384626
_A = 6378245.0           # 克拉索夫斯基椭球体长半轴
_EE = 0.00669342162296594323  # 偏心率平方


# ---------------------------------------------------------------------------
# GCJ-02 / BD-09 加密坐标转换（纯 Python，无外部依赖）
# ---------------------------------------------------------------------------
def _out_of_china(lng: float, lat: float) -> bool:
    """粗略判断坐标是否在中国境外（境外不做加密偏移）。"""
    return not (73.66 < lng < 135.05 and 3.86 < lat < 53.55)


def _transform_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * _PI) + 40.0 * math.sin(y / 3.0 * _PI)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * _PI) + 320.0 * math.sin(y * _PI / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lng(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * _PI) + 40.0 * math.sin(x / 3.0 * _PI)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * _PI) + 300.0 * math.sin(x / 30.0 * _PI)) * 2.0 / 3.0
    return ret


def wgs84_to_gcj02(lng: float, lat: float) -> Tuple[float, float]:
    """WGS84 → GCJ-02（火星坐标，高德/腾讯地图使用）。

    >>> wgs84_to_gcj02(113.35, 23.13)
    (113.355..., 23.132...)
    """
    if _out_of_china(lng, lat):
        logger.debug('WGS84→GCJ02: 坐标 (%.6f, %.6f) 在中国境外，不做偏移', lng, lat)
        return lng, lat
    dlat = _transform_lat(lng - 105.0, lat - 35.0)
    dlng = _transform_lng(lng - 105.0, lat - 35.0)
    radlat = lat / 180.0 * _PI
    magic = math.sin(radlat)
    magic = 1 - _EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrtmagic) * _PI)
    dlng = (dlng * 180.0) / (_A / sqrtmagic * math.cos(radlat) * _PI)
    result = (lng + dlng, lat + dlat)
    logger.debug('WGS84→GCJ02: (%.6f, %.6f) → (%.6f, %.6f)  Δ=%.1fm,%.1fm',
                 lng, lat, result[0], result[1], dlng * 96000, dlat * 111000)
    return result


def gcj02_to_bd09(lng: float, lat: float) -> Tuple[float, float]:
    """GCJ-02 → BD-09（百度坐标）。"""
    z = math.sqrt(lng * lng + lat * lat) + 0.00002 * math.sin(lat * _PI * 3000.0 / 180.0)
    theta = math.atan2(lat, lng) + 0.000003 * math.cos(lng * _PI * 3000.0 / 180.0)
    result = (z * math.cos(theta) + 0.0065, z * math.sin(theta) + 0.006)
    logger.debug('GCJ02→BD09: (%.6f, %.6f) → (%.6f, %.6f)', lng, lat, result[0], result[1])
    return result


def wgs84_to_bd09(lng: float, lat: float) -> Tuple[float, float]:
    """WGS84 → BD-09（直接转百度）。"""
    g_lng, g_lat = wgs84_to_gcj02(lng, lat)
    return gcj02_to_bd09(g_lng, g_lat)


# ---------------------------------------------------------------------------
# 高斯投影反算（无 pyproj 时的近似转换）
# ---------------------------------------------------------------------------
def approx_transform_gauss(easting: float, northing: float) -> Tuple[float, float]:
    """无 pyproj 时的近似转换（CGCS2000/广州2000 高斯投影 → WGS84）。

    参数 x=easting(东向), y=northing(北向)。
    """
    a = 6378137.0
    f = 1 / 298.257222101
    e2 = f * (2 - f)
    # 猜测中央经线（东向值去掉带号）
    if easting > 1000000:
        zone = int(easting // 1000000)
        easting = easting - zone * 1000000
        central_lng = zone * 3
    else:
        central_lng = 113.0
        easting = easting - 500000  # 假东偏移
    logger.debug('高斯反算: 东向=%.3f 北向=%.3f 中央经线=%.0f', easting, northing, central_lng)
    central = math.radians(central_lng)
    M = northing
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    mu = M / (a * (1 - e2 / 4 - 3 * e2 * e2 / 64 - 5 * e2 ** 3 / 256))
    lat = (mu
           + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
           + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
           + (151 * e1 ** 3 / 96) * math.sin(6 * mu))
    for _ in range(5):
        sin_lat = math.sin(lat)
        cos_lat = math.cos(lat)
        N = a / math.sqrt(1 - e2 * sin_lat * sin_lat)
        M_ = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * lat
                  - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * math.sin(2 * lat)
                  + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * math.sin(4 * lat)
                  - (35 * e2 ** 3 / 3072) * math.sin(6 * lat))
        lat += (northing - M_) / (N * cos_lat) * 0.5
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    N = a / math.sqrt(1 - e2 * sin_lat * sin_lat)
    lon = central + (easting / (N * cos_lat)
                     - (1 + 2 * math.tan(lat) ** 2) * easting ** 3 / (6 * N ** 3 * cos_lat))
    result = (math.degrees(lon), math.degrees(lat))
    logger.debug('高斯反算结果: (%.6f, %.6f)', result[0], result[1])
    return result


# ---------------------------------------------------------------------------
# Transform 工厂
# ---------------------------------------------------------------------------
def get_transform(src_epsg: str) -> Callable:
    """获取 (src → WGS84) 坐标变换函数。

    优先使用 pyproj（高精度）；未安装时用近似高斯反算兜底。
    """
    src_upper = src_epsg.upper()
    if src_upper in ('EPSG:4326', 'EPSG:4490'):
        logger.info('源坐标系 %s 已是经纬度，无需投影转换', src_epsg)
        return lambda x, y: (x, y)

    if HAS_PYPROJ:
        logger.info('使用 pyproj 高精度转换: %s → EPSG:4326', src_epsg)
        transformer = pyproj.Transformer.from_crs(src_epsg, 'EPSG:4326', always_xy=True)
        return lambda x, y: transformer.transform(x, y)
    else:
        logger.warning('未安装 pyproj，使用近似转换（精度有限）。请运行: pip install pyproj')
        return lambda x, y: approx_transform_gauss(x, y)


# ---------------------------------------------------------------------------
# 坐标变换：对 GeoJSON 坐标递归应用转换
# ---------------------------------------------------------------------------
def transform_coords(coords, transform_fn: Callable,
                     offset_lat: float = 0, offset_lng: float = 0,
                     target: str = 'wgs84'):
    """对 GeoJSON coordinates 递归应用坐标变换。

    Args:
        coords: GeoJSON coordinates 数组（递归结构）
        transform_fn: (x, y) → (lng, lat) 的投影变换函数
        offset_lat / offset_lng: 米制偏移量
        target: 'wgs84' / 'gcj02' / 'bd09'
    """
    if not coords:
        return coords
    if isinstance(coords[0], (int, float)):
        # 叶子节点：[x, y] 或 [lng, lat]
        lng, lat = transform_fn(coords[0], coords[1])
        logger.debug('投影: (%.3f, %.3f) → WGS84 (%.6f, %.6f)', coords[0], coords[1], lng, lat)

        # 目标坐标系转换
        if target == 'gcj02':
            lng, lat = wgs84_to_gcj02(lng, lat)
        elif target == 'bd09':
            lng, lat = wgs84_to_bd09(lng, lat)

        # 米制偏移转经纬度增量
        if offset_lat or offset_lng:
            dlat = offset_lat / 111320.0
            dlng = offset_lng / (111320.0 * math.cos(math.radians(lat))) if lat else 0
            lng += dlng
            lat += dlat
            logger.debug('偏移修正: +%.1fm, %.1fm → (%.6f, %.6f)', offset_lng, offset_lat, lng, lat)

        return [lng, lat]
    # 递归处理子数组
    return [transform_coords(c, transform_fn, offset_lat, offset_lng, target) for c in coords]