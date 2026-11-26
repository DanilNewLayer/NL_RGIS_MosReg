# -*- coding: utf-8 -*-
"""Сборка слоёв QGIS из GeoJSON геопортала."""

from __future__ import annotations

import json
import re

from qgis.core import (
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsJsonUtils,
    QgsProject,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant

from .styling import apply_style
from .tiling import group_by_family

FAMILY_TITLES = {
    "polygon": "полигоны",
    "line": "линии",
    "point": "точки",
}

FAMILY_GEOMETRY = {
    "polygon": "Polygon",
    "line": "LineString",
    "point": "Point",
}

LEGEND_FIELDS = (
    "legend_id",
    "legend_name",
    "legend_code",
    "legend_color",
    "legend_outline",
)


def unique_layer_name(base_name: str) -> str:
    base_name = (base_name or "Слой РГИС МО").strip() or "Слой РГИС МО"
    names = {layer.name() for layer in QgsProject.instance().mapLayers().values()}
    if base_name not in names:
        return base_name
    index = 2
    while f"{base_name} ({index})" in names:
        index += 1
    return f"{base_name} ({index})"


def _geometry_from_geojson(geometry: dict):
    """GeoJSON -> QgsGeometry с запасным путём для QGIS < 3.28."""
    data = json.dumps(geometry or {})
    parser = getattr(QgsJsonUtils, "geometryFromGeoJson", None)
    if parser is not None:
        return parser(data)
    feature_collection = {
        "type": "Feature",
        "geometry": geometry,
        "properties": {},
    }
    features = QgsJsonUtils.stringToFeatureList(
        json.dumps(feature_collection), QgsFields()
    )
    if features:
        return QgsGeometry(features[0].geometry())
    return QgsGeometry()


def _is_multipart(geometry) -> bool:
    try:
        return bool(geometry.isMultipart())
    except AttributeError:
        return False


def _geometry_type(features, family: str) -> str:
    multipart = any(
        str((feature.get("geometry") or {}).get("type") or "").startswith("Multi")
        for feature in features
    )
    base = FAMILY_GEOMETRY[family]
    return ("Multi" + base) if multipart else base


def _number(value):
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None


def _legend_code(name) -> str:
    """«Ж-1 (3100120)» -> «Ж-1», «Т (3100130)» -> «Т»."""
    text = str(name or "").strip()
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text)
    text = re.sub(r"\s+\d{5,}$", "", text)
    return text.strip()


def _legend_map(legend):
    result = {}
    for entry in legend or []:
        try:
            result[int(entry.get("id"))] = entry
        except (TypeError, ValueError):
            continue
    return result


def _field_type(values):
    present = [value for value in values if value is not None and value != ""]
    if not present:
        return QVariant.String
    if all(isinstance(value, bool) for value in present):
        return QVariant.Int
    if all(
        isinstance(value, int) and not isinstance(value, bool)
        for value in present
    ):
        return QVariant.LongLong
    if all(
        isinstance(value, (int, float)) and not isinstance(value, bool)
        for value in present
    ):
        return QVariant.Double
    return QVariant.String


def _convert(value, field_type):
    if value is None or value == "":
        return None
    if field_type == QVariant.Int:
        try:
            return int(bool(value)) if isinstance(value, bool) else int(value)
        except (TypeError, ValueError):
            return None
    if field_type == QVariant.LongLong:
        return _number(value)
    if field_type == QVariant.Double:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _schema(features, legend):
    """Поля слоя: все свойства ответа сервера + поля легенды."""
    property_keys = []
    for feature in features:
        for key in (feature.get("properties") or {}):
            if key not in property_keys:
                property_keys.append(key)

    fields = []
    types = {}
    used = set()

    def add(name: str, field_type):
        if name in used:
            return
        used.add(name)
        fields.append(QgsField(name, field_type))
        types[name] = field_type

    add("feature_id", QVariant.Int)
    if legend:
        add("legend_code", QVariant.String)
        add("legend_name", QVariant.String)
    add("label", QVariant.String)
    if "numberarea" in property_keys:
        add("numberarea", QVariant.LongLong)
    if legend:
        add("legend_id", QVariant.Int)
        add("legend_color", QVariant.String)
        add("legend_outline", QVariant.String)
    add(
        "geojson_id",
        _field_type([feature.get("id") for feature in features]),
    )

    for key in property_keys:
        if key in used:
            continue
        add(key, _field_type([
            (feature.get("properties") or {}).get(key)
            for feature in features
        ]))
    return fields, types, _legend_map(legend)


