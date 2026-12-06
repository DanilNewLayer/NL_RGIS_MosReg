# -*- coding: utf-8 -*-
"""HTTP-клиент геопортала РГИС МО.

Портал отдаёт векторные слои как GeoJSON:

    /v3/swagger/map/layer?SERVICE=GeoJSON&layer=379&zoom=22&bbox=...

и легенду (цвета, обводки, иконки) отдельным запросом:

    /v3/swagger/map/legend?layer=379

Оба ответа используются без изменений: цвета и иконки берутся из легенды,
геометрия — из GeoJSON на максимальном zoom.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
import urllib.request

from . import config

LOGGER = logging.getLogger(__name__)

# Геопортал доступен только по http/https: схемы file:, ftp: и
# пользовательские схемы запрещены.
_ALLOWED_SCHEMES = frozenset(("http", "https"))
_OPENER = urllib.request.build_opener()

try:  # QGIS обычно поставляется с requests; urllib остаётся запасным вариантом
    import requests
except ImportError:  # pragma: no cover - зависит от сборки QGIS
    requests = None


class RgisError(Exception):
    """Ошибка запроса к геопорталу."""


def bbox_string(bbox) -> str:
    """bbox=(xmin, ymin, xmax, ymax) -> строка для параметра bbox."""
    return ",".join(f"{float(value):.6f}" for value in bbox)


def _open_url(request, timeout):
    """Открывает URL только с разрешённой схемой (http или https)."""
    scheme = urllib.parse.urlsplit(request.full_url).scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise RgisError(f"Запрещённая схема URL: {scheme or 'не указана'}")
    return _OPENER.open(request, timeout=timeout)


def _error_message(payload, status: int) -> str:
    if isinstance(payload, dict):
        message = payload.get("message") or payload.get("error")
        if message:
            return str(message)
    return f"HTTP {status}"


class RgisClient:
    """Клиент map-API РГИС МО. Потокобезопасен: сессия своя в каждом потоке."""

    def __init__(self, timeout: int = None):
        self.timeout = timeout or config.REQUEST_TIMEOUT
        self._local = threading.local()
        self._sessions = []
        self._lock = threading.Lock()

    def _session(self):
        if requests is None:
            return None
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update({
                "User-Agent": config.USER_AGENT,
                "Referer": config.REFERER,
                "Accept": "application/json, */*",
            })
            self._local.session = session
            with self._lock:
                self._sessions.append(session)
        return session

    def close(self):
        with self._lock:
            sessions = list(self._sessions)
            self._sessions.clear()
        for session in sessions:
            try:
                session.close()
            except Exception as exc:  # noqa: BLE001 - закрытие не должно ломать остановку
                LOGGER.debug("Не удалось закрыть HTTP-сессию: %s", exc)
        self._local = threading.local()

    # ------------------------------------------------------------- transport
    def _get_json(self, path: str, params: dict):
        url = config.API_BASE + path
        session = self._session()
        last_error = None
        for attempt in range(2):
            try:
                if session is not None:
                    response = session.get(url, params=params, timeout=self.timeout)
                    status = response.status_code
                    body = response.content
                else:
                    query = urllib.parse.urlencode(params)
                    request = urllib.request.Request(
                        url + ("?" + query if query else ""),
                        headers={
                            "User-Agent": config.USER_AGENT,
                            "Referer": config.REFERER,
                            "Accept": "application/json, */*",
                        },
                    )
                    with _open_url(request, self.timeout) as response:
                        status = getattr(response, "status", 200)
                        body = response.read()
            except (requests.RequestException if requests else OSError) as exc:
                last_error = exc
                if attempt == 0:
                    time.sleep(0.6)
                    continue
                raise RgisError(f"Сеть недоступна: {exc}") from exc

            try:
                payload = json.loads(body.decode("utf-8", "replace"))
            except ValueError:
                payload = None

            if status != 200:
                message = _error_message(payload, status)
                if "отсутствует" in message or "does not exist" in message:
                    raise RgisError(message)
                last_error = RgisError(message)
                if attempt == 0:
                    time.sleep(0.6)
                    continue
                raise last_error

            if payload is None:
                raise RgisError("Геопортал вернул ответ, который не является JSON.")
            return payload
        raise RgisError(str(last_error or "неизвестная ошибка"))

    # ------------------------------------------------------------------ API
    def legend(self, layer_id: int):
        """Легенда слоя: список категорий с цветами и иконками."""
        payload = self._get_json("/legend", {"layer": int(layer_id)})
        return payload if isinstance(payload, list) else []

    def features(self, layer_id: int, bbox, zoom: int = None):
        """Одна захватка: объекты слоя, пересекающие bbox."""
        params = {
            "SERVICE": "GeoJSON",
            "layer": int(layer_id),
            "zoom": int(zoom or config.ZOOM),
            "bbox": bbox_string(bbox),
        }
        payload = self._get_json("/layer", params)
        if not isinstance(payload, dict):
            raise RgisError("Неожиданный формат GeoJSON.")
        features = payload.get("features")
        return features if isinstance(features, list) else []
