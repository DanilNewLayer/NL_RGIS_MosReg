# -*- coding: utf-8 -*-
"""Фирменное окно NL_RGIS_MosReg."""

from __future__ import annotations

import os

from qgis.core import (
    QgsApplication,
    QgsMapLayer,
    QgsProject,
    QgsSettings,
)
from qgis.PyQt.QtCore import QSize, Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from . import config, geo
from .builder import build_layers, unique_layer_name
from .catalog import BASEMAPS, GROUPS, LAYERS
from .loader import (
    LoadTask,
    add_basemap_layer,
    add_vector_layer,
    create_basemap_layer,
    create_wms_layer,
    prepare_groups,
)
from .ui import ClickableLabel, apply_theme_text, build_stylesheet, theme_icon

LAYER_ROLE = Qt.ItemDataRole.UserRole


class RgisLayersDialog(QDialog):
    def __init__(self, iface, parent=None):
        super().__init__(parent or iface.mainWindow())
        self.iface = iface
        self.task = None
        self.subgroups = {}
        self._style_refreshed = False
        self._closing = False
        self._meta = {}
        self.basemap_checks = {}
        self._build_meta()
        self.setWindowTitle(f"{config.PLUGIN_NAME} — {config.PLUGIN_TITLE}")
        self.resize(1060, 860)
        self.setMinimumSize(920, 720)
        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self._build_ui()
        self.setStyleSheet(build_stylesheet(self.palette()))
        apply_theme_text(self)
        self._restore_window_state()
        self._reload_layers()
        self._update_actions()
        self._update_extent_info()
        self._log("Геопортал: rgis.mosreg.ru. Контуры запрашиваются на zoom 22.")
        self._log(
            "Стили слоёв — из легенды сайта; основы — тайлы РГИС МО."
        )
        try:
            self.iface.mapCanvas().extentsChanged.connect(self._update_extent_info)
        except (AttributeError, TypeError):
            pass

    # --------------------------------------------------------------- catalog
    def _build_meta(self):
        for title, items in GROUPS:
            for order, layer in enumerate(items):
                self._meta[layer.id] = (title, order)

    # ------------------------------------------------------------------ UI
    def _build_header(self):
        header = QFrame()
        header.setObjectName("Header")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 12, 16, 12)
        logo_path = os.path.join(
            os.path.dirname(__file__), "assets", "newlayer_logo.png"
        )
        if os.path.exists(logo_path):
            pixmap = QPixmap(logo_path)
            if not pixmap.isNull():
                pixmap = pixmap.scaledToHeight(
                    48, Qt.TransformationMode.SmoothTransformation
                )
                logo = ClickableLabel()
                logo.setObjectName("Logo")
                logo.setPixmap(pixmap)
                logo.setFixedSize(pixmap.size())
                logo.setCursor(Qt.CursorShape.PointingHandCursor)
                logo.setToolTip("newlayer.ru — градостроительная мастерская «Новый слой»")
                logo.clicked.connect(
                    lambda: QDesktopServices.openUrl(QUrl(config.BRAND_URL))
                )
                layout.addWidget(logo)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        title = QLabel(config.PLUGIN_NAME)
        title.setObjectName("HeaderTitle")
        subtitle = QLabel("Слои и картографические основы РГИС Московской области")
        subtitle.setObjectName("HeaderSubtitle")
        subtitle.setWordWrap(True)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        layout.addLayout(titles, 1)

        link = QLabel(
            f"<a style='color:#ffffff;text-decoration:none;' "
            f"href='{config.SITE_URL}'>rgis.mosreg.ru</a>"
        )
        link.setObjectName("HeaderLink")
        link.setOpenExternalLinks(True)
        link.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(link, 0, Qt.AlignmentFlag.AlignTop)
        return header

    def _build_area_group(self):
        group = QGroupBox("Охват загрузки")
        group.setMinimumWidth(460)
        group.setMaximumWidth(460)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(5)

        self.radio_canvas = QRadioButton("Текущее окно карты")
        self.radio_canvas.setChecked(True)
        self.radio_layer = QRadioButton("Охват слоя")

        self.canvas_hint = QLabel(
            "Видимый прямоугольник карты в любой системе координат проекта."
        )
        self.canvas_hint.setObjectName("Hint")
        self.canvas_hint.setWordWrap(True)
        layout.addWidget(self.radio_canvas)
        layout.addWidget(self.canvas_hint)
        layout.addSpacing(4)
        layout.addWidget(self.radio_layer)

        layer_row = QHBoxLayout()
        layer_row.setSpacing(4)
        self.layer_combo = QComboBox()
        self.layer_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.layer_combo.setMinimumContentsLength(16)
        self.layer_combo.setMaximumWidth(340)
        self.layer_combo.currentIndexChanged.connect(self._update_extent_info)
        self.refresh_layers_btn = QToolButton()
        self.refresh_layers_btn.setIcon(theme_icon("mActionRefresh.svg") or QIcon())
        self.refresh_layers_btn.setIconSize(QSize(18, 18))
        self.refresh_layers_btn.setToolTip("Обновить список слоёв проекта")
        self.refresh_layers_btn.clicked.connect(self._reload_layers)
        layer_row.addWidget(self.layer_combo, 1)
        layer_row.addWidget(self.refresh_layers_btn)
        layout.addLayout(layer_row)

        self.extent_info = QLabel("")
        self.extent_info.setObjectName("Hint")
        self.extent_info.setWordWrap(True)
        layout.addWidget(self.extent_info)

        self.extent_warning = QLabel("")
        self.extent_warning.setObjectName("Warning")
        self.extent_warning.setWordWrap(True)
        self.extent_warning.setVisible(False)
        layout.addWidget(self.extent_warning)

        self.radio_canvas.toggled.connect(self._on_extent_mode_changed)
        self.radio_layer.toggled.connect(self._on_extent_mode_changed)
        return group

    def _build_top_row(self):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(
            self._build_area_group(), 0, Qt.AlignmentFlag.AlignTop
        )
        row.addWidget(
            self._build_basemap_group(), 1, Qt.AlignmentFlag.AlignTop
        )
        return row

    def _build_basemap_group(self):
        group = QGroupBox("Картографические основы")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(4)

        note = QLabel("Можно отметить несколько основ. Тайлы РГИС МО.")
        note.setObjectName("Hint")
        note.setWordWrap(True)
        layout.addWidget(note)

        for layer in BASEMAPS:
            check = QCheckBox(layer.name)
            check.setToolTip(
                f"Картографическая основа РГИС МО · тайлы до z{layer.max_zoom}"
            )
            check.toggled.connect(self._update_basemap_button)
            self.basemap_checks[layer.id] = check
            layout.addWidget(check)

        layout.addStretch(1)
        self.basemap_load_btn = QPushButton("Загрузить основы")
        self.basemap_load_btn.setIcon(theme_icon("mActionAddLayer.svg") or QIcon())
        self.basemap_load_btn.setToolTip(
            "Добавить отмеченные картографические основы в проект"
        )
        self.basemap_load_btn.setEnabled(False)
        self.basemap_load_btn.clicked.connect(self._load_basemaps)
        layout.addWidget(self.basemap_load_btn)
        return group

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)
        root.addWidget(self._build_header())

        intro = QLabel(
            "Отметьте слои геопортала и, при необходимости, картографическую "
            f"основу. Слои создаются в группе «{config.GROUP_NAME}» с цветами, "
            "обводками и иконками сайта."
        )
        intro.setObjectName("Hint")
        intro.setWordWrap(True)
        root.addWidget(intro)

        root.addLayout(self._build_top_row())

        tree_group = QGroupBox("Слои геопортала")
        tree_layout = QVBoxLayout(tree_group)
        tree_layout.setContentsMargins(8, 8, 8, 8)
        tree_layout.setSpacing(6)

        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск слоя по названию или ID…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_tree)
        search_row.addWidget(self.search, 1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Count")
        search_row.addWidget(self.count_label)
        tree_layout.addLayout(search_row)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Слой", "ID"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setColumnWidth(0, 700)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.tree.header().resizeSection(1, 70)
        self._fill_tree()
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.setMinimumHeight(220)
        tree_layout.addWidget(self.tree)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.select_all_btn = QToolButton()
        self.select_all_btn.setIcon(theme_icon("mActionSelectAll.svg") or QIcon())
        self.select_all_btn.setText("Все")
        self.select_all_btn.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.select_all_btn.setToolTip("Отметить все видимые слои")
        self.select_all_btn.clicked.connect(lambda: self._set_all(True))
        self.select_none_btn = QToolButton()
        self.select_none_btn.setIcon(theme_icon("mActionDeselectAll.svg") or QIcon())
        self.select_none_btn.setText("Ничего")
        self.select_none_btn.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.select_none_btn.setToolTip("Снять все отметки")
        self.select_none_btn.clicked.connect(lambda: self._set_all(False))
        self.expand_btn = QToolButton()
        self.expand_btn.setIcon(theme_icon("mActionExpandTree.svg") or QIcon())
        self.expand_btn.setText("Развернуть")
        self.expand_btn.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.expand_btn.clicked.connect(self.tree.expandAll)
        self.collapse_btn = QToolButton()
        self.collapse_btn.setIcon(theme_icon("mActionCollapseTree.svg") or QIcon())
        self.collapse_btn.setText("Свернуть")
        self.collapse_btn.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.collapse_btn.clicked.connect(self.tree.collapseAll)
        row.addWidget(self.select_all_btn)
        row.addWidget(self.select_none_btn)
        row.addWidget(self.expand_btn)
        row.addWidget(self.collapse_btn)
        row.addStretch(1)
        tree_layout.addLayout(row)

        progress_row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setVisible(False)
        self.status = QLabel("")
        self.status.setObjectName("Hint")
        self.status.setWordWrap(True)
        progress_row.addWidget(self.progress, 2)
        progress_row.addWidget(self.status, 3)
        tree_layout.addLayout(progress_row)

        add_row = QHBoxLayout()
        add_row.addStretch(1)
        self.cancel_btn = QPushButton("Отмена")
        self.cancel_btn.setIcon(theme_icon("mActionCancel.svg") or QIcon())
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel)
        self.add_btn = QPushButton("Загрузить отмеченные слои")
        self.add_btn.setObjectName("Primary")
        self.add_btn.setIcon(theme_icon("mActionAddLayer.svg") or QIcon())
        self.add_btn.setDefault(True)
        self.add_btn.clicked.connect(self._add_selected)
        add_row.addWidget(self.cancel_btn)
        add_row.addWidget(self.add_btn)
        tree_layout.addLayout(add_row)

        log_group = QGroupBox("Журнал")
        log_layout = QVBoxLayout(log_group)
        log_layout.setContentsMargins(8, 8, 8, 8)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(1200)
        log_layout.addWidget(self.log)
        log_group.setMinimumHeight(90)
        log_group.setMaximumHeight(125)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(tree_group)
        splitter.addWidget(log_group)
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([480, 90])
        root.addWidget(splitter, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 6, 0)
        footer.addStretch(1)
        signature = QLabel(config.FOOTER_TEXT)
        signature.setObjectName("Footer")
        footer.addWidget(signature)
        root.addLayout(footer)

    def _fill_tree(self):
        for title, items in GROUPS:
            group_item = QTreeWidgetItem([title, ""])
            group_item.setToolTip(0, f"{title}: {len(items)} слоёв")
            group_item.setFlags(
                group_item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsAutoTristate
            )
            group_item.setCheckState(0, Qt.CheckState.Unchecked)
            font = group_item.font(0)
            font.setBold(True)
            group_item.setFont(0, font)
            self.tree.addTopLevelItem(group_item)
            for layer in items:
                child = QTreeWidgetItem([layer.name, str(layer.id)])
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                child.setCheckState(0, Qt.CheckState.Unchecked)
                child.setData(0, LAYER_ROLE, layer)
                hint = f"{layer.name}\nID {layer.id} · {layer.geom}"
                if layer.kind == "wms":
                    hint += " · растровая карта WMS"
                elif layer.max_features:
                    hint += f" · лимит {layer.max_features} объектов на запрос"
                child.setToolTip(0, hint)
                group_item.addChild(child)
        self.tree.collapseAll()

    # -------------------------------------------------------------- helpers
    def _log(self, text: str):
        self.log.appendPlainText(text)

    def _checked_layers(self):
        chosen = []
        for i in range(self.tree.topLevelItemCount()):
            group_item = self.tree.topLevelItem(i)
            for j in range(group_item.childCount()):
                child = group_item.child(j)
                if child.checkState(0) == Qt.CheckState.Checked:
                    layer = child.data(0, LAYER_ROLE)
                    if layer is not None:
                        chosen.append(layer)
        return chosen

    def _checked_count(self) -> int:
        return len(self._checked_layers())

    def _update_actions(self, *_args):
        if not hasattr(self, "add_btn"):
            return
        count = self._checked_count()
        self.count_label.setText(f"Выбрано {count} из {len(LAYERS)}")
        if self.task is None:
            self.add_btn.setEnabled(count > 0)
            self.add_btn.setText(
                f"Загрузить отмеченные слои ({count})" if count
                else "Загрузить отмеченные слои"
            )

    def _on_item_changed(self, item, column):
        if column == 0:
            self._update_actions()

    def _selected_basemaps(self):
        return [
            layer for layer in BASEMAPS
            if self.basemap_checks.get(layer.id) is not None
            and self.basemap_checks[layer.id].isChecked()
        ]

    def _update_basemap_button(self, *_args):
        if not hasattr(self, "basemap_load_btn"):
            return
        count = len(self._selected_basemaps())
        enabled = count > 0 and self.task is None
        self.basemap_load_btn.setEnabled(enabled)
        self.basemap_load_btn.setText(
            f"Загрузить основы ({count})" if count else "Загрузить основы"
        )

    def _set_all(self, checked: bool):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            group_item = self.tree.topLevelItem(i)
            if group_item.isHidden():
                continue
            for j in range(group_item.childCount()):
                child = group_item.child(j)
                if not child.isHidden():
                    child.setCheckState(0, state)
        self.tree.blockSignals(False)
        self._sync_group_states()
        self._update_actions()

    def _sync_group_states(self):
        """Приводит отметки групп в соответствие с дочерними слоями."""
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            group_item = self.tree.topLevelItem(i)
            total = group_item.childCount()
            checked = sum(
                1 for j in range(total)
                if group_item.child(j).checkState(0) == Qt.CheckState.Checked
            )
            if checked == 0:
                state = Qt.CheckState.Unchecked
            elif checked == total:
                state = Qt.CheckState.Checked
            else:
                state = Qt.CheckState.PartiallyChecked
            group_item.setCheckState(0, state)
        self.tree.blockSignals(False)

    def _filter_tree(self, text: str):
        needle = (text or "").strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            group_item = self.tree.topLevelItem(i)
            visible = 0
            for j in range(group_item.childCount()):
                child = group_item.child(j)
                layer = child.data(0, LAYER_ROLE)
                haystack = f"{layer.name} {layer.id}".lower() if layer else ""
                show = not needle or needle in haystack
                child.setHidden(not show)
                if show:
                    visible += 1
            group_item.setHidden(visible == 0)
            if needle and visible:
                group_item.setExpanded(True)

    # ---------------------------------------------------------------- extent
    def _reload_layers(self):
        current = self.layer_combo.currentData()
        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()
        for layer in QgsProject.instance().mapLayers().values():
            if layer.type() != QgsMapLayer.LayerType.VectorLayer:
                continue
            if not layer.crs().isValid():
                continue
            self.layer_combo.addItem(layer.name(), layer.id())
        self.layer_combo.blockSignals(False)

        has_layers = self.layer_combo.count() > 0
        self.radio_layer.setEnabled(has_layers)
        self.layer_combo.setEnabled(has_layers and self.radio_layer.isChecked())
        if not has_layers and self.radio_layer.isChecked():
            self.radio_canvas.setChecked(True)
        else:
            index = self.layer_combo.findData(current) if current is not None else -1
            if index >= 0:
                self.layer_combo.setCurrentIndex(index)
            elif has_layers:
                self.layer_combo.setCurrentIndex(0)
        if hasattr(self, "extent_info"):
            self._update_extent_info()

    def _selected_layer(self):
        layer_id = self.layer_combo.currentData()
        if not layer_id:
            return None
        return QgsProject.instance().mapLayer(layer_id)

    def _on_extent_mode_changed(self, *_args):
        self.layer_combo.setEnabled(
            self.radio_layer.isChecked() and self.layer_combo.count() > 0
        )
        self._update_extent_info()

    def _current_extent(self):
        width = max(self.iface.mapCanvas().width(), 1)
        if self.radio_layer.isChecked():
            return geo.extent_from_layer(self._selected_layer(), width)
        return geo.extent_from_canvas(self.iface, width)

    @staticmethod
    def _repolish(widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _update_extent_info(self, *_args):
        if not hasattr(self, "extent_info"):
            return
        try:
            info = self._current_extent()
        except geo.ExtentError as exc:
            self.extent_info.setText("")
            self.extent_warning.setObjectName("Error")
            self.extent_warning.setText(str(exc))
            self.extent_warning.setVisible(True)
            self._repolish(self.extent_warning)
            return

        if info.width_deg < 1:
            degrees = f"{info.width_deg:.4f}° × {info.height_deg:.4f}°"
        else:
            degrees = f"{info.width_deg:.2f}° × {info.height_deg:.2f}°"
        self.extent_info.setText(
            f"{degrees} · {geo.format_distance(info.km_width)} × "
            f"{geo.format_distance(info.km_height)} · z≈{info.zoom}"
        )

        if self._intersects_region(info.bbox):
            self.extent_warning.setVisible(False)
        else:
            self.extent_warning.setObjectName("Warning")
            self.extent_warning.setText(
                "Охват вне Московской области — геопортал вернёт пустые слои."
            )
            self.extent_warning.setVisible(True)
            self._repolish(self.extent_warning)

    def _bbox(self):
        try:
            return self._current_extent().bbox
        except geo.ExtentError as exc:
            self._log(f"Охват не подходит: {exc}")
            return None

    @staticmethod
    def _intersects_region(bbox) -> bool:
        region = config.REGION_BBOX
        return not (
            bbox[2] < region[0] or bbox[0] > region[2]
            or bbox[3] < region[1] or bbox[1] > region[3]
        )

    # --------------------------------------------------------------- actions
    def _add_selected(self):
        chosen = self._checked_layers()
        if not chosen:
            self._log("Ни один слой не отмечен.")
            return
        try:
            info = self._current_extent()
        except geo.ExtentError as exc:
            QMessageBox.warning(self, "Охват не подходит", str(exc))
            self._update_extent_info()
            return

        if not self._intersects_region(info.bbox):
            self._log(
                "Внимание: охват вне Московской области — слои могут быть пустыми."
            )

        area = info.km_width * info.km_height
        if area > 150:
            answer = QMessageBox.question(
                self,
                "Большой охват",
                f"Охват около {geo.format_distance(info.km_width)} × "
                f"{geo.format_distance(info.km_height)}, отмечено слоёв: "
                f"{len(chosen)}.\n\n"
                "Геометрия запрашивается на zoom 22 и дробится на захватки, "
                "поэтому загрузка может занять несколько минут. Продолжить?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        self._start(chosen, info.bbox)

    def _start(self, chosen, bbox):
        self._added = 0
        self._failed = 0
        self._empty = 0

        wms_items = [layer for layer in chosen if layer.kind == "wms"]
        vector_items = [layer for layer in chosen if layer.kind == "vector"]

        categories = []
        for layer in chosen:
            title = self._meta.get(layer.id, (None, 0))[0]
            if title and title not in categories:
                categories.append(title)
        if categories:
            _root, self.subgroups = prepare_groups(categories)
        else:
            self.subgroups = {}

        for layer_info in wms_items:
            title, order = self._meta.get(layer_info.id, (None, 0))
            try:
                layer = create_wms_layer(
                    layer_info, unique_layer_name(layer_info.name)
                )
                if layer is None:
                    self._failed += 1
                    self._log(
                        f"✗ {layer_info.name} — WMS-сервис геопортала не отвечает"
                    )
                    continue
                add_vector_layer(layer, self.subgroups[title], order)
                self._added += 1
                self._log(f"✓ {layer_info.name} — добавлен как WMS")
            except (RuntimeError, KeyError, AttributeError) as exc:
                self._failed += 1
                self._log(f"✗ {layer_info.name} — ошибка WMS: {exc}")

        if not vector_items:
            self._log(
                f"Готово: добавлено {self._added} слоёв, "
                f"ошибок {self._failed}."
            )
            if self._added:
                self.iface.messageBar().pushSuccess(
                    config.PLUGIN_NAME, f"Добавлено слоёв: {self._added}"
                )
            self.iface.mapCanvas().refresh()
            self._reload_layers()
            return

        width, height = geo.bbox_size_km(bbox)
        self._log(
            f"Старт: {len(vector_items)} слоёв, охват "
            f"{geo.format_distance(width)} × {geo.format_distance(height)}, "
            f"zoom {config.ZOOM}."
        )
        self._total = len(vector_items)

        self.task = LoadTask(vector_items, bbox)
        self.task.layerLoaded.connect(self._on_layer_loaded)
        self.task.layerEmpty.connect(self._on_layer_empty)
        self.task.layerFailed.connect(self._on_layer_failed)
        self.task.layerStatus.connect(self._on_layer_status)
        self.task.taskCompleted.connect(lambda: self._on_finished(True))
        self.task.taskTerminated.connect(lambda: self._on_finished(False))

        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.status.setText("Подготовка…")
        self.add_btn.setEnabled(False)
        self.basemap_load_btn.setEnabled(False)
        self.cancel_btn.setVisible(True)
        QgsApplication.taskManager().addTask(self.task)

    def _load_basemaps(self):
        chosen = self._selected_basemaps()
        if not chosen:
            self._log("Ни одна картографическая основа не отмечена.")
            return
        if self.task is not None:
            self._log("Сначала дождитесь окончания загрузки слоёв.")
            return

        added = 0
        failed = 0
        for order, layer_info in enumerate(chosen):
            try:
                layer = create_basemap_layer(
                    layer_info, unique_layer_name(layer_info.name)
                )
                if layer is None:
                    failed += 1
                    self._log(
                        f"✗ {layer_info.name} — не удалось открыть тайлы основы"
                    )
                    continue
                add_basemap_layer(layer, order)
                added += 1
                self._log(f"✓ {layer_info.name} — картографическая основа")
            except (RuntimeError, KeyError, AttributeError) as exc:
                failed += 1
                self._log(f"✗ {layer_info.name} — ошибка основы: {exc}")

        self._log(
            f"Готово: добавлено основ {added}, ошибок {failed}."
        )
        if added:
            self.iface.messageBar().pushSuccess(
                config.PLUGIN_NAME, f"Добавлено основ: {added}"
            )
        self.iface.mapCanvas().refresh()

    def _cancel(self):
        if self.task is not None:
            self.task.cancel()
            self.status.setText("Остановка…")
            self.cancel_btn.setEnabled(False)

    # ---------------------------------------------------------------- slots
    def _on_layer_status(self, index, summary):
        if self.task is None:
            return
        layer_info = self.task.items[index]
        self.status.setText(
            f"[{index + 1}/{self._total}] {layer_info.name}: {summary}"
        )

    def _on_layer_loaded(self, index, features, legend, result):
        if self.task is None:
            return
        layer_info = self.task.items[index]
        title, order = self._meta.get(layer_info.id, (None, 0))
        subgroup = self.subgroups.get(title)
        if subgroup is None:
            return
        try:
            layers = build_layers(layer_info, features, legend)
        except Exception as exc:  # noqa: BLE001 - слой не должен ронять загрузку
            self._failed += 1
            self._log(f"✗ {layer_info.name} — ошибка сборки слоя: {exc}")
            return

        if not layers:
            self._empty += 1
            self._log(f"· {layer_info.name} — не удалось прочитать геометрию")
            return

        try:
            for offset, layer in enumerate(layers):
                add_vector_layer(layer, subgroup, order + offset * 0.1)
        except (RuntimeError, ValueError) as exc:
            self._failed += 1
            self._log(f"✗ {layer_info.name} — не удалось добавить в проект: {exc}")
            return
        self._added += len(layers)
        suffix = ", охват сокращён" if result.incomplete else ""
        self._log(
            f"✓ {layer_info.name} — {len(features)} объектов, "
            f"{result.requests} запросов{suffix}"
        )
        self.iface.mapCanvas().refresh()

    def _on_layer_empty(self, index, reason):
        if self.task is None:
            return
        self._empty += 1
        self._log(f"· {self.task.items[index].name} — {reason}")

    def _on_layer_failed(self, index, message):
        if self.task is None:
            return
        self._failed += 1
        self._log(f"✗ {self.task.items[index].name} — {message}")

    def _on_finished(self, completed: bool):
        if self._closing:
            return
        self.task = None
        self.progress.setValue(100)
        self.progress.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(True)
        self.status.setText("")
        self._update_actions()
        self._update_basemap_button()
        if completed:
            self._log(
                f"Готово: добавлено {self._added} слоёв, "
                f"пустых {self._empty}, ошибок {self._failed}."
            )
            self.iface.messageBar().pushSuccess(
                config.PLUGIN_NAME,
                f"Загружено слоёв: {self._added}",
            )
        else:
            self._log(
                f"Загрузка остановлена: добавлено {self._added} слоёв."
            )
        self.iface.mapCanvas().refresh()
        self._reload_layers()

    # ---------------------------------------------------------------- state
    def _restore_window_state(self):
        geometry = QgsSettings().value(
            f"{config.PREFIX}/window_geometry_v3"
        )
        if geometry is not None:
            try:
                self.restoreGeometry(geometry)
            except (TypeError, ValueError, RuntimeError):
                return

    def _save_window_state(self):
        QgsSettings().setValue(
            f"{config.PREFIX}/window_geometry_v3", self.saveGeometry()
        )

    # ---------------------------------------------------------------- window
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._style_refreshed:
            self.setStyleSheet(build_stylesheet(self.palette()))
            self._style_refreshed = True
        apply_theme_text(self)
        self._reload_layers()
        self._update_extent_info()

    def closeEvent(self, event):  # noqa: N802
        if self.task is not None:
            answer = QMessageBox.question(
                self,
                config.PLUGIN_NAME,
                "Загрузка ещё идёт. Остановить её и закрыть окно?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._closing = True
            self.task.cancel()
            self.task = None
        self._save_window_state()
        super().closeEvent(event)

    def shutdown(self):
        """Вызывается при выгрузке плагина."""
        self._closing = True
        if self.task is not None:
            self.task.cancel()
            self.task = None
        try:
            self.iface.mapCanvas().extentsChanged.disconnect(self._update_extent_info)
        except (AttributeError, TypeError, RuntimeError):
            pass
        self.close()
