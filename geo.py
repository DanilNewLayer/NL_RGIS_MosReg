# -*- coding: utf-8 -*-
"""Охват загрузки: окно карты или экстент слоя -> bbox WGS84.

Охват всегда берётся в системе координат источника (проект для окна карты,
слой для его экстента) и только потом пересчитывается в EPSG:4326.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsRectangle,
)

WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")
MERCATOR_MAX_LAT = 85.05112878


class ExtentError(Exception):
    """Охват нельзя использовать: пустой или вне проекции."""


@dataclass
class ExtentInfo:
    west: float
    south: float
    east: float
    north: float
    width_deg: float
    height_deg: float
    km_width: float
    km_height: float
    zoom: int

    @property
    def bbox(self):
        return (self.west, self.south, self.east, self.north)


def _valid_rect(rect: QgsRectangle) -> bool:
    if rect is None or rect.isNull():
        return False
    values = (rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum())
    if not all(math.isfinite(value) for value in values):
        return False
    return rect.width() > 0 and rect.height() > 0


def estimate_zoom(width_deg: float, canvas_width_px: int) -> int:
    """Оценка web-zoom по ширине охвата и ширине холста QGIS."""
    if width_deg <= 0 or canvas_width_px <= 0:
        return 1
    degrees_per_pixel = width_deg / float(canvas_width_px)
    world_pixels = 360.0 / degrees_per_pixel
    zoom = math.log(max(world_pixels, 1.0) / 256.0, 2)
    return max(1, min(18, int(round(zoom))))


def build_extent(rect: QgsRectangle, src_crs, canvas_width_px: int) -> ExtentInfo:
    if not _valid_rect(rect):
        raise ExtentError("Охват пустой. Приблизьте карту или выберите другой слой.")
    if src_crs is None or not src_crs.isValid():
        raise ExtentError("Не удалось определить систему координат охвата.")

    bbox = rect
    if src_crs != WGS84:
        try:
            transform = QgsCoordinateTransform(
                src_crs, WGS84, QgsProject.instance().transformContext()
            )
            bbox = transform.transformBoundingBox(rect)
        except Exception as exc:  # noqa: BLE001 - QgsCsException
            raise ExtentError(
                "Не удалось пересчитать охват в WGS84. Проверьте систему координат."
            ) from exc

    if bbox is None or bbox.isNull():
        raise ExtentError("Не удалось пересчитать охват в WGS84.")

    west = max(-180.0, min(180.0, bbox.xMinimum()))
    east = max(-180.0, min(180.0, bbox.xMaximum()))
    south = max(-MERCATOR_MAX_LAT, min(MERCATOR_MAX_LAT, bbox.yMinimum()))
    north = max(-MERCATOR_MAX_LAT, min(MERCATOR_MAX_LAT, bbox.yMaximum()))
    width_deg = east - west
    height_deg = north - south
    if width_deg <= 0 or height_deg <= 0:
        raise ExtentError("Охват вырожден в линию. Приблизьте карту.")

    mid_lat = (south + north) / 2.0
    km_width = width_deg * 111.32 * max(0.02, math.cos(math.radians(mid_lat)))
    km_height = height_deg * 110.57
    return ExtentInfo(
        west=west,
        south=south,
        east=east,
        north=north,
        width_deg=width_deg,
        height_deg=height_deg,
        km_width=km_width,
        km_height=km_height,
        zoom=estimate_zoom(width_deg, canvas_width_px),
    )


def extent_from_canvas(iface, canvas_width_px: int) -> ExtentInfo:
    canvas = iface.mapCanvas()
    crs = canvas.mapSettings().destinationCrs()
    if crs is None or not crs.isValid():
        crs = QgsProject.instance().crs()
    return build_extent(canvas.extent(), crs, canvas_width_px)


def extent_from_layer(layer, canvas_width_px: int) -> ExtentInfo:
    if layer is None:
        raise ExtentError("Выберите слой для загрузки.")
    crs = layer.crs()
    if crs is None or not crs.isValid():
        crs = QgsProject.instance().crs()
    return build_extent(layer.extent(), crs, canvas_width_px)


def format_distance(km: float) -> str:
    if km >= 10:
        return f"{km:.0f} км"
    if km >= 1:
        return f"{km:.1f} км"
    return f"{km * 1000:.0f} м"


def bbox_size_km(bbox):
    west, south, east, north = bbox
    mid_lat = (south + north) / 2.0
    width = (east - west) * 111.32 * max(0.02, math.cos(math.radians(mid_lat)))
    height = (north - south) * 110.57
    return abs(width), abs(height)
