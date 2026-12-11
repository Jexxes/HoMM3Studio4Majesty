"""Quest Pack Build, SDK Preview, and Safe Majesty Installer Panel."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...builder.gpl_gen import generate_dat, generate_gpl
from ...builder.packager import ArtLeakError, package_public_release
from ...builder.quest_builder import build_quest_pack, install_quest_pack
from ...builder.xml_gen import (
    generate_actions_xml,
    generate_buildings_xml,
    generate_characters_xml,
    generate_items_xml,
    generate_mqxml,
    generate_overlays_xml,
    generate_projectiles_xml,
    generate_text_xml,
)
from ...config import StudioConfig
from ...formats.q_template import read_q_entry_name
from ...model.project import QuestProject
from ...model.validator import validate_project


class BuildPanel(QWidget):
    """Configure quest metadata, inspect generated SDK XML/GPL, compile via Gplbcc.exe, and install."""

    def __init__(self, project: QuestProject, config: StudioConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.config = config
        self._loading = False
        self._build_ui()
        self.set_project(project)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split, stretch=1)

        # ---- Left: Quest Metadata + Actions ----
        left = QWidget()
        ll = QVBoxLayout(left)

        meta_grp = QGroupBox("Quest Metadata (MX Dataset)")
        mf = QFormLayout(meta_grp)
        self.qname_edit = QLineEdit()
        self.prefix_edit = QLineEdit()
        self.disp_edit = QLineEdit()
        self.diff_combo = QComboBox(); self.diff_combo.addItems(["Easy", "Medium", "Hard", "Master"])
        self.tpl_combo = QComboBox(); self.tpl_combo.setEditable(True)
        self._populate_templates()
        self.short_edit = QLineEdit()
        self.long_edit = QLineEdit()
        self.win_edit = QLineEdit()
        self.loss_edit = QLineEdit()

        mf.addRow("GPL Entry Name:", self.qname_edit)
        mf.addRow("Unique File Prefix:", self.prefix_edit)
        mf.addRow("Quest Display Name:", self.disp_edit)
        mf.addRow("Difficulty:", self.diff_combo)
        mf.addRow("MX .q Template:", self.tpl_combo)
        mf.addRow("Short Desc:", self.short_edit)
        mf.addRow("Long Briefing:", self.long_edit)
        mf.addRow("Win Message:", self.win_edit)
        mf.addRow("Loss Message:", self.loss_edit)
        ll.addWidget(meta_grp)

        for w in (self.qname_edit, self.prefix_edit, self.disp_edit, self.short_edit, self.long_edit, self.win_edit, self.loss_edit):
            w.textChanged.connect(self._save_meta)
        self.diff_combo.currentTextChanged.connect(self._save_meta)
        self.tpl_combo.currentTextChanged.connect(self._save_meta)

        act_row = QHBoxLayout()
        b_val = QPushButton("Validate")
        b_val.clicked.connect(self._run_validate)
        b_prev = QPushButton("Refresh Code Preview")
        b_prev.clicked.connect(self.refresh_code_preview)
        b_build = QPushButton("Build Local")
        b_build.clicked.connect(lambda: self._run_build(install=False))
        b_inst = QPushButton("Build && Install to Majesty")
        b_inst.clicked.connect(lambda: self._run_build(install=True))
        b_pkg = QPushButton("Package Public Release (.zip)...")
        b_pkg.clicked.connect(self._run_package)
        for b in (b_val, b_prev, b_build, b_inst, b_pkg):
            act_row.addWidget(b)
        ll.addLayout(act_row)

        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setPlaceholderText("Build & Gplbcc.exe compiler output will appear here...")
        ll.addWidget(self.console, stretch=1)
        split.addWidget(left)

        # ---- Right: Generated SDK Code Preview ----
        right = QTabWidget()
        self.gpl_view = QPlainTextEdit(); self.gpl_view.setReadOnly(True)
        self.dat_view = QPlainTextEdit(); self.dat_view.setReadOnly(True)
        self.mqxml_view = QPlainTextEdit(); self.mqxml_view.setReadOnly(True)
        self.xml_view = QPlainTextEdit(); self.xml_view.setReadOnly(True)
        self.items_xml_view = QPlainTextEdit(); self.items_xml_view.setReadOnly(True)
        self.spells_xml_view = QPlainTextEdit(); self.spells_xml_view.setReadOnly(True)
        right.addTab(self.gpl_view, "Quest .gpl")
        right.addTab(self.dat_view, "Prototypes .dat")
        right.addTab(self.mqxml_view, "Quest .mqxml")
        right.addTab(self.xml_view, "Descriptions & Strings XML")
        right.addTab(self.items_xml_view, "Items XML")
        right.addTab(self.spells_xml_view, "Spells & Effects XML")
        split.addWidget(right)
        split.setSizes([520, 580])

    def _populate_templates(self) -> None:
        self.tpl_combo.clear()
        qmx = self.config.quests_mx_dir
        if qmx.exists():
            for p in sorted(qmx.glob("*.q")):
                if "freestyle" in p.name.lower():
                    continue
                try:
                    entry = read_q_entry_name(p)
                    self.tpl_combo.addItem(f"QuestsMX/{p.name} (max {len(entry)} chars)", f"QuestsMX/{p.name}")
                except Exception:
                    self.tpl_combo.addItem(f"QuestsMX/{p.name}", f"QuestsMX/{p.name}")

    def set_project(self, project: QuestProject) -> None:
        self.project = project
        self._loading = True
        self.qname_edit.setText(project.quest_name)
        self.prefix_edit.setText(project.file_prefix)
        self.disp_edit.setText(project.display_name)
        self.diff_combo.setCurrentText(project.difficulty)
        idx = self.tpl_combo.findData(project.template_q)
        if idx >= 0:
            self.tpl_combo.setCurrentIndex(idx)
        else:
            self.tpl_combo.setCurrentText(project.template_q)
        self.short_edit.setText(project.short_description)
        self.long_edit.setText(project.long_description)
        self.win_edit.setText(project.win_message)
        self.loss_edit.setText(project.loss_message)
        self._loading = False
        self.refresh_code_preview()

    def _save_meta(self) -> None:
        if self._loading:
            return
        self.project.quest_name = self.qname_edit.text().strip()
        self.project.file_prefix = self.prefix_edit.text().strip()
        self.project.display_name = self.disp_edit.text().strip()
        self.project.difficulty = self.diff_combo.currentText()
        data = self.tpl_combo.currentData()
        self.project.template_q = str(data) if data else self.tpl_combo.currentText().split(" ")[0].strip()
        self.project.short_description = self.short_edit.text()
        self.project.long_description = self.long_edit.text()
        self.project.win_message = self.win_edit.text()
        self.project.loss_message = self.loss_edit.text()

    def refresh_code_preview(self) -> None:
        self.gpl_view.setPlainText(generate_gpl(self.project))
        dat_text = generate_dat(self.project)
        self.dat_view.setPlainText(dat_text)
        self.mqxml_view.setPlainText(
            generate_mqxml(
                self.project,
                has_buildings=bool(self.project.buildings),
                has_characters=bool(self.project.units),
                has_cam=bool(
                    self.project.buildings or self.project.units or self.project.items or self.project.effects
                ),
                has_items=bool(self.project.items),
                has_overlays=any(e.kind == "overlay" for e in self.project.effects),
                has_projectiles=any(e.kind == "projectile" for e in self.project.effects),
                has_actions=any(s.kind == "action" for s in self.project.spells),
                has_dat=bool(dat_text.strip()),
            )
        )
        xml_combined = (
            "<!-- === Buildings.xml === -->\n"
            + generate_buildings_xml(self.project)
            + "\n<!-- === Characters.xml === -->\n"
            + generate_characters_xml(self.project)
            + "\n<!-- === Text.xml (<Strings>) === -->\n"
            + generate_text_xml(self.project)
        )
        self.xml_view.setPlainText(xml_combined)
        self.items_xml_view.setPlainText(generate_items_xml(self.project))
        self.spells_xml_view.setPlainText(
            "<!-- === Overlays.xml === -->\n"
            + generate_overlays_xml(self.project)
            + "\n<!-- === Projectiles.xml === -->\n"
            + generate_projectiles_xml(self.project)
            + "\n<!-- === Actions.xml === -->\n"
            + generate_actions_xml(self.project)
        )

    def _run_validate(self) -> None:
        self.console.clear()
        issues = validate_project(self.project, self.config)
        if not issues:
            self.console.appendPlainText("[OK] Project passed all SDK validation checks.")
        else:
            for iss in issues:
                self.console.appendPlainText(f"[{iss.severity.upper()}] {iss.message}")

    def _run_build(self, *, install: bool) -> None:
        self.refresh_code_preview()
        self.console.clear()
        res = build_quest_pack(
            self.project,
            self.config,
            log_cb=self.console.appendPlainText,
        )
        if not res.success:
            QMessageBox.warning(self, "Build Failed", "See the build console for details.")
            return
        if install:
            dst = install_quest_pack(res.output_dir, self.config, log_cb=self.console.appendPlainText)
            QMessageBox.information(self, "Installed", f"Quest Pack built and installed to:\n{dst}")
        else:
            QMessageBox.information(self, "Build Complete", f"Quest Pack built in:\n{res.output_dir}")

    def _run_package(self) -> None:
        default_name = f"{self.project.file_prefix}_Release.zip"
        path, _ = QFileDialog.getSaveFileName(self, "Package Public Release", default_name, "Zip Archives (*.zip)")
        if not path:
            return
        self.console.clear()
        try:
            out_zip = package_public_release(
                self.project,
                path,
                log_cb=self.console.appendPlainText,
            )
            QMessageBox.information(self, "Packaged", f"Clean public release zip created:\n{out_zip}")
        except ArtLeakError as exc:
            QMessageBox.critical(self, "Art Leak Detected — Refused to Package", str(exc))
        except Exception as exc:
            QMessageBox.critical(self, "Packaging Failed", str(exc))
