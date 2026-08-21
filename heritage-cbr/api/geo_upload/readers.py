"""readers.py — 多格式空间数据读取 + 坐标系检测

支持：SHP / GeoJSON / JSON / KML / DXF / CSV
每个读取函数都有 logger 日志，记录格式、要素数、坐标范围。
"""
import csv as csv_mod
import json
import logging
import math
import os
import re
import struct
import sys
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger('geo_upload')

# ---------------------------------------------------------------------------
# 坐标系知识库
# ---------------------------------------------------------------------------
PROJECTED_CANDIDATES = [
    ('EPSG:4547', '广州2000 / 3-degree Gauss-Kruger CM 113E', 113.0),
    ('EPSG:4546', '广州2000 / 3-degree Gauss-Kruger CM 111E', 111.0),
    ('EPSG:4545', '广州2000 / 3-degree Gauss-Kruger CM 114E', 114.0),
    ('EPSG:4544', 'CGCS2000 / 3-degree GK CM 114E', 114.0),
    ('EPSG:4548', 'CGCS2000 / 3-degree GK CM 115E', 115.0),
    ('EPSG:4549', 'CGCS2000 / 3-degree GK CM 116E', 116.0),
    ('EPSG:4490', 'CGCS2000 (经纬度)', None),
    ('EPSG:4326', 'WGS 84 (经纬度)', None),
]


def _is_lonlat(vals: List) -> bool:
    """启发式判断坐标是否为经纬度。"""
    if not vals:
        return False
    lngs = [v[0] for v in vals]
    lats = [v[1] for v in vals]
    return (min(lngs) >= -180 and max(lngs) <= 180
            and min(lats) >= -90 and max(lats) <= 90)


def _looks_projected(vals: List) -> bool:
    """启发式判断坐标是否为米制投影。"""
    if not vals:
        return False
    return max(abs(v[0]) for v in vals) > 100000 or max(abs(v[1]) for v in vals) > 500000


def _read_prj_epsg(shp_path: str) -> Optional[str]:
    """从 SHP 同名 .prj 文件读取 EPSG 编号。"""
    prj = os.path.splitext(shp_path)[0] + '.prj'
    if not os.path.exists(prj):
        logger.debug('未找到 .prj 文件: %s', prj)
        return None
    try:
        with open(prj, 'r', encoding='utf-8', errors='ignore') as f:
            text = f.read()
        m = re.search(r'ID\["EPSG",(\d+)\]', text) or re.search(r'AUTHORITY\["EPSG",(\d+)\]', text)
        if m:
            epsg = 'EPSG:' + m.group(1)
            logger.info('从 .prj 检测到坐标系: %s', epsg)
            return epsg
    except Exception as e:
        logger.warning('读取 .prj 失败: %s', e)
    return None


def _read_geojson_crs(fc: dict) -> Optional[str]:
    """从 GeoJSON 的 crs 字段读取 EPSG（老版 GeoJSON 规范支持）。"""
    crs = fc.get('crs')
    if not crs:
        return None
    try:
        props = crs.get('properties', {})
        name = props.get('name', '')
        m = re.search(r'EPSG[:]+(\d+)', name)
        if m:
            epsg = 'EPSG:' + m.group(1)
            logger.info('从 GeoJSON crs 字段检测到坐标系: %s', epsg)
            return epsg
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# GeoJSON 读取
# ---------------------------------------------------------------------------
def read_geojson(path: str) -> dict:
    """读取 GeoJSON / JSON 文件。"""
    logger.info('读取 GeoJSON: %s', path)
    with open(path, 'r', encoding='utf-8') as f:
        fc = json.load(f)
    # 兼容单 Feature 的情况
    if fc.get('type') == 'Feature':
        fc = {'type': 'FeatureCollection', 'features': [fc]}
    feat_count = len(fc.get('features', []))
    logger.info('GeoJSON 加载完成: %d 个要素', feat_count)
    return fc


