# -*- coding: utf-8 -*-
"""Константы плагина NL_RGIS_MosReg."""

from __future__ import annotations

PLUGIN_NAME = "NL_RGIS_MosReg"
PLUGIN_VERSION = "1.0.0"
PLUGIN_TITLE = "Слои и основы РГИС МО"

MENU_NAME = "&Модули newlayer.ru"
GROUP_NAME = "РГИС Московской области"
PREFIX = "nl_rgis_mosreg"

HOMEPAGE = "https://github.com/DanilNewLayer/NL_RGIS_MosReg#readme"
BRAND_URL = "https://newlayer.ru/"
REPOSITORY = "https://github.com/DanilNewLayer/NL_RGIS_MosReg"
TRACKER = "https://github.com/DanilNewLayer/NL_RGIS_MosReg/issues"
SITE_URL = "https://rgis.mosreg.ru/v3/#/map"
API_BASE = "https://rgis.mosreg.ru/v3/swagger/map"
REFERER = "https://rgis.mosreg.ru/v3/"

FOOTER_TEXT = "разработано в градостроительной мастерской «Новый слой»"

# Сайт отдаёт корректные контуры только на максимальном масштабе:
# при zoom=22 геометрия детальная, при меньших — упрощённая.
ZOOM = 22
REGION_BBOX = (35.034296, 54.157282, 40.334356, 57.048314)

# Дробление запроса на захватки.
WORKERS = 4
REQUEST_TIMEOUT = 45
MAX_REQUESTS_PER_LAYER = 250
MIN_TILE_SIZE = 0.0015
SOFT_FEATURE_LIMIT = 1500

# Оформление повторяет рендер сайта: заливка 40 %, обводка 1 px.
FILL_ALPHA = 0.4
OUTLINE_WIDTH_MM = 0.26
ICON_SIZE_MM = 8.47
DEFAULT_POLYGON_FILL = "#84dbaa"
DEFAULT_OUTLINE = "#078457"
DEFAULT_LINE = "#078457"
DEFAULT_POINT = "#84dbaa"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
