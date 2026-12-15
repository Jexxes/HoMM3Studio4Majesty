"""Beginner-friendly 1-screen GUI Quest Installer Wizard for non-technical users."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..builder.quest_builder import build_quest_pack, install_quest_pack
from ..config import STUDIO_ROOT, StudioConfig, normalize_homm3_data_dir
from ..model.project import QuestProject
from .main_window import DARK_STYLESHEET, MainWindow


def _find_bundled_project(filename: str) -> Path | None:
    candidates = [STUDIO_ROOT / "projects" / filename]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "projects" / filename)
    if not getattr(sys, "frozen", False):
        candidates.append(Path(__file__).resolve().parents[3] / "projects" / filename)
    for p in candidates:
        if p.is_file():
            return p
    return None


class _InstallWorker(QThread):
    log_line = Signal(str)
    finished_result = Signal(bool, str)

    def __init__(self, project: QuestProject, config: StudioConfig) -> None:
        super().__init__()
        self.project = project
        self.config = config

    def run(self) -> None:
        try:
            self.config.save()
            res = build_quest_pack(self.project, self.config, log_cb=self.log_line.emit)
            if not res.success:
                self.finished_result.emit(False, "Build failed. See details log below.")
                return
            installed = install_quest_pack(res.output_dir, self.config, log_cb=self.log_line.emit)
            self.finished_result.emit(True, str(installed))
        except Exception as exc:
            self.log_line.emit(f"[ERROR] {exc}")
            self.finished_result.emit(False, str(exc))


class QuestInstallerWindow(QWidget):
    """Simple 1-screen installer that detects local game folders and installs a Quest Pack."""

    def __init__(
        self,
        config: StudioConfig | None = None,
        initial_project: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config or StudioConfig.load()
        self._worker: _InstallWorker | None = None
        self._studio_window: MainWindow | None = None

        self.setWindowTitle(f"HoMM3 Quest Installer for Majesty Gold HD v{__version__}")
        self.resize(660, 560)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        title = QLabel("HoMM3 Quest Installer for Majesty Gold HD")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #e8eefc;")
        root.addWidget(title)

        subtitle = QLabel(
            "Builds and installs Heroes III quests locally from your own Majesty Gold HD & HoMM3 installs."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #aeb8cc;")
        root.addWidget(subtitle)

        # 1. Majesty Gold HD Folder
        maj_box = QGroupBox("1. Majesty Gold HD Folder")
        maj_lay = QVBoxLayout(maj_box)
        maj_row = QHBoxLayout()
        self.majesty_edit = QLineEdit(str(self.config.majesty_dir))
        self.majesty_edit.textChanged.connect(self._validate_paths)
        maj_btn = QPushButton("Browse...")
        maj_btn.clicked.connect(self._browse_majesty)
        maj_row.addWidget(self.majesty_edit, stretch=1)
        maj_row.addWidget(maj_btn)
        maj_lay.addLayout(maj_row)
        self.majesty_status = QLabel("")
        maj_lay.addWidget(self.majesty_status)
        root.addWidget(maj_box)

        # 2. HoMM3 Complete Folder
        h3_box = QGroupBox("2. HoMM3 Complete Folder (or Data folder)")
        h3_lay = QVBoxLayout(h3_box)
        h3_row = QHBoxLayout()
        self.homm3_edit = QLineEdit(str(self.config.homm3_data_dir))
        self.homm3_edit.textChanged.connect(self._validate_paths)
        h3_btn = QPushButton("Browse...")
        h3_btn.clicked.connect(self._browse_homm3)
        h3_row.addWidget(self.homm3_edit, stretch=1)
        h3_row.addWidget(h3_btn)
        h3_lay.addLayout(h3_row)
        self.homm3_status = QLabel("")
        h3_lay.addWidget(self.homm3_status)
        root.addWidget(h3_box)

        # 3. Majesty User Quests Folder (Auto-Detected)
        uq_box = QGroupBox("3. Majesty Quests Folder (Auto-Detected)")
        uq_lay = QVBoxLayout(uq_box)
        uq_row = QHBoxLayout()
        self.quests_dir_edit = QLineEdit(str(self.config.user_quests_dir))
        self.quests_dir_edit.textChanged.connect(self._validate_paths)
        uq_btn = QPushButton("Browse...")
        uq_btn.clicked.connect(self._browse_quests_dir)
        uq_row.addWidget(self.quests_dir_edit, stretch=1)
        uq_row.addWidget(uq_btn)
        uq_lay.addLayout(uq_row)
        self.quests_dir_status = QLabel("")
        uq_lay.addWidget(self.quests_dir_status)
        root.addWidget(uq_box)

        # 4. Quest selection
        q_box = QGroupBox("4. Quest to Install")
        q_lay = QVBoxLayout(q_box)
        self.quest_combo = QComboBox()
        self.quest_combo.addItem("HoMM3 Quest: The Blade of Armageddon", "blade")
        self.quest_combo.addItem("HoMM3 All Factions: Clash of Erathia", "all_factions")
        self.quest_combo.addItem("Custom .project.json...", "custom")
        self.quest_combo.currentIndexChanged.connect(self._on_quest_changed)
        q_lay.addWidget(self.quest_combo)

        self.custom_row_widget = QWidget()
        custom_row = QHBoxLayout(self.custom_row_widget)
        custom_row.setContentsMargins(0, 4, 0, 0)
        self.custom_path_edit = QLineEdit(initial_project or "")
        self.custom_path_edit.setPlaceholderText("Select a .project.json file...")
        self.custom_path_edit.textChanged.connect(self._validate_paths)
        custom_btn = QPushButton("Browse...")
        custom_btn.clicked.connect(self._browse_custom_project)
        custom_row.addWidget(self.custom_path_edit, stretch=1)
        custom_row.addWidget(custom_btn)
        q_lay.addWidget(self.custom_row_widget)
        root.addWidget(q_box)

        if initial_project:
            idx = self.quest_combo.findData("custom")
            if idx >= 0:
                self.quest_combo.setCurrentIndex(idx)
        self.custom_row_widget.setVisible(self.quest_combo.currentData() == "custom")

        # Install + Open Full Studio buttons + progress
        btn_row = QHBoxLayout()
        self.install_btn = QPushButton("Install Quest to Majesty")
        self.install_btn.setMinimumHeight(38)
        self.install_btn.setStyleSheet(
            "QPushButton { background-color: #2f6f4e; border: 1px solid #48a374; font-size: 13px; font-weight: bold; }"
            "QPushButton:hover { background-color: #39845e; }"
            "QPushButton:disabled { background-color: #2a2d38; border-color: #3b4050; color: #7a8194; }"
        )
        self.install_btn.clicked.connect(self._start_install)
        self.open_studio_btn = QPushButton("Open Full Studio")
        self.open_studio_btn.setMinimumHeight(38)
        self.open_studio_btn.clicked.connect(self._open_full_studio)
        btn_row.addWidget(self.install_btn, stretch=1)
        btn_row.addWidget(self.open_studio_btn)
        root.addLayout(btn_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(10)
        root.addWidget(self.progress_bar)

        # Collapsible details log
        details_row = QHBoxLayout()
        self.details_btn = QPushButton("Show Details")
        self.details_btn.setCheckable(True)
        self.details_btn.toggled.connect(self._toggle_details)
        self.summary_lbl = QLabel("Ready.")
        self.summary_lbl.setStyleSheet("color: #aeb8cc;")
        details_row.addWidget(self.summary_lbl, stretch=1)
        details_row.addWidget(self.details_btn)
        root.addLayout(details_row)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setVisible(False)
        self.log_view.setMinimumHeight(110)
        root.addWidget(self.log_view, stretch=1)

        self._validate_paths()

    def _toggle_details(self, checked: bool) -> None:
        self.log_view.setVisible(checked)
        self.details_btn.setText("Hide Details" if checked else "Show Details")

    def _browse_majesty(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Majesty Gold HD Folder", self.majesty_edit.text())
        if chosen:
            self.majesty_edit.setText(chosen)

    def _browse_homm3(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select HoMM3 Complete Folder", self.homm3_edit.text())
        if chosen:
            self.homm3_edit.setText(str(normalize_homm3_data_dir(chosen)))

    def _browse_quests_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select MajestyHD User Quests Folder", self.quests_dir_edit.text()
        )
        if chosen:
            self.quests_dir_edit.setText(chosen)

    def _open_full_studio(self) -> None:
        self.config.majesty_dir = self.majesty_edit.text().strip() or self.config.majesty_dir
        h3_raw = self.homm3_edit.text().strip()
        if h3_raw:
            self.config.homm3_data_dir = str(normalize_homm3_data_dir(h3_raw))
        uq_raw = self.quests_dir_edit.text().strip()
        if uq_raw:
            self.config.user_quests_dir = uq_raw
        self.config.save()
        if self._studio_window is None:
            self._studio_window = MainWindow()
        self._studio_window.show()
        self._studio_window.raise_()
        self._studio_window.activateWindow()

    def _browse_custom_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Quest Project JSON", self.custom_path_edit.text(), "Project JSON (*.json)"
        )
        if path:
            self.custom_path_edit.setText(path)

    def _on_quest_changed(self) -> None:
        self.custom_row_widget.setVisible(self.quest_combo.currentData() == "custom")
        self._validate_paths()

    def _validate_paths(self) -> bool:
        maj_dir = Path(self.majesty_edit.text().strip()) if self.majesty_edit.text().strip() else Path("")
        maj_ok = (
            bool(self.majesty_edit.text().strip())
            and (maj_dir / "Data" / "maindata.cam").is_file()
            and (maj_dir / "SDK" / "Gplbcc.exe").is_file()
        )
        if maj_ok:
            self.majesty_status.setText("✓ Ready (Data\\maindata.cam and SDK\\Gplbcc.exe found)")
            self.majesty_status.setStyleSheet("color: #6ee7a8;")
        else:
            self.majesty_status.setText("✗ Select your Majesty Gold HD folder containing Data\\maindata.cam and SDK\\Gplbcc.exe")
            self.majesty_status.setStyleSheet("color: #f48771;")

        h3_raw = self.homm3_edit.text().strip()
        h3_dir = normalize_homm3_data_dir(h3_raw) if h3_raw else Path("")
        h3_ok = bool(h3_raw) and (h3_dir / "H3sprite.lod").is_file()
        if h3_ok:
            self.homm3_status.setText(f"✓ Ready (H3sprite.lod found in {h3_dir})")
            self.homm3_status.setStyleSheet("color: #6ee7a8;")
        else:
            self.homm3_status.setText("✗ Select your HoMM3 Complete folder (or its Data folder containing H3sprite.lod)")
            self.homm3_status.setStyleSheet("color: #f48771;")

        uq_raw = self.quests_dir_edit.text().strip()
        uq_dir = Path(uq_raw) if uq_raw else Path("")
        uq_ok = bool(uq_raw)
        if not uq_ok:
            self.quests_dir_status.setText("✗ Select your Documents\\My Games\\MajestyHD\\Quests folder")
            self.quests_dir_status.setStyleSheet("color: #f48771;")
        elif uq_dir.parent.is_dir():
            self.quests_dir_status.setText(f"✓ Existing MajestyHD folder found ({uq_dir})")
            self.quests_dir_status.setStyleSheet("color: #6ee7a8;")
        else:
            self.quests_dir_status.setText(f"Will create folder on install ({uq_dir})")
            self.quests_dir_status.setStyleSheet("color: #e5c07b;")

        quest_ok = True
        if self.quest_combo.currentData() == "custom":
            cp = Path(self.custom_path_edit.text().strip()) if self.custom_path_edit.text().strip() else Path("")
            quest_ok = bool(self.custom_path_edit.text().strip()) and cp.is_file()

        ready = maj_ok and h3_ok and uq_ok and quest_ok and self._worker is None
        self.install_btn.setEnabled(ready)
        return ready

    def _load_selected_project(self) -> QuestProject:
        mode = self.quest_combo.currentData()
        if mode == "blade":
            p = _find_bundled_project("HoMM3BladeQuest.project.json")
            return QuestProject.load(p) if p is not None else QuestProject.create_armageddons_blade_quest()
        if mode == "all_factions":
            p = _find_bundled_project("HoMM3AllFactions.project.json")
            return QuestProject.load(p) if p is not None else QuestProject.create_all_factions_template()
        return QuestProject.load(self.custom_path_edit.text().strip())

    def _start_install(self) -> None:
        if not self._validate_paths():
            return
        maj_dir = Path(self.majesty_edit.text().strip())
        h3_dir = normalize_homm3_data_dir(self.homm3_edit.text().strip())
        self.config.majesty_dir = str(maj_dir)
        self.config.homm3_data_dir = str(h3_dir)
        self.config.user_quests_dir = self.quests_dir_edit.text().strip()

        try:
            project = self._load_selected_project()
        except Exception as exc:
            QMessageBox.critical(self, "Invalid Quest Project", str(exc))
            return

        self.log_view.clear()
        self.summary_lbl.setText(f"Building and installing {project.display_name}...")
        self.progress_bar.setRange(0, 0)
        self.install_btn.setEnabled(False)
        self.quest_combo.setEnabled(False)

        self._worker = _InstallWorker(project, self.config)
        self._worker.log_line.connect(self._on_log_line)
        self._worker.finished_result.connect(self._on_install_finished)
        self._worker.start()

    def _on_log_line(self, line: str) -> None:
        self.log_view.appendPlainText(line)
        self.summary_lbl.setText(line)

    def _on_install_finished(self, ok: bool, detail: str) -> None:
        if self._worker is not None:
            self._worker.wait()
            self._worker = None
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if ok else 0)
        self.quest_combo.setEnabled(True)
        self._validate_paths()

        if ok:
            self.summary_lbl.setText(f"Installed to {detail}")
            QMessageBox.information(
                self,
                "Quest Installed!",
                f"Quest installed successfully to:\n{detail}\n\n"
                "How to play:\n"
                "1. Launch Majesty Gold HD\n"
                "2. Click The Northern Expansion (not Original Majesty)\n"
                "3. Click Single Player -> Downloadable Quests\n"
                "4. Select the installed quest",
            )
        else:
            self.summary_lbl.setText("Installation failed.")
            self.details_btn.setChecked(True)
            QMessageBox.critical(self, "Installation Failed", detail)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.warning(self, "Install In Progress", "Please wait for the quest installation to finish.")
            event.ignore()
            return
        super().closeEvent(event)


def run_installer_gui(initial_project: str | None = None) -> int:
    """Launch the standalone 1-screen Quest Installer Wizard."""
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)
    win = QuestInstallerWindow(initial_project=initial_project)
    win.show()
    return app.exec()
