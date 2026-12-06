# -*- coding: utf-8 -*-
"""Захватки (тайлы) и объединение GeoJSON.

Сервер отдаёт не больше ``max_features`` объектов на запрос и молча
обрезает выборку. Поэтому большой охват делится на четыре части, пока
ответ не перестанет упираться в лимит. Геометрия запрашивается на
zoom=22 — только на этом масштабе контуры на сайте детальные.
"""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from . import config
from .api import RgisClient, RgisError

BBox = Tuple[float, float, float, float]


def split_bbox(bbox: BBox) -> List[BBox]:
    """Делит охват на четыре четверти."""
    xmin, ymin, xmax, ymax = bbox
    mid_x = (xmin + xmax) / 2.0
    mid_y = (ymin + ymax) / 2.0
    return [
        (xmin, ymin, mid_x, mid_y),
        (mid_x, ymin, xmax, mid_y),
        (xmin, mid_y, mid_x, ymax),
        (mid_x, mid_y, xmax, ymax),
    ]


def bbox_width(bbox: BBox) -> float:
    return max(0.0, bbox[2] - bbox[0])


def bbox_height(bbox: BBox) -> float:
    return max(0.0, bbox[3] - bbox[1])


def splittable(bbox: BBox, depth: int) -> bool:
    if depth >= 8:
        return False
    return (
        bbox_width(bbox) > config.MIN_TILE_SIZE
        and bbox_height(bbox) > config.MIN_TILE_SIZE
    )


def feature_key(feature: dict) -> Tuple[str, str]:
    """Ключ дедупликации: id объекта или хеш геометрии и подписи."""
    feature_id = feature.get("id")
    if feature_id is not None:
        return ("id", str(feature_id))
    payload = json.dumps(
        [feature.get("geometry"), (feature.get("properties") or {}).get("label")],
        sort_keys=True,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return ("hash", digest)


@dataclass
class TileResult:
    features: List[dict] = field(default_factory=list)
    requests: int = 0
    capped_tiles: int = 0
    incomplete: bool = False
    errors: List[str] = field(default_factory=list)

    def summary(self) -> str:
        parts = [f"{len(self.features)} объектов", f"{self.requests} запросов"]
        if self.capped_tiles:
            parts.append(f"{self.capped_tiles} крупных захваток")
        if self.incomplete:
            parts.append("охват сокращён")
        return ", ".join(parts)


def fetch_layer(
    client: RgisClient,
    layer,
    bbox: BBox,
    is_cancelled: Optional[Callable[[], bool]] = None,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> TileResult:
    """Скачивает слой захватками и возвращает уникальные объекты."""
    result = TileResult()
    queue: List[Tuple[BBox, int]] = [(tuple(bbox), 0)]
    seen: Dict[Tuple[str, str], dict] = {}
    request_cap = getattr(layer, "max_features", None)
    split_at = min(
        request_cap if request_cap else config.SOFT_FEATURE_LIMIT,
        config.SOFT_FEATURE_LIMIT,
    )

    with ThreadPoolExecutor(max_workers=config.WORKERS) as pool:
        while queue:
            if is_cancelled is not None and is_cancelled():
                result.incomplete = True
                break
            if result.requests >= config.MAX_REQUESTS_PER_LAYER:
                result.incomplete = True
                break

            wave = queue[: config.WORKERS]
            del queue[: config.WORKERS]
            futures = {}
            for tile, depth in wave:
                futures[pool.submit(client.features, layer.id, tile)] = (tile, depth)

            for future in as_completed(futures):
                tile, depth = futures[future]
                result.requests += 1
                try:
                    features = future.result()
                except (RgisError, OSError, ValueError) as exc:
                    message = str(exc)
                    if message not in result.errors:
                        result.errors.append(message)
                    continue

                for feature in features:
                    key = feature_key(feature)
                    if key not in seen:
                        seen[key] = feature

                over_limit = len(features) >= split_at
                if over_limit:
                    result.capped_tiles += 1
                    if splittable(tile, depth):
                        queue.extend((part, depth + 1) for part in split_bbox(tile))

                if on_progress is not None:
                    on_progress(result.requests, len(queue))

    result.features = list(seen.values())
    return result


def geometry_family(feature: dict) -> str:
    """Семейство геометрии объекта: polygon / line / point / unknown."""
    geometry = feature.get("geometry") or {}
    geom_type = str(geometry.get("type") or "")
    if geom_type in ("Polygon", "MultiPolygon"):
        return "polygon"
    if geom_type in ("LineString", "MultiLineString"):
        return "line"
    if geom_type in ("Point", "MultiPoint"):
        return "point"
    return "unknown"


def group_by_family(features: Iterable[dict]) -> Dict[str, List[dict]]:
    groups: Dict[str, List[dict]] = {"polygon": [], "line": [], "point": []}
    for feature in features:
        family = geometry_family(feature)
        if family in groups:
            groups[family].append(feature)
    return groups
