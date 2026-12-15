"""Main PySide6 Studio Window with Project File Menu, Settings Dialog, and Workspace Tabs."""

from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..config import APP_DATA_ROOT, STUDIO_ROOT, StudioConfig
from ..model.project import QuestProject
from .panels.browser_panel import BrowserPanel
from .panels.build_panel import BuildPanel
from .panels.buildings_panel import BuildingsPanel
from .panels.items_panel import ItemsPanel
from .panels.quest_editor import QuestEditorPanel
from .panels.roundtrip_panel import RoundTripPanel
from .panels.spells_panel import SpellsPanel
from .panels.units_panel import UnitsPanel

DARK_STYLESHEET = """
QMainWindow, QWidget { background-color: #1e1f26; color: #e4e6ec; font-size: 12px; }
QGroupBox { border: 1px solid #353846; border-radius: 4px; margin-top: 8px; padding-top: 8px; font-weight: bold; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #9eb3d6; }
QPushButton { background-color: #2d3240; border: 1px solid #444b60; border-radius: 4px; padding: 5px 10px; }
QPushButton:hover { background-color: #3a4154; }
QPushButton:pressed { background-color: #242834; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget, QPlainTextEdit {
    background-color: #16171d; border: 1px solid #353846; border-radius: 3px; padding: 3px 6px;
}
QTabWidget::pane { border: 1px solid #353846; }
QTabBar::tab { background: #262833; padding: 7px 14px; border: 1px solid #353846; border-bottom: none; }
QTabBar::tab:selected { background: #323747; color: #ffffff; font-weight: bold; }
"""


