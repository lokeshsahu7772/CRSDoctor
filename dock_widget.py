# -*- coding: utf-8 -*-
"""
CRS Doctor - dock widget UI (v1.1).

Theme-aware panel (adapts to QGIS light/dark theme), one row per layer,
explicit text colors everywhere, and a simplified one-line Harmonize bar.
"""
import os
import tempfile

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qgis.core import QgsCoordinateReferenceSystem, QgsMapLayer, QgsProject
from qgis.gui import QgsProjectionSelectionDialog

from . import checker
from . import harmonizer


def _is_dark_theme():
    """Detect whether the running QGIS uses a dark palette."""
    try:
        color = QApplication.instance().palette().window().color()
        return color.lightness() < 128
    except Exception:
        return False


def _theme():
    if _is_dark_theme():
        return {
            "bg": "#23262b",
            "card": "#2c3036",
            "border": "#3d434b",
            "text": "#e8eaed",
            "muted": "#9aa2ad",
            "accent": "#3ec99b",
            "accent_text": "#10221c",
            "accent_hover": "#5ad6ac",
            "row_alt": "#31363d",
            "critical": "#ff7b72",
            "critical_bg": "#43272a",
            "warning": "#f0b35c",
            "warning_bg": "#41372a",
            "ok": "#57d38c",
            "ok_bg": "#243b2f",
        }
    return {
        "bg": "#f7f8fa",
        "card": "#ffffff",
        "border": "#e3e6ea",
        "text": "#1f2933",
        "muted": "#6b7280",
        "accent": "#0f6e56",
        "accent_text": "#ffffff",
        "accent_hover": "#0b5a46",
        "row_alt": "#fafbfc",
        "critical": "#dc2626",
        "critical_bg": "#fdecec",
        "warning": "#b45309",
        "warning_bg": "#fdf3e1",
        "ok": "#15803d",
        "ok_bg": "#e9f6ec",
    }


STYLE_TMPL = """
QWidget#crsDoctorRoot, QScrollArea {{ background: {bg}; }}
QWidget#crsDoctorRoot QLabel {{ color: {text}; background: transparent; }}
QLabel#titleLabel {{ font-size: 16px; font-weight: 600; color: {text}; }}
QLabel#subtitleLabel, QLabel.muted {{ color: {muted}; }}
QPushButton {{
    background: {card}; border: 1px solid {border}; border-radius: 6px;
    padding: 6px 12px; color: {text};
}}
QPushButton:hover {{ border-color: {accent}; color: {accent}; }}
QPushButton#primaryBtn {{
    background: {accent}; color: {accent_text}; border: none;
    font-weight: 600; padding: 8px 18px; border-radius: 6px;
}}
QPushButton#primaryBtn:hover {{ background: {accent_hover}; }}
QPushButton#primaryBtn:disabled {{ background: {border}; color: {muted}; }}
QTableWidget {{
    background: {card}; border: 1px solid {border}; border-radius: 8px;
    gridline-color: {border}; color: {text};
    alternate-background-color: {row_alt};
    selection-background-color: {accent}; selection-color: {accent_text};
}}
QHeaderView::section {{
    background: {bg}; color: {muted}; font-weight: 600; border: none;
    border-bottom: 1px solid {border}; padding: 6px;
}}
QTableWidget QTableCornerButton::section {{ background: {bg}; border: none; }}
QProgressBar {{
    border: 1px solid {border}; border-radius: 6px; background: {bg};
    text-align: center; color: {text};
}}
QProgressBar::chunk {{ background: {accent}; border-radius: 5px; }}
QComboBox {{
    background: {card}; border: 1px solid {border}; border-radius: 6px;
    padding: 5px 8px; color: {text};
}}
QComboBox QAbstractItemView {{
    background: {card}; color: {text};
    selection-background-color: {accent}; selection-color: {accent_text};
}}
QCheckBox {{ color: {text}; }}
QFrame#harmonizeCard {{
    background: {card}; border: 1px solid {border}; border-radius: 10px;
}}
"""

TARGET_AUTO = 0
TARGET_PROJECT = 1
TARGET_CUSTOM = 2


