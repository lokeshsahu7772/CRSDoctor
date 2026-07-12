# -*- coding: utf-8 -*-
"""
CRS Doctor - main plugin class.

Registers the toolbar action / menu entry and manages the dock widget.
"""
import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction


class CrsDoctor:
    """QGIS plugin implementation."""

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None
        self.dock = None

    # ------------------------------------------------------------ lifecycle
    def initGui(self):
        icon = QIcon(os.path.join(self.plugin_dir, "icon.png"))
        self.action = QAction(icon, "CRS Doctor", self.iface.mainWindow())
        self.action.setToolTip(
            "Scan the project for CRS problems and fix them"
        )
        self.action.setCheckable(True)
        self.action.triggered.connect(self.toggle_dock)

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("&CRS Doctor", self.action)

    def unload(self):
        if self.dock is not None:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        self.iface.removePluginMenu("&CRS Doctor", self.action)
        self.iface.removeToolBarIcon(self.action)
        self.action = None

    # -------------------------------------------------------------- actions
    def toggle_dock(self, checked):
        if self.dock is None:
            # Import here so the plugin loads fast and only builds UI on use.
            from .dock_widget import CrsDoctorDock
            self.dock = CrsDoctorDock(self.iface, self.iface.mainWindow())
            self.dock.setAllowedAreas(
                Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea
            )
            self.iface.addDockWidget(Qt.RightDockWidgetArea, self.dock)
            self.dock.visibilityChanged.connect(self._sync_action)
            # Run an initial scan so the panel is useful immediately.
            self.dock.run_scan()

        self.dock.setVisible(checked)

    def _sync_action(self, visible):
        if self.action is not None:
            self.action.setChecked(visible)
