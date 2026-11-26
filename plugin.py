# -*- coding: utf-8 -*-
"""Плагин NL_RGIS_MosReg: слои РГИС Московской области."""

from __future__ import annotations

import os

from qgis.PyQt.QtGui import QIcon
try:
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5: QAction находится в QtWidgets
    from qgis.PyQt.QtWidgets import QAction

from . import config
from .dialog import RgisLayersDialog


class RgisMosRegPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.dialog = None
        self.plugin_dir = os.path.dirname(__file__)

    # ------------------------------------------------------------ lifecycle
    def initGui(self):  # noqa: N802
        icon_path = os.path.join(self.plugin_dir, "icon.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()
        if icon.isNull():
            icon = QIcon(":/images/themes/default/mActionAddWmsLayer.svg")
        self.action = QAction(icon, config.PLUGIN_NAME, self.iface.mainWindow())
        self.action.setToolTip("Слои и основы РГИС Московской области")
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu(config.MENU_NAME, self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        if self.dialog is not None:
            try:
                self.dialog.shutdown()
            except (RuntimeError, AttributeError):
                pass
            self.dialog = None
        if self.action is not None:
            self.iface.removePluginMenu(config.MENU_NAME, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None

    # ------------------------------------------------------------------ UI
    def run(self):
        if self.dialog is None:
            self.dialog = RgisLayersDialog(self.iface)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