# ---------------------------------------------------------------------------
# SHP 读取（极简实现，支持 Point/MultiPoint/Line/Polygon，正确处理岛/洞）
# ---------------------------------------------------------------------------
def read_shp(path: str) -> dict:
    """极简 SHP 读取（点/线/面），正确处理多环面（岛/洞）。"""
    logger.info('读取 SHP: %s', path)
    with open(path, 'rb') as f:
        data = f.read()
    if len(data) < 100:
        raise ValueError('SHP 文件过小，可能已损坏')
    file_len_words = struct.unpack('<i', data[24:28])[0]
    shp_len = min(file_len_words * 2, len(data))
    features = []
    pos = 100
    while pos + 8 <= shp_len:
        rec_hdr = struct.unpack('>ii', data[pos:pos + 8])
        content_len = rec_hdr[1] * 2
        rec_start = pos + 8
        rec_end = rec_start + content_len
        if rec_end > len(data):
            break
        shape_type = struct.unpack('<i', data[rec_start:rec_start + 4])[0]
        try:
            if shape_type == 0:
                pass
            elif shape_type == 1:
                x, y = struct.unpack('<dd', data[rec_start + 4:rec_start + 20])
                features.append({'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [x, y]}, 'properties': {}})
            elif shape_type in (3, 5):
                num_parts, num_points = struct.unpack('<ii', data[rec_start + 36:rec_start + 44])
                off = rec_start + 44
                parts = list(struct.unpack('<' + 'i' * num_parts, data[off:off + 4 * num_parts]))
                off += 4 * num_parts
                raw = struct.unpack('<' + 'd' * num_points * 2, data[off:off + 16 * num_points])
                pts = [[raw[i * 2], raw[i * 2 + 1]] for i in range(num_points)]
                rings = []
                for i in range(num_parts):
                    s = parts[i]
                    e = parts[i + 1] if i + 1 < num_parts else num_points
                    rings.append(pts[s:e])
                if shape_type == 3:
                    if len(rings) == 1:
                        geom = {'type': 'LineString', 'coordinates': rings[0]}
                    else:
                        geom = {'type': 'MultiLineString', 'coordinates': rings}
                else:
                    polygons = []
                    current_poly = []
                    for ring in rings:
                        if _ring_is_ccw(ring):
                            current_poly.append(ring)
                        else:
                            if current_poly:
                                polygons.append(current_poly)
                            current_poly = [ring]
                    if current_poly:
                        polygons.append(current_poly)
                    if len(polygons) == 1:
                        geom = {'type': 'Polygon', 'coordinates': polygons[0]}
                    else:
                        geom = {'type': 'MultiPolygon', 'coordinates': polygons}
                features.append({'type': 'Feature', 'geometry': geom, 'properties': {}})
            elif shape_type == 8:
                num_points = struct.unpack('<i', data[rec_start + 36:rec_start + 40])[0]
                off = rec_start + 40
                raw = struct.unpack('<' + 'd' * num_points * 2, data[off:off + 16 * num_points])
                coords = [[raw[i * 2], raw[i * 2 + 1]] for i in range(num_points)]
                features.append({'type': 'Feature', 'geometry': {'type': 'MultiPoint', 'coordinates': coords}, 'properties': {}})
        except Exception as e:
            logger.warning('SHP 记录解析异常 (shape_type=%d): %s', shape_type, e)
        pos = rec_end
    logger.info('SHP 加载完成: %d 个要素', len(features))
    return {'type': 'FeatureCollection', 'features': features}


def _ring_is_ccw(ring: List) -> bool:
    """判断环是否逆时针（用 Shoelace 公式）。"""
    if not ring or len(ring) < 3:
        return False
    area = 0.0
    for i in range(len(ring) - 1):
        area += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
    return area < 0


# ---------------------------------------------------------------------------
# KML 读取
# ---------------------------------------------------------------------------
def read_kml(path: str) -> dict:
    """KML 解析，支持 MultiGeometry 和无命名空间 KML。"""
    import xml.etree.ElementTree as ET
    logger.info('读取 KML: %s', path)
    NS = '{http://www.opengis.net/kml/2.2}'
    tree = ET.parse(path)
    root = tree.getroot()
    features = []

    def _parse_coords(text):
        if not text:
            return []
        result = []
        for part in text.strip().split():
            vals = part.split(',')
            if len(vals) >= 2:
                result.append([float(vals[0]), float(vals[1])])
        return result

    def _parse_geometry(elem):
        pt = elem.find(f'{NS}Point') or elem.find('Point')
        if pt is not None:
            c = pt.find(f'{NS}coordinates') or pt.find('coordinates')
            coords = _parse_coords(c.text if c is not None else '')
            return {'type': 'Point', 'coordinates': coords[0] if coords else []}
        ls = elem.find(f'{NS}LineString') or elem.find('LineString')
        if ls is not None:
            c = ls.find(f'{NS}coordinates') or ls.find('coordinates')
            return {'type': 'LineString', 'coordinates': _parse_coords(c.text if c is not None else '')}
        poly = elem.find(f'{NS}Polygon') or elem.find('Polygon')
        if poly is not None:
            outer = poly.find(f'.//{NS}outerBoundaryIs//{NS}coordinates') or poly.find('.//outerBoundaryIs//coordinates')
            rings = [_parse_coords(outer.text if outer is not None else '')]
            inners = poly.findall(f'.//{NS}innerBoundaryIs//{NS}coordinates') or poly.findall('.//innerBoundaryIs//coordinates')
            for inn in inners:
                rings.append(_parse_coords(inn.text if inn is not None else ''))
            return {'type': 'Polygon', 'coordinates': rings}
        mg = elem.find(f'{NS}MultiGeometry') or elem.find('MultiGeometry')
        if mg is not None:
            geoms = []
            for child in mg:
                g = _parse_geometry(child)
                if g:
                    geoms.append(g)
            if geoms:
                t = geoms[0]['type']
                if t == 'Point':
                    return {'type': 'MultiPoint', 'coordinates': [g['coordinates'] for g in geoms]}
                if t == 'LineString':
                    return {'type': 'MultiLineString', 'coordinates': [g['coordinates'] for g in geoms]}
                if t == 'Polygon':
                    return {'type': 'MultiPolygon', 'coordinates': [g['coordinates'] for g in geoms]}
        return None

    for pm in root.iter(f'{NS}Placemark'):
        props = {}
        name_el = pm.find(f'{NS}name') or pm.find('name')
        if name_el is not None and name_el.text:
            props['name'] = name_el.text
        geom = _parse_geometry(pm)
        if geom:
            features.append({'type': 'Feature', 'geometry': geom, 'properties': props})

    if not features:
        for pm in root.iter('Placemark'):
            props = {}
            name_el = pm.find('name')
            if name_el is not None and name_el.text:
                props['name'] = name_el.text
            for coord_el in pm.iter('coordinates'):
                coords = _parse_coords(coord_el.text)
                if coords:
                    geom = {'type': 'Point', 'coordinates': coords[0]} if len(coords) == 1 else {'type': 'LineString', 'coordinates': coords}
                    features.append({'type': 'Feature', 'geometry': geom, 'properties': props})
                    break

    logger.info('KML 加载完成: %d 个要素', len(features))
    return {'type': 'FeatureCollection', 'features': features}


# ---------------------------------------------------------------------------
# DXF 读取
# ---------------------------------------------------------------------------
def read_dxf(path: str) -> dict:
    """DXF 读取（LINE/LWPOLYLINE/POINT/CIRCLE/ARC/TEXT）。"""
    logger.info('读取 DXF: %s', path)
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        text = f.read()
    lines = text.split('\n')
    entities = []
    i = 0
    current = None
    while i < len(lines) - 1:
        code = lines[i].strip()
        value = lines[i + 1].strip() if i + 1 < len(lines) else ''
        i += 2
        if code == '0':
            if current:
                entities.append(current)
            current = {'type': value, 'points': [], 'radius': 0, 'start_angle': 0, 'end_angle': 0, 'layer': '', 'text': ''}
        elif current is not None:
            if code == '10':
                current['points'].append([float(value), 0])
            elif code == '20' and current['points']:
                current['points'][-1][1] = float(value)
            elif code == '11':
                current['points'].append([float(value), 0])
            elif code == '21' and current['points']:
                current['points'][-1][1] = float(value)
            elif code == '40':
                current['radius'] = float(value)
            elif code == '50':
                current['start_angle'] = float(value)
            elif code == '51':
                current['end_angle'] = float(value)
            elif code == '8':
                current['layer'] = value
            elif code == '1':
                current['text'] = value
    if current:
        entities.append(current)
    features = []
    for e in entities:
        g = None
        if e['type'] == 'LINE' and len(e['points']) >= 2:
            g = {'type': 'LineString', 'coordinates': [e['points'][0], e['points'][-1]]}
        elif e['type'] in ('LWPOLYLINE', 'POLYLINE') and len(e['points']) >= 2:
            if e['points'][0] == e['points'][-1]:
                g = {'type': 'Polygon', 'coordinates': [e['points']]}
            else:
                g = {'type': 'LineString', 'coordinates': e['points']}
        elif e['type'] == 'POINT' and e['points']:
            g = {'type': 'Point', 'coordinates': e['points'][0]}
        elif e['type'] == 'CIRCLE' and e['points']:
            cx, cy = e['points'][0]
            r = e['radius']
            pts = [[cx + r * math.cos(2 * math.pi * k / 36), cy + r * math.sin(2 * math.pi * k / 36)] for k in range(37)]
            g = {'type': 'Polygon', 'coordinates': [pts]}
        elif e['type'] == 'ARC' and e['points']:
            cx, cy = e['points'][0]
            r = e['radius']
            a0 = math.radians(e['start_angle'])
            a1 = math.radians(e['end_angle'])
            if a1 < a0:
                a1 += 2 * math.pi
            pts = [[cx + r * math.cos(a0 + (a1 - a0) * k / 18), cy + r * math.sin(a0 + (a1 - a0) * k / 18)] for k in range(19)]
            g = {'type': 'LineString', 'coordinates': pts}
        elif e['type'] in ('TEXT', 'MTEXT') and e['points']:
            g = {'type': 'Point', 'coordinates': e['points'][0]}
        if g:
            props = {'dxf_type': e['type']}
            if e['layer']:
                props['layer'] = e['layer']
            if e['text']:
                props['text'] = e['text']
            features.append({'type': 'Feature', 'geometry': g, 'properties': props})
    logger.info('DXF 加载完成: %d 个要素', len(features))
    return {'type': 'FeatureCollection', 'features': features}


# ---------------------------------------------------------------------------
# CSV 读取
# ---------------------------------------------------------------------------
def _match_col(headers, preferred, candidates):
    """模糊匹配列名。"""
    if preferred and preferred in headers:
        return preferred
    lower_headers = {h.lower(): h for h in headers}
    for c in candidates:
        if c.lower() in lower_headers:
            return lower_headers[c.lower()]
        for lh, orig in lower_headers.items():
            if c.lower() in lh:
                return orig
    return None


def read_csv(path: str, lng_col: str = 'lng', lat_col: str = 'lat') -> dict:
    """CSV 读取，按列名提取经度/纬度（或东向/北向）。"""
    logger.info('读取 CSV: %s', path)
    features = []
    with open(path, 'r', encoding='utf-8-sig', newline='') as f:
        reader = csv_mod.DictReader(f)
        headers = reader.fieldnames or []
        lng_key = _match_col(headers, lng_col, ['lng', 'lon', 'long', 'longitude', '经度', 'x', 'east', '东向'])
        lat_key = _match_col(headers, lat_col, ['lat', 'latitude', '纬度', 'y', 'north', '北向'])
        if not lng_key or not lat_key:
            raise ValueError(f'CSV 中未找到经度/纬度列。检测到表头：{headers}。可用 --lng-col / --lat-col 指定。')
        logger.info('CSV 列匹配: 经度=%s, 纬度=%s', lng_key, lat_key)
        for row in reader:
            try:
                x = float(row[lng_key])
                y = float(row[lat_key])
                props = {k: v for k, v in row.items() if k not in (lng_key, lat_key)}
                features.append({'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [x, y]}, 'properties': props})
            except (ValueError, KeyError):
                continue
    logger.info('CSV 加载完成: %d 个要素', len(features))
    return {'type': 'FeatureCollection', 'features': features}


# ---------------------------------------------------------------------------
# 统一加载入口
# ---------------------------------------------------------------------------
def load_data(path: str, lng_col: str = None, lat_col: str = None) -> dict:
    """按扩展名加载数据，返回 GeoJSON FeatureCollection。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.geojson', '.json'):
        return read_geojson(path)
    if ext == '.shp':
        return read_shp(path)
    if ext == '.kml':
        return read_kml(path)
    if ext == '.dxf':
        return read_dxf(path)
    if ext in ('.csv', '.txt'):
        return read_csv(path, lng_col or 'lng', lat_col or 'lat')
    raise ValueError(f'不支持的文件格式：{ext}（支持 .geojson/.json/.shp/.kml/.dxf/.csv）')


def collect_coords(fc: dict) -> List:
    """收集 FeatureCollection 中所有坐标点 [lng, lat] 的扁平列表。"""
    vals = []

    def walk(coords):
        if not coords:
            return
        if isinstance(coords[0], (int, float)):
            vals.append([float(coords[0]), float(coords[1])])
        else:
            for c in coords:
                walk(c)

    for f in fc.get('features', []):
        g = f.get('geometry')
        if g and g.get('coordinates'):
            walk(g['coordinates'])
    if vals:
        logger.debug('收集到 %d 个坐标点，范围: X[%.3f, %.3f] Y[%.3f, %.3f]',
                     len(vals),
                     min(v[0] for v in vals), max(v[0] for v in vals),
                     min(v[1] for v in vals), max(v[1] for v in vals))
    return vals


# ---------------------------------------------------------------------------
# 坐标系检测
# ---------------------------------------------------------------------------
def detect_crs(path: str, lng_col: str = None, lat_col: str = None) -> dict:
    """检测数据的坐标系信息。

    Returns:
        {
            'epsg': 'EPSG:4547' or None,
            'type': 'lonlat' / 'projected' / 'unknown',
            'feature_count': int,
            'bounds': {'min_x': ..., 'max_x': ..., 'min_y': ..., 'max_y': ...},
            'candidates': [...],  # 候选 EPSG 列表
            'source': 'prj' / 'geojson_crs' / 'heuristic',
        }
    """
    logger.info('=== 开始坐标系检测: %s ===', path)
    fc = load_data(path, lng_col, lat_col)
    vals = collect_coords(fc)
    feat_count = len(fc.get('features', []))

    if not vals:
        logger.warning('数据中未找到任何坐标')
        return {'epsg': None, 'type': 'unknown', 'feature_count': feat_count, 'bounds': None, 'candidates': [], 'source': 'none'}

    bounds = {
        'min_x': min(v[0] for v in vals), 'max_x': max(v[0] for v in vals),
        'min_y': min(v[1] for v in vals), 'max_y': max(v[1] for v in vals),
    }
    logger.info('坐标范围: X[%.3f, %.3f] Y[%.3f, %.3f]', bounds['min_x'], bounds['max_x'], bounds['min_y'], bounds['max_y'])

    # 优先从 .prj 读取
    prj_epsg = _read_prj_epsg(path) if path.lower().endswith('.shp') else None
    # 从 GeoJSON crs 字段读取
    geojson_crs = _read_geojson_crs(fc) if path.lower().endswith(('.geojson', '.json')) else None

    if prj_epsg:
        result = {'epsg': prj_epsg, 'type': 'projected' if prj_epsg not in ('EPSG:4326', 'EPSG:4490') else 'lonlat',
                  'feature_count': feat_count, 'bounds': bounds, 'candidates': [], 'source': 'prj'}
        logger.info('检测结果: %s (来源: .prj)', result['epsg'])
        return result

    if geojson_crs:
        result = {'epsg': geojson_crs, 'type': 'projected' if geojson_crs not in ('EPSG:4326', 'EPSG:4490') else 'lonlat',
                  'feature_count': feat_count, 'bounds': bounds, 'candidates': [], 'source': 'geojson_crs'}
        logger.info('检测结果: %s (来源: GeoJSON crs 字段)', result['epsg'])
        return result

    # 启发式判断
    if _is_lonlat(vals):
        result = {'epsg': 'EPSG:4326', 'type': 'lonlat', 'feature_count': feat_count, 'bounds': bounds,
                  'candidates': ['EPSG:4326 (WGS84)', 'EPSG:4490 (CGCS2000)'], 'source': 'heuristic'}
        logger.info('启发式判定: 经纬度坐标 (WGS84/CGCS2000)')
        return result

    if _looks_projected(vals):
        candidates = []
        avg_x = sum(v[0] for v in vals) / len(vals)
        if avg_x > 1000000:
            zone = int(avg_x // 1000000)
            logger.info('东向值带号 %d，中央经线约 %dE', zone, zone * 3)
        for epsg, name, _cm in PROJECTED_CANDIDATES:
            if epsg not in ('EPSG:4326', 'EPSG:4490'):
                candidates.append(f'{epsg} ({name})')
        result = {'epsg': None, 'type': 'projected', 'feature_count': feat_count, 'bounds': bounds,
                  'candidates': candidates, 'source': 'heuristic'}
        logger.info('启发式判定: 米制投影坐标，候选: %s', candidates)
        return result

    result = {'epsg': None, 'type': 'unknown', 'feature_count': feat_count, 'bounds': bounds,
              'candidates': [], 'source': 'heuristic'}
    logger.warning('无法自动确定坐标系，坐标范围较小')
    return result