class SettingsDialog(QDialog):
    """Configure local Majesty Gold HD, HoMM3, HD Edition, and User Quests paths."""

    def __init__(self, config: StudioConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Local Game Paths (Saved locally — never shipped)")
        self.setMinimumWidth(620)
        self.config = config

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.edits: dict[str, QLineEdit] = {}
        fields = [
            ("majesty_dir", "Majesty Gold HD Folder:"),
            ("homm3_data_dir", "HoMM3 Complete Data Folder:"),
            ("homm3_hd_data_dir", "HoMM3 HD Edition Data Folder:"),
            ("user_quests_dir", "Majesty User Quests Folder:"),
            ("exports_dir", "Local Exports Folder:"),
            ("builds_dir", "Local Builds Folder:"),
        ]
        for attr, label in fields:
            row = QHBoxLayout()
            edit = QLineEdit(getattr(config, attr))
            self.edits[attr] = edit
            btn = QPushButton("Browse...")
            btn.clicked.connect(lambda _=False, e=edit: self._pick_dir(e))
            row.addWidget(edit, stretch=1)
            row.addWidget(btn)
            form.addRow(label, row)

        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _pick_dir(self, edit: QLineEdit) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Folder", edit.text())
        if chosen:
            edit.setText(chosen)

    def apply_to_config(self) -> StudioConfig:
        for attr, edit in self.edits.items():
            setattr(self.config, attr, edit.text().strip())
        self.config.save()
        return self.config


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.config = StudioConfig.load()
        self.project = QuestProject.create_starter_sample()
        self.project_path: Path | None = None

        self.setWindowTitle(f"HoMM3Studio4Majesty v{__version__} (MX SDK)")
        self.resize(1360, 860)

        # Menu bar
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction("&New Blank Project", self._new_project)
        file_menu.addAction("Load &Starter Sample Project", self._load_sample)
        file_menu.addAction("Load &All-Factions Template (9 Factions + Conflux)", self._load_all_factions_template)
        file_menu.addAction("Load &Quest: The Blade of Armageddon (3-Act Story)", self._load_blade_quest)
        file_menu.addAction("&Open Project...", self._open_project)
        file_menu.addAction("&Save Project...", self._save_project)
        file_menu.addSeparator()
        file_menu.addAction("Local Paths & &Settings...", self._open_settings)
        file_menu.addSeparator()
        file_menu.addAction("E&xit", self.close)

        # Workspace tabs
        self.tabs = QTabWidget()
        self.browser_panel = BrowserPanel(self.config)
        self.roundtrip_panel = RoundTripPanel(self.config, self.project)
        self.buildings_panel = BuildingsPanel(self.project, self.config)
        self.units_panel = UnitsPanel(self.project, self.config)
        self.items_panel = ItemsPanel(self.project, self.config)
        self.spells_panel = SpellsPanel(self.project, self.config)
        self.quest_editor_panel = QuestEditorPanel(self.project, self.config)
        self.build_panel = BuildPanel(self.project, self.config)
        self.browser_panel.send_to_roundtrip.connect(self._open_in_roundtrip)
        self.roundtrip_panel.project_asset_updated.connect(self._on_roundtrip_assigned)
        self.quest_editor_panel.project_changed.connect(self._on_quest_edited)

        self.tabs.addTab(self.browser_panel, "1. Asset Browser")
        self.tabs.addTab(self.roundtrip_panel, "2. PS / AE Round-Trip")
        self.tabs.addTab(self.buildings_panel, "3. Buildings && Lairs")
        self.tabs.addTab(self.units_panel, "4. Units && Heroes")
        self.tabs.addTab(self.items_panel, "5. Special Items")
        self.tabs.addTab(self.spells_panel, "6. Spells && Effects")
        self.tabs.addTab(self.quest_editor_panel, "7. Quest Editor")
        self.tabs.addTab(self.build_panel, "8. Build && Package")

        self.setCentralWidget(self.tabs)
        self.statusBar().showMessage(
            f"Project: {self.project.display_name}  |  Majesty: {self.config.majesty_dir}"
        )

    def _apply_project(self, project: QuestProject) -> None:
        self.project = project
        self.roundtrip_panel.set_project(project)
        self.buildings_panel.set_project(project)
        self.units_panel.set_project(project)
        self.items_panel.set_project(project)
        self.spells_panel.set_project(project)
        self.quest_editor_panel.set_project(project)
        self.build_panel.set_project(project)
        self.statusBar().showMessage(f"Loaded project: {project.display_name}")

    def _on_quest_edited(self) -> None:
        self.build_panel.set_project(self.project)

    def _on_roundtrip_assigned(self, kind: str) -> None:
        if kind == "unit":
            self.units_panel.refresh_list()
        else:
            self.buildings_panel.refresh_list()
        self.build_panel.refresh_code_preview()

    def _new_project(self) -> None:
        self.project_path = None
        self._apply_project(QuestProject())

    def _load_sample(self) -> None:
        self.project_path = None
        self._apply_project(QuestProject.create_starter_sample())

    def _load_all_factions_template(self) -> None:
        self.project_path = None
        self._apply_project(QuestProject.create_all_factions_template())

    def _load_blade_quest(self) -> None:
        self.project_path = None
        self._apply_project(QuestProject.create_armageddons_blade_quest())

    def _open_project(self) -> None:
        proj_dir = STUDIO_ROOT / "projects"
        if not proj_dir.is_dir():
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass and (Path(meipass) / "projects").is_dir():
                proj_dir = Path(meipass) / "projects"
        start = str(proj_dir)
        path, _ = QFileDialog.getOpenFileName(self, "Open Studio Project", start, "Project JSON (*.json)")
        if not path:
            return
        try:
            proj = QuestProject.load(path)
            self.project_path = Path(path)
            self._apply_project(proj)
        except Exception as exc:
            QMessageBox.critical(self, "Open Failed", str(exc))

    def _save_project(self) -> None:
        default_dir = APP_DATA_ROOT / "projects"
        default_dir.mkdir(parents=True, exist_ok=True)
        start = str(self.project_path or (default_dir / f"{self.project.file_prefix}.project.json"))
        path, _ = QFileDialog.getSaveFileName(self, "Save Studio Project (Art-Free JSON)", start, "Project JSON (*.json)")
        if not path:
            return
        self.project_path = self.project.save(path)
        self.statusBar().showMessage(f"Saved project to {self.project_path}")

    def _open_in_roundtrip(self, sprite) -> None:
        self.roundtrip_panel.load_sprite(sprite)
        self.tabs.setCurrentWidget(self.roundtrip_panel)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.config, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.config = dlg.apply_to_config()
            self.browser_panel.set_config(self.config)
            self.buildings_panel.refresh_list()
            self.units_panel.refresh_list()
            self.items_panel.refresh_list()
            self.spells_panel.refresh_list()
            self.quest_editor_panel.refresh_all()
            self.statusBar().showMessage(
                f"Saved settings — Majesty: {self.config.majesty_dir}  |  HoMM3: {self.config.homm3_data_dir}"
            )


def run_gui() -> int:
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)
    win = MainWindow()
    win.show()
    return app.exec()
