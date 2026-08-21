"""converter.py — 高层转换逻辑（detect / convert / validate）

整合 readers + transforms，提供 detect_info() 和 convert_to() 两个高层 API。
所有关键步骤都有 logger 日志。
"""
import json
import logging
import os
import sys
from typing import Optional

from .readers import load_data, collect_coords, detect_crs
from .transforms import get_transform, transform_coords

logger = logging.getLogger('geo_upload')

# 目标坐标系名称
TARGET_NAMES = {
    'wgs84': 'WGS84 (EPSG:4326)',
    'gcj02': 'GCJ-02 (高德/腾讯)',
    'bd09': 'BD-09 (百度)',
}


def detect_info(path: str, lng_col: str = None, lat_col: str = None) -> dict:
    """检测数据的坐标系信息并打印摘要。"""
    return detect_crs(path, lng_col, lat_col)


def convert_to(path: str, output: str,
               crs: str = None, target: str = 'wgs84',
               offset_lat: float = 0, offset_lng: float = 0,
               lng_col: str = None, lat_col: str = None) -> dict:
    """将输入文件重投影并输出 GeoJSON。

    Args:
        path: 输入文件路径（shp/geojson/json/kml/dxf/csv）
        output: 输出 GeoJSON 文件路径
        crs: 源坐标系 EPSG（如 EPSG:4547），None 则自动检测
        target: 输出坐标系 'wgs84' / 'gcj02' / 'bd09'
        offset_lat: 纬度方向偏移（米）
        offset_lng: 经度方向偏移（米）
        lng_col / lat_col: CSV 列名

    Returns:
        {'output': str, 'target': str, 'feature_count': int, 'bounds': dict, 'validation': str}
    """
    logger.info('========== 开始坐标转换 ==========')
    logger.info('输入: %s', path)
    logger.info('输出: %s', output)
    logger.info('目标坐标系: %s', TARGET_NAMES.get(target, target))
    if crs:
        logger.info('指定源坐标系: %s', crs)
    if offset_lat or offset_lng:
        logger.info('偏移修正: lat=%+.1fm, lng=%+.1fm', offset_lat, offset_lng)

    # 1. 加载数据
    logger.info('--- 步骤 1/4: 加载数据 ---')
    fc = load_data(path, lng_col, lat_col)
    vals = collect_coords(fc)
    if not vals:
        raise ValueError('输入数据无坐标，无法转换。')
    logger.info('数据加载完成: %d 个要素, %d 个坐标点', len(fc.get('features', [])), len(vals))

    # 2. 确定源坐标系
    logger.info('--- 步骤 2/4: 确定源坐标系 ---')
    src_epsg = crs
    if not src_epsg:
        info = detect_crs(path, lng_col, lat_col)
        src_epsg = info.get('epsg')
        if not src_epsg:
            if info.get('type') == 'lonlat':
                src_epsg = 'EPSG:4326'
                logger.info('自动检测: 经纬度坐标，默认 WGS84')
            else:
                logger.error('无法自动确定源坐标系，请用 --crs 指定')
                raise ValueError(
                    f'无法自动确定源坐标系。候选: {info.get("candidates", [])}。'
                    '请用 --crs 指定，例如 --crs EPSG:4547'
                )
        logger.info('源坐标系确定: %s (来源: %s)', src_epsg, info.get('source', '指定'))

    # 3. 执行转换
    logger.info('--- 步骤 3/4: 坐标转换 ---')
    src_upper = src_epsg.upper()
    if src_upper in ('EPSG:4326', 'EPSG:4490'):
        logger.info('源坐标系已是经纬度 (%s)，无需投影转换', src_epsg)
        transform_fn = lambda x, y: (x, y)
    else:
        transform_fn = get_transform(src_epsg)

    out_fc = {'type': 'FeatureCollection', 'features': []}
    for f in fc.get('features', []):
        g = dict(f.get('geometry') or {})
        if g.get('coordinates'):
            g['coordinates'] = transform_coords(
                g['coordinates'], transform_fn, offset_lat, offset_lng, target
            )
        out_fc['features'].append({
            'type': f.get('type', 'Feature'),
            'geometry': g,
            'properties': f.get('properties', {}),
        })

    # 移除老版 GeoJSON 的 crs 字段（RFC 7946 不推荐）
    out_fc.pop('crs', None)

    # 4. 写入文件 + 校验
    logger.info('--- 步骤 4/4: 写入并校验 ---')
    with open(output, 'w', encoding='utf-8') as f:
        json.dump(out_fc, f, ensure_ascii=False)
    logger.info('已写入: %s', output)

    out_vals = collect_coords(out_fc)
    validation = _validate_output(out_vals, target)
    result = {
        'output': output,
        'target': target,
        'feature_count': len(out_fc.get('features', [])),
        'bounds': None,
        'validation': validation,
    }
    if out_vals:
        result['bounds'] = {
            'min_lng': min(v[0] for v in out_vals),
            'max_lng': max(v[0] for v in out_vals),
            'min_lat': min(v[1] for v in out_vals),
            'max_lat': max(v[1] for v in out_vals),
        }
    logger.info('转换完成: %d 个要素', result['feature_count'])
    logger.info('校验结果: %s', validation.replace('\n', ' | '))
    logger.info('========== 转换结束 ==========')
    return result


def _validate_output(vals, target='wgs84'):
    """校验输出坐标范围是否合理。"""
    if not vals:
        return '警告：输出无坐标'
    lngs = [v[0] for v in vals]
    lats = [v[1] for v in vals]
    min_lng, max_lng = min(lngs), max(lngs)
    min_lat, max_lat = min(lats), max(lats)
    msg = f'输出坐标范围：经度 [{min_lng:.6f}, {max_lng:.6f}]，纬度 [{min_lat:.6f}, {max_lat:.6f}]'
    if min_lng < -180 or max_lng > 180 or min_lat < -90 or max_lat > 90:
        msg += '\n  ⚠ 警告：坐标超出经纬度范围！可能源坐标系指定错误。'
    elif max_lng - min_lng > 10 or max_lat - min_lat > 10:
        msg += '\n  ⚠ 警告：坐标跨度异常大，可能源坐标系指定错误。'
    elif min_lng > 0 and min_lat > 0 and min_lng < 70:
        msg += '\n  ⚠ 警告：经度偏低（<70），可能坐标顺序反了（经纬度互换）。'
    else:
        msg += '\n  ✓ 坐标范围正常。'
    return msg