class CrsDoctorDock(QDockWidget):
    """Main dockable panel."""

    def __init__(self, iface, parent=None):
        super().__init__("CRS Doctor", parent)
        self.iface = iface
        self.setObjectName("CrsDoctorDock")
        self.T = _theme()
        self._custom_crs = None
        self._reports = []
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        T = self.T
        root = QWidget()
        root.setObjectName("crsDoctorRoot")
        root.setStyleSheet(STYLE_TMPL.format(**T))

        outer = QVBoxLayout(root)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)

        # --- Header ---
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("CRS Doctor")
        title.setObjectName("titleLabel")
        subtitle = QLabel("Check and fix projection issues across your project")
        subtitle.setObjectName("subtitleLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch()
        self.scan_btn = QPushButton("\u21bb  Rescan")
        self.scan_btn.setObjectName("primaryBtn")
        self.scan_btn.clicked.connect(self.run_scan)
        header.addWidget(self.scan_btn)
        outer.addLayout(header)

        # --- Summary chips ---
        self.summary_bar = QHBoxLayout()
        self.summary_bar.setSpacing(6)
        self.summary_bar.addWidget(self._make_muted("Run a scan to see CRS health."))
        self.summary_bar.addStretch()
        outer.addLayout(self.summary_bar)

        # --- Report table: one row per layer ---
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Layer", "CRS", "Issue", "Fix"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Interactive)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.setColumnWidth(0, 170)
        self.table.setMinimumHeight(200)
        outer.addWidget(self.table, stretch=1)

        hint = self._make_muted(
            "Hover a row for a plain-language explanation. "
            "Fix buttons never modify your original data."
        )
        hint.setWordWrap(True)
        outer.addWidget(hint)

        # --- Harmonize card (simplified: one row + one button) ---
        card = QFrame()
        card.setObjectName("harmonizeCard")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(12, 12, 12, 12)
        card_lay.setSpacing(8)

        sec_title = QLabel("Fix everything at once")
        f = QFont()
        f.setBold(True)
        sec_title.setFont(f)
        card_lay.addWidget(sec_title)

        sec_sub = self._make_muted(
            "Reprojects every layer into one CRS. Originals are kept; "
            "copies go into a new \u201cHarmonized\u201d group."
        )
        sec_sub.setWordWrap(True)
        card_lay.addWidget(sec_sub)

        row = QHBoxLayout()
        row.addWidget(QLabel("Target:"))
        self.target_combo = QComboBox()
        self.target_combo.addItem("Auto-suggest UTM (recommended)")
        self.target_combo.addItem("Project CRS")
        self.target_combo.addItem("Choose custom CRS\u2026")
        self.target_combo.currentIndexChanged.connect(self._on_target_changed)
        row.addWidget(self.target_combo, stretch=1)
        self.harmonize_btn = QPushButton("Harmonize all layers")
        self.harmonize_btn.setObjectName("primaryBtn")
        self.harmonize_btn.clicked.connect(self.run_harmonize)
        row.addWidget(self.harmonize_btn)
        card_lay.addLayout(row)

        opt_row = QHBoxLayout()
        self.chk_save = QCheckBox("Save output as files (instead of temporary)")
        self.chk_save.setChecked(False)
        opt_row.addWidget(self.chk_save)
        self.chk_set_project = QCheckBox("Update project CRS")
        self.chk_set_project.setChecked(True)
        opt_row.addWidget(self.chk_set_project)
        opt_row.addStretch()
        card_lay.addLayout(opt_row)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        card_lay.addWidget(self.progress)

        outer.addWidget(card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(root)
        self.setWidget(scroll)

    def _make_muted(self, text):
        label = QLabel(text)
        label.setStyleSheet(
            "color: {}; background: transparent;".format(self.T["muted"])
        )
        return label

    def _chip(self, text, fg, bg):
        label = QLabel(text)
        label.setStyleSheet(
            "background: {bg}; color: {fg}; border-radius: 9px;"
            "padding: 3px 10px; font-weight: 600; font-size: 11px;".format(
                bg=bg, fg=fg
            )
        )
        return label

    def _clear_summary(self):
        while self.summary_bar.count():
            item = self.summary_bar.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    # ----------------------------------------------------------------- scan
    def run_scan(self):
        findings, layer_count = checker.scan_project()
        self._reports = checker.aggregate_by_layer(findings)
        self._populate_table()
        self._populate_summary(layer_count)

    def _populate_summary(self, layer_count):
        T = self.T
        self._clear_summary()
        n_crit = sum(1 for r in self._reports if r.severity == checker.CRITICAL)
        n_warn = sum(1 for r in self._reports if r.severity == checker.WARNING)
        n_ok = sum(1 for r in self._reports if r.severity == checker.OK)

        self.summary_bar.addWidget(
            self._chip("{} critical".format(n_crit), T["critical"], T["critical_bg"])
        )
        self.summary_bar.addWidget(
            self._chip("{} warnings".format(n_warn), T["warning"], T["warning_bg"])
        )
        self.summary_bar.addWidget(
            self._chip("{} healthy".format(n_ok), T["ok"], T["ok_bg"])
        )
        self.summary_bar.addWidget(
            self._make_muted(
                "{} layers \u00b7 project CRS: {}".format(
                    layer_count,
                    QgsProject.instance().crs().authid() or "not set",
                )
            )
        )
        self.summary_bar.addStretch()

    def _populate_table(self):
        T = self.T
        text_color = QColor(T["text"])
        muted_color = QColor(T["muted"])
        self.table.setRowCount(0)

        for report in self._reports:
            row = self.table.rowCount()
            self.table.insertRow(row)
            tooltip = report.hints or report.issues

            # Layer name with a colored status dot prefix
            dot = {"critical": "\U0001F534", "warning": "\U0001F7E0",
                   "ok": "\U0001F7E2"}[report.severity]
            name_item = QTableWidgetItem("{}  {}".format(dot, report.layer.name()))
            name_item.setForeground(text_color)
            font = QFont()
            font.setBold(report.severity == checker.CRITICAL)
            name_item.setFont(font)
            name_item.setToolTip(tooltip)
            self.table.setItem(row, 0, name_item)

            crs = report.layer.crs()
            crs_item = QTableWidgetItem(crs.authid() if crs.isValid() else "\u2014")
            crs_item.setForeground(
                text_color if crs.isValid() else QColor(T["critical"])
            )
            crs_item.setToolTip(crs.description() if crs.isValid() else "No CRS set")
            self.table.setItem(row, 1, crs_item)

            issue_item = QTableWidgetItem(report.issues)
            issue_item.setForeground(
                muted_color if report.severity == checker.OK else text_color
            )
            issue_item.setToolTip(tooltip)
            self.table.setItem(row, 2, issue_item)

            if report.fix == "assign":
                self.table.setCellWidget(
                    row, 3, self._fix_button(
                        "Assign CRS",
                        "The data is fine but the CRS label is missing or "
                        "wrong. Assign relabels without changing coordinates.",
                        lambda _, lyr=report.layer: self.fix_assign(lyr),
                    )
                )
            elif report.fix == "reproject":
                self.table.setCellWidget(
                    row, 3, self._fix_button(
                        "Reproject",
                        "Transforms coordinates into the target CRS and adds "
                        "a new layer. The original is untouched.",
                        lambda _, lyr=report.layer: self.fix_reproject(lyr),
                    )
                )
            else:
                ok_item = QTableWidgetItem("\u2713")
                ok_item.setForeground(QColor(T["ok"]))
                ok_item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 3, ok_item)

    def _fix_button(self, text, tip, slot):
        T = self.T
        btn = QPushButton(text)
        btn.setToolTip(tip)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(
            "QPushButton {{ padding: 4px 12px; font-size: 11px; margin: 4px;"
            "border-radius: 5px; border: 1px solid {a}; color: {a};"
            "background: transparent; }}"
            "QPushButton:hover {{ background: {a}; color: {at}; }}".format(
                a=T["accent"], at=T["accent_text"]
            )
        )
        btn.clicked.connect(slot)
        wrap = QWidget()
        wrap.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(2, 0, 2, 0)
        lay.addWidget(btn)
        return wrap

    # ---------------------------------------------------------------- fixes
    def fix_assign(self, layer):
        dlg = QgsProjectionSelectionDialog(self)
        dlg.setWindowTitle("Assign CRS to '{}'".format(layer.name()))
        if layer.crs().isValid():
            dlg.setCrs(layer.crs())
        if dlg.exec_():
            crs = dlg.crs()
            if crs.isValid():
                layer.setCrs(crs)
                layer.triggerRepaint()
                self.iface.messageBar().pushSuccess(
                    "CRS Doctor",
                    "Assigned {} to '{}' (coordinates unchanged).".format(
                        crs.authid(), layer.name()
                    ),
                )
                self.run_scan()

    def fix_reproject(self, layer):
        target = self._resolve_target_crs()
        if target is None:
            return
        try:
            if layer.type() == QgsMapLayer.VectorLayer:
                new_layer = harmonizer.reproject_vector(layer, target)
            else:
                tmp = os.path.join(
                    tempfile.gettempdir(),
                    "{}_reprojected.tif".format(layer.id()),
                )
                new_layer = harmonizer.reproject_raster(layer, target, tmp)
            if new_layer is not None:
                QgsProject.instance().addMapLayer(new_layer)
                self.iface.messageBar().pushSuccess(
                    "CRS Doctor",
                    "'{}' reprojected to {}.".format(layer.name(), target.authid()),
                )
                self.run_scan()
            else:
                self.iface.messageBar().pushWarning(
                    "CRS Doctor",
                    "Reprojection failed for '{}'.".format(layer.name()),
                )
        except Exception as exc:
            self.iface.messageBar().pushCritical("CRS Doctor", str(exc))

    # ------------------------------------------------------------ harmonize
    def _on_target_changed(self, index):
        if index == TARGET_CUSTOM:
            dlg = QgsProjectionSelectionDialog(self)
            dlg.setWindowTitle("Select target CRS")
            if self._custom_crs is not None and self._custom_crs.isValid():
                dlg.setCrs(self._custom_crs)
            if dlg.exec_() and dlg.crs().isValid():
                self._custom_crs = dlg.crs()
                self.target_combo.setItemText(
                    TARGET_CUSTOM,
                    "Custom: {}".format(self._custom_crs.authid()),
                )

    def _resolve_target_crs(self):
        index = self.target_combo.currentIndex()
        if index == TARGET_AUTO:
            layers = list(QgsProject.instance().mapLayers().values())
            crs = checker.suggest_utm_crs(layers)
            if crs is None:
                QMessageBox.information(
                    self,
                    "CRS Doctor",
                    "Could not auto-suggest a UTM zone - no layer with a "
                    "valid CRS and extent found. Pick a custom CRS instead.",
                )
                return None
            return crs
        if index == TARGET_PROJECT:
            crs = QgsProject.instance().crs()
            if not crs.isValid():
                QMessageBox.information(
                    self, "CRS Doctor",
                    "The project has no CRS set. Pick another target.",
                )
                return None
            return crs
        if self._custom_crs is None or not self._custom_crs.isValid():
            self._on_target_changed(TARGET_CUSTOM)
        return self._custom_crs if (
            self._custom_crs is not None and self._custom_crs.isValid()
        ) else None

    def run_harmonize(self):
        target = self._resolve_target_crs()
        if target is None:
            return

        output_dir = None
        to_gpkg = False
        if self.chk_save.isChecked():
            output_dir = QFileDialog.getExistingDirectory(
                self, "Choose output folder"
            )
            if not output_dir:
                return
            to_gpkg = True

        confirm = QMessageBox.question(
            self,
            "Harmonize all layers",
            "Reproject all layers to {}?\n\nOriginals stay untouched; "
            "copies are added to a new group.".format(target.authid()),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if confirm != QMessageBox.Yes:
            return

        layers = list(QgsProject.instance().mapLayers().values())
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.harmonize_btn.setEnabled(False)

        def on_progress(done, total, name):
            pct = int(done * 100 / total) if total else 100
            self.progress.setValue(pct)
            self.progress.setFormat(
                "{} / {}  {}".format(done, total, name) if name else "Done"
            )
            QApplication.processEvents()

        try:
            result = harmonizer.harmonize(
                layers,
                target,
                output_dir=output_dir,
                to_geopackage=to_gpkg,
                skip_matching=True,
                progress_callback=on_progress,
            )
        finally:
            self.harmonize_btn.setEnabled(True)
            self.progress.setVisible(False)

        if self.chk_set_project.isChecked() and result.reprojected:
            QgsProject.instance().setCrs(target)

        if result.failed or result.skipped_invalid:
            self.iface.messageBar().pushWarning("CRS Doctor", result.summary())
        else:
            self.iface.messageBar().pushSuccess("CRS Doctor", result.summary())
        self.run_scan()
