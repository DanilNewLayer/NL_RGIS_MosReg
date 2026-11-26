# -*- coding: utf-8 -*-
"""Оформление слоёв по легенде геопортала.

Логика повторяет рендер сайта (rgis.mosreg.ru):
* полигон — заливка цветом ``color`` с прозрачностью 40 % и обводка
  ``outline`` толщиной 1 px;
* линия — цвет ``outline``, 1 px;
* точка — готовая иконка из легенды (base64 PNG 64x64) в масштабе 0.5.
"""

from __future__ import annotations

import base64
import os
import tempfile

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
    QgsSvgMarkerSymbolLayer,
    QgsUnitTypes,
)
try:
    from qgis.core import QgsRasterMarkerSymbolLayer
except ImportError:  # QGIS < 3.20
    QgsRasterMarkerSymbolLayer = None

from qgis.PyQt.QtCore import QStandardPaths
from qgis.PyQt.QtGui import QColor

from . import config

try:
    RENDER_MM = QgsUnitTypes.RenderUnit.RenderMillimeters
except AttributeError:  # QGIS 3.22 и старше
    RENDER_MM = QgsUnitTypes.RenderMillimeters

LEGEND_FAMILY = {
    "POLYGON": "polygon",
    "MULTIPOLYGON": "polygon",
    "LINESTRING": "line",
    "MULTILINESTRING": "line",
    "POINT": "point",
    "MULTIPOINT": "point",
}


def _cache_dir() -> str:
    try:
        location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.CacheLocation
        )
    except AttributeError:  # Qt5
        location = QStandardPaths.writableLocation(QStandardPaths.CacheLocation)
    if not location:
        location = os.path.join(tempfile.gettempdir(), "NL_RGIS_MosReg")
    path = os.path.join(location, "NL_RGIS_MosReg", "icons")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        path = os.path.join(tempfile.gettempdir(), "NL_RGIS_MosReg_icons")
        os.makedirs(path, exist_ok=True)
    return path


def parse_color(value, alpha: float = 1.0, fallback: str = "#84dbaa") -> QColor:
    color = QColor(value if value else fallback)
    if not color.isValid():
        color = QColor(fallback)
    color.setAlphaF(max(0.0, min(1.0, alpha)))
    return color


def rgba_string(color: QColor) -> str:
    return "{},{},{},{}".format(
        color.red(), color.green(), color.blue(), color.alpha()
    )


def default_symbol(family: str):
    """Стиль сайта для слоя без легенды."""
    if family == "polygon":
        symbol = QgsFillSymbol.createSimple({
            "color": _rgba_hex(config.DEFAULT_POLYGON_FILL, config.FILL_ALPHA),
            "outline_color": _rgba_hex(config.DEFAULT_OUTLINE, 0.75),
            "outline_width": str(config.OUTLINE_WIDTH_MM),
            "outline_width_unit": "MM",
        })
        return symbol
    if family == "line":
        return QgsLineSymbol.createSimple({
            "line_color": _rgba_hex(config.DEFAULT_LINE, 0.75),
            "line_width": str(config.OUTLINE_WIDTH_MM),
            "line_width_unit": "MM",
        })
    return QgsMarkerSymbol.createSimple({
        "name": "circle",
        "color": _rgba_hex(config.DEFAULT_POINT, 1.0),
        "size": "2.6",
        "size_unit": "MM",
        "outline_color": _rgba_hex(config.DEFAULT_OUTLINE, 0.9),
        "outline_width": "0.3",
        "outline_width_unit": "MM",
    })


def _rgba_hex(value: str, alpha: float) -> str:
    return rgba_string(parse_color(value, alpha))


def _legend_entries(legend, family: str):
    entries = [entry for entry in legend or [] if isinstance(entry, dict)]
    typed = [
        entry for entry in entries
        if LEGEND_FAMILY.get(str(entry.get("type") or "").upper()) == family
    ]
    return typed or entries


