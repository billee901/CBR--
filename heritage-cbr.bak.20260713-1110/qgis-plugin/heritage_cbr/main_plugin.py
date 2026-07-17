"""第四层：桌面端 — QGIS Python 插件

规划师在 QGIS 中选中一块保护范围区域，
右键点击"CBR 检索相似案例"，插件调用 CBR API，
结果直接叠加到 QGIS 图层。
"""

import json
import requests

from qgis.PyQt.QtWidgets import QAction, QMessageBox, QInputDialog
from qgis.PyQt.QtCore import QVariant
from qgis.core import (
    QgsProject,
    QgsVectorLayer,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsJsonUtils,
)

CBR_API = "http://localhost:8000"


class HeritageCBRPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None

    def initGui(self):
        self.action = QAction("CBR 检索相似案例", self.iface.mainWindow())
        self.action.triggered.connect(self.run_retrieval)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        self.iface.removeToolBarIcon(self.action)

    def run_retrieval(self):
        # 1. 获取选中要素
        layer = self.iface.activeLayer()
        if not layer:
            QMessageBox.warning(None, "提示", "请先选中一个保护范围图层")
            return
        selected = layer.selectedFeatures()
        if not selected:
            QMessageBox.warning(None, "提示", "请先在图层中选中一个要素")
            return

        feat = selected[0]
        centroid = feat.geometry().centroid().asPoint()

        # 2. 输入检索参数
        top_k, ok = QInputDialog.getInt(
            None, "CBR 检索", "返回案例数：", 5, 1, 20
        )
        if not ok:
            return

        # 3. 调用 CBR API
        try:
            resp = requests.post(
                f"{CBR_API}/retrieve",
                json={
                    "center_lon": centroid.x(),
                    "center_lat": centroid.y(),
                    "top_k": top_k,
                },
                timeout=10,
            )
            resp.raise_for_status()
            cases = resp.json().get("top_k", [])
        except Exception as e:
            QMessageBox.critical(None, "错误", f"API 调用失败：{e}")
            return

        if not cases:
            QMessageBox.information(None, "结果", "未找到相似案例")
            return

        # 4. 创建结果图层组
        root = QgsProject.instance().layerTreeRoot()
        result_group = root.insertGroup(0, "CBR 检索结果")

        # 5. 逐个加载案例为内存图层
        for case in cases:
            case_id = case.get("case_id", "unknown")
            case_name = case.get("case_name", case_id)
            sim = case.get("similarity", 0)

            # 获取 GeoJSON
            try:
                gj_resp = requests.get(f"{CBR_API}/cases/{case_id}/geojson", timeout=5)
                gj = gj_resp.json()
            except Exception:
                continue

            if not gj.get("features"):
                continue

            # 创建内存图层
            layer_name = f"{case_name} ({sim:.2f})"
            mem_layer = QgsVectorLayer("Polygon?crs=EPSG:4326", layer_name, "memory")
            provider = mem_layer.dataProvider()

            # 添加字段
            provider.addAttributes([
                QgsField("case_id", QVariant.String),
                QgsField("case_name", QVariant.String),
                QgsField("similarity", QVariant.Double),
                QgsField("heritage_type", QVariant.String),
                QgsField("protection_level", QVariant.String),
            ])
            mem_layer.updateFields()

            # 添加要素
            feature = QgsFeature()
            feature.setFields(provider.fields())
            feature.setAttribute("case_id", case_id)
            feature.setAttribute("case_name", case_name)
            feature.setAttribute("similarity", sim)
            feature.setAttribute("heritage_type", case.get("heritage_type", ""))
            feature.setAttribute("protection_level", case.get("protection_level", ""))

            geom_json = gj["features"][0]["geometry"]
            geom = QgsJsonUtils.geometryFromGeoJson(geom_json)
            feature.setGeometry(geom)
            provider.addFeature(feature)

            mem_layer.updateExtents()
            QgsProject.instance().addMapLayer(mem_layer, False)
            result_group.addLayer(mem_layer)

        QMessageBox.information(
            None,
            "完成",
            f"检索到 {len(cases)} 个相似案例，已加载到 'CBR 检索结果' 组",
        )
