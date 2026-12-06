# -*- coding: utf-8 -*-
"""Фоновая загрузка слоёв и раскладка по группам проекта."""

from __future__ import annotations

from qgis.core import (
    QgsLayerTreeGroup,
    QgsLayerTreeLayer,
    QgsProject,
    QgsRasterLayer,
    QgsTask,
)
from qgis.PyQt.QtCore import pyqtSignal

from . import config
from .api import RgisClient
from .catalog import BASEMAP_GROUP
from .tiling import fetch_layer


class LoadTask(QgsTask):
    """Скачивает выбранные слои; слои QGIS создаёт главный поток."""

    layerLoaded = pyqtSignal(int, object, object, object)
    layerEmpty = pyqtSignal(int, str)
    layerFailed = pyqtSignal(int, str)
    layerStatus = pyqtSignal(int, str)

    def __init__(self, items, bbox):
        super().__init__("Загрузка слоёв РГИС МО", QgsTask.Flag.CanCancel)
        self.items = list(items)
        self.bbox = bbox
        self.client = None

    def run(self):  # noqa: C901 - линейный сценарий загрузки
        self.client = RgisClient()
        total = len(self.items)
        try:
            for index, layer_info in enumerate(self.items):
                if self.isCanceled():
                    return False
                self.setProgress(100.0 * index / max(1, total))

                try:
                    legend = self.client.legend(layer_info.id)
                except Exception:  # noqa: BLE001 - легенда не критична
                    legend = []

                result = fetch_layer(
                    self.client,
                    layer_info,
                    self.bbox,
                    is_cancelled=self.isCanceled,
                )
                self.layerStatus.emit(index, result.summary())

                if result.features:
                    self.layerLoaded.emit(
                        index, result.features, legend, result
                    )
                elif result.errors:
                    self.layerFailed.emit(index, result.errors[0])
                else:
                    self.layerEmpty.emit(index, "нет объектов в выбранном охвате")

            self.setProgress(100.0)
            return True
        finally:
            if self.client is not None:
                self.client.close()
                self.client = None


# ------------------------------------------------------------------ project


def _find_child_group(parent: QgsLayerTreeGroup, title: str):
    for child in parent.children():
        if isinstance(child, QgsLayerTreeGroup) and child.name() == title:
            return child
    return None


def prepare_groups(categories):
    """Создаёт корневую группу и подгруппы разделов; возвращает словарь."""
    root = QgsProject.instance().layerTreeRoot()
    group = _find_child_group(root, config.GROUP_NAME)
    if group is None:
        group = root.insertGroup(0, config.GROUP_NAME)

    subgroups = {}
    for title in categories:
        subgroup = _find_child_group(group, title)
        if subgroup is None:
            subgroup = group.addGroup(title)
            subgroup.setExpanded(False)
        subgroups[title] = subgroup
    return group, subgroups


def _order_of(node) -> float:
    if isinstance(node, QgsLayerTreeLayer):
        layer = node.layer()
        if layer is not None:
            value = layer.customProperty("rgis_order")
            try:
                return float(value)
            except (TypeError, ValueError):
                return float("inf")
    return float("inf")


def insert_ordered(subgroup: QgsLayerTreeGroup, layer, order: int):
    """Вставляет слой так, чтобы порядок совпадал с каталогом сайта."""
    layer.setCustomProperty("rgis_order", order)
    position = len(subgroup.children())
    for index, node in enumerate(subgroup.children()):
        if _order_of(node) > order:
            position = index
            break
    subgroup.insertLayer(position, layer)


def add_vector_layer(layer, subgroup, order: int):
    QgsProject.instance().addMapLayer(layer, False)
    insert_ordered(subgroup, layer, order)


def create_wms_layer(layer_info, display_name: str):
    """Пробует создать WMS-слой растровой карты СТП."""
    base = layer_info.wms_url.strip()
    if base.startswith("/"):
        base = "https://rgis.mosreg.ru" + base
    separator = "&" if "?" in base else "?"
    url = f"{base}{separator}SERVICE=WMS&VERSION=1.1.1"
    uri = (
        f"url={url}&layers={layer_info.wms_layers}&styles="
        "&format=image/png&crs=EPSG:3857&dpiMode=7&featureCount=10"
    )
    layer = QgsRasterLayer(uri, display_name, "wms")
    if not layer.isValid():
        return None
    layer.setCustomProperty("rgis_layer_id", layer_info.id)
    layer.setCustomProperty("rgis_source", "rgis.mosreg.ru")
    return layer


def add_basemap_layer(layer, order: int):
    """Кладёт основу в группу под слоями РГИС, но над старыми подложками."""
    root = QgsProject.instance().layerTreeRoot()
    group = _find_child_group(root, BASEMAP_GROUP)
    if group is None:
        layer_group = _find_child_group(root, config.GROUP_NAME)
        if layer_group is not None:
            children = list(root.children())
            index = children.index(layer_group) + 1
        else:
            index = 0
        group = root.insertGroup(index, BASEMAP_GROUP)
    layer.setCustomProperty("rgis_order", order)
    QgsProject.instance().addMapLayer(layer, False)
    group.insertLayer(min(order, len(group.children())), layer)
    group.setExpanded(False)
    return group


def create_basemap_layer(layer_info, display_name: str):
    """Создаёт XYZ-слой картографической основы РГИС МО."""
    uri = (
        f"type=xyz&url={layer_info.wms_url}"
        f"&zmin=0&zmax={int(layer_info.max_zoom)}"
    )
    layer = QgsRasterLayer(uri, display_name, "wms")
    if not layer.isValid():
        return None
    layer.setCustomProperty("rgis_layer_id", layer_info.id)
    layer.setCustomProperty("rgis_source", "rgis.mosreg.ru")
    layer.setCustomProperty("rgis_basemap", 1)
    try:
        layer.setAttribution("РГИС Московской области")
    except AttributeError:
        pass
    return layer