def _safe_name(value) -> str:
    text = str(value or "layer")
    return "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in text)


def _icon_path(source_id, entry) -> str:
    data = entry.get("icon")
    if not isinstance(data, str) or ";base64," not in data:
        return ""
    header, encoded = data.split(",", 1)
    extension = ".svg" if "svg" in header.lower() else ".png"
    folder = _cache_dir()
    path = os.path.join(
        folder,
        f"{_safe_name(source_id)}_{_safe_name(entry.get('id', 0))}{extension}",
    )
    if not os.path.exists(path):
        try:
            with open(path, "wb") as handle:
                handle.write(base64.b64decode(encoded))
        except (OSError, ValueError):
            return ""
    return path if os.path.exists(path) else ""


def _point_symbol(entry, source_id):
    icon = _icon_path(source_id, entry)
    if icon and (QgsRasterMarkerSymbolLayer is not None or icon.lower().endswith(".svg")):
        if icon.lower().endswith(".svg"):
            layer = QgsSvgMarkerSymbolLayer(icon)
            layer.setSize(config.ICON_SIZE_MM)
            layer.setSizeUnit(RENDER_MM)
        else:
            layer = QgsRasterMarkerSymbolLayer(icon)
            layer.setSize(config.ICON_SIZE_MM)
            layer.setSizeUnit(RENDER_MM)
        symbol = QgsMarkerSymbol()
        symbol.changeSymbolLayer(0, layer)
        return symbol

    color = parse_color(entry.get("color") or config.DEFAULT_POINT, 1.0)
    outline = entry.get("outline") or "#39393A"
    return QgsMarkerSymbol.createSimple({
        "name": "circle",
        "color": rgba_string(color),
        "size": "2.6",
        "size_unit": "MM",
        "outline_color": outline,
        "outline_width": "0.3",
        "outline_width_unit": "MM",
    })


def _symbol_for(entry, family: str, source_id):
    if family == "polygon":
        fill = parse_color(entry.get("color"), config.FILL_ALPHA)
        symbol = QgsFillSymbol.createSimple({
            "outline_color": entry.get("outline") or "#2c3136",
            "outline_width": str(config.OUTLINE_WIDTH_MM),
            "outline_width_unit": "MM",
        })
        symbol.setColor(fill)
        return symbol
    if family == "line":
        return QgsLineSymbol.createSimple({
            "line_color": entry.get("outline") or config.DEFAULT_LINE,
            "line_width": str(config.OUTLINE_WIDTH_MM),
            "line_width_unit": "MM",
        })
    return _point_symbol(entry, source_id)


def apply_style(layer, legend, family: str, source_id=None):
    """Ставит на слой категоризированный стиль по ``feature_id``."""
    entries = _legend_entries(legend, family)
    fallback = default_symbol(family)
    source_id = source_id if source_id is not None else layer.id()

    if not entries:
        layer.setRenderer(QgsSingleSymbolRenderer(fallback))
        layer.triggerRepaint()
        return 0

    if len(entries) == 1:
        layer.setRenderer(
            QgsSingleSymbolRenderer(_symbol_for(entries[0], family, source_id))
        )
        layer.triggerRepaint()
        return 1

    categories = []
    seen = set()
    for entry in entries:
        try:
            value = int(entry.get("id"))
        except (TypeError, ValueError):
            continue
        if value in seen:
            continue
        seen.add(value)
        name = str(entry.get("name") or f"Категория {value}")
        categories.append(
            QgsRendererCategory(value, _symbol_for(entry, family, source_id), name)
        )

    if not categories:
        layer.setRenderer(QgsSingleSymbolRenderer(fallback))
        layer.triggerRepaint()
        return 0

    renderer = QgsCategorizedSymbolRenderer("feature_id", categories)
    try:
        renderer.setSourceSymbol(fallback)
    except AttributeError:
        pass
    layer.setRenderer(renderer)
    layer.triggerRepaint()
    return len(categories)