def _attributes(feature, types, legend_by_id):
    properties = feature.get("properties") or {}
    feature_id = _number(properties.get("feature_id"))
    entry = legend_by_id.get(feature_id) if feature_id is not None else None

    values = []
    for name, field_type in types.items():
        if name == "feature_id":
            value = feature_id if feature_id is not None else -1
        elif name == "label":
            value = str(properties.get("label") or "")
        elif name == "numberarea":
            value = _number(properties.get("numberarea"))
        elif name == "geojson_id":
            value = _convert(feature.get("id"), field_type)
        elif name == "legend_id":
            value = feature_id if entry is not None else None
        elif name == "legend_name":
            value = str(entry.get("name") or "") if entry else ""
        elif name == "legend_code":
            value = _legend_code(entry.get("name")) if entry else ""
            if not value and feature_id is not None:
                value = str(feature_id)
        elif name == "legend_color":
            value = str(entry.get("color") or "") if entry else ""
        elif name == "legend_outline":
            value = str(entry.get("outline") or "") if entry else ""
        else:
            value = _convert(properties.get(name), field_type)
        values.append(value)
    return values


def _build_one(layer_info, features, legend, family, display_name):
    geometry_type = _geometry_type(features, family)
    layer = QgsVectorLayer(
        f"{geometry_type}?crs=EPSG:4326", display_name, "memory"
    )
    if not layer.isValid():
        raise RuntimeError("Не удалось создать временный слой QGIS.")

    fields, types, legend_by_id = _schema(features, legend)
    provider = layer.dataProvider()
    if not provider.addAttributes(fields):
        raise RuntimeError("Не удалось создать поля слоя.")
    layer.updateFields()

    prepared = []
    skipped = 0
    for feature in features:
        geometry = _geometry_from_geojson(feature.get("geometry") or {})
        if geometry.isNull() or geometry.isEmpty():
            skipped += 1
            continue
        if geometry_type.startswith("Multi"):
            try:
                if not _is_multipart(geometry):
                    geometry.convertToMultiType()
            except (AttributeError, TypeError):
                pass

        qgs_feature = QgsFeature(layer.fields())
        qgs_feature.setGeometry(geometry)
        qgs_feature.setAttributes(_attributes(feature, types, legend_by_id))
        prepared.append(qgs_feature)

    if not prepared:
        return None

    if not provider.addFeatures(prepared):
        raise RuntimeError("Провайдер памяти не принял объекты слоя.")
    layer.updateExtents()

    layer.setCustomProperty("rgis_layer_id", layer_info.id)
    layer.setCustomProperty("rgis_title", layer_info.name)
    layer.setCustomProperty("rgis_source", "rgis.mosreg.ru")
    layer.setCustomProperty("rgis_family", family)
    layer.setCustomProperty("rgis_skipped", skipped)

    apply_style(layer, legend, family, layer_info.id)
    return layer


def build_layers(layer_info, features, legend):
    """Создаёт один или несколько слоёв QGIS для записи каталога.

    Если в ответе смешаны полигоны и точки, получится два слоя:
    «Название — полигоны» и «Название — точки».
    """
    groups = group_by_family(features)
    families = [family for family in ("polygon", "line", "point") if groups[family]]
    if not families:
        return []

    single = len(families) == 1
    layers = []
    for family in families:
        display_name = layer_info.name
        if not single:
            display_name = f"{layer_info.name} — {FAMILY_TITLES[family]}"
        layer = _build_one(
            layer_info, groups[family], legend, family, unique_layer_name(display_name)
        )
        if layer is not None:
            layers.append(layer)
    return layers
