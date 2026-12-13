"""Visual Quest Editor Panel (Metadata, Map Template/RGSeditor, Restrictions, Waves, Objectives, Raw GPL)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...config import StudioConfig
from ...formats.q_template import read_q_entry_name
from ...model.project import QuestProject
from ...model.quest import (
    COMMON_MX_BUILDINGS,
    OBJECTIVE_KINDS,
    RESTRICTION_MODES,
    BuildingRestrictionSpec,
    QuestObjectiveSpec,
    WaveEventSpec,
)

_COMMON_WAVE_UNITS = ("Minotaur", "Troll", "Goblin", "Vampire", "Dragon", "Skeleton")


class QuestEditorPanel(QWidget):
    """Visual designer for quest briefings, `.q` templates, restrictions, waves, objectives, and raw GPL."""

    project_changed = Signal()

    def __init__(self, project: QuestProject, config: StudioConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.config = config
        self._loading = False
        self._build_ui()
        self.set_project(project)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self.subtabs = QTabWidget()
        root.addWidget(self.subtabs)

        self.subtabs.addTab(self._build_metadata_tab(), "Metadata, Briefings && Map Template")
        self.subtabs.addTab(self._build_restrictions_tab(), "Restrictions && Spawns")
        self.subtabs.addTab(self._build_waves_tab(), "Waves && Events")
        self.subtabs.addTab(self._build_objectives_tab(), "Objectives && Raw GPL")

    # ------------------------------------------------------------------ Tab 1: Metadata & .q Template
    def _build_metadata_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        top_grp = QGroupBox("Quest Identity & Map Template (Mode 1 + Mode 2)")
        form = QFormLayout(top_grp)

        qname_row = QHBoxLayout()
        self.qname_edit = QLineEdit()
        self.qname_len_lbl = QLabel("0 / ? chars")
        qname_row.addWidget(self.qname_edit, stretch=1)
        qname_row.addWidget(self.qname_len_lbl)
        form.addRow("GPL Entry Name:", qname_row)

        self.prefix_edit = QLineEdit()
        self.disp_edit = QLineEdit()
        self.diff_combo = QComboBox()
        self.diff_combo.addItems(["Easy", "Medium", "Hard", "Master"])
        form.addRow("Unique File Prefix:", self.prefix_edit)
        form.addRow("Quest Display Name:", self.disp_edit)
        form.addRow("Difficulty:", self.diff_combo)

        tpl_row = QHBoxLayout()
        self.tpl_combo = QComboBox()
        self.tpl_combo.setEditable(True)
        self._populate_templates()
        b_browse_q = QPushButton("Browse Custom .q...")
        b_browse_q.clicked.connect(self._browse_custom_q)
        b_rgs = QPushButton("Launch RGSeditor.exe")
        b_rgs.clicked.connect(self._launch_rgseditor)
        tpl_row.addWidget(self.tpl_combo, stretch=1)
        tpl_row.addWidget(b_browse_q)
        tpl_row.addWidget(b_rgs)
        form.addRow("MX .q Template:", tpl_row)

        lay.addWidget(top_grp)

        brief_grp = QGroupBox("Briefings, Localized Messages & Live [newline] Preview")
        bf = QFormLayout(brief_grp)
        self.short_edit = QLineEdit()
        bf.addRow("Short Description:", self.short_edit)

        long_split = QSplitter(Qt.Orientation.Horizontal)
        self.long_edit = QPlainTextEdit()
        self.long_edit.setPlaceholderText("Long briefing text (use [newline] for line breaks)...")
        self.long_preview = QPlainTextEdit()
        self.long_preview.setReadOnly(True)
        self.long_preview.setPlaceholderText("Live [newline] preview...")
        long_split.addWidget(self.long_edit)
        long_split.addWidget(self.long_preview)
        bf.addRow("Long Briefing:", long_split)

        self.win_edit = QLineEdit()
        self.loss_edit = QLineEdit()
        self.intro_chat_edit = QLineEdit()
        self.intro_chat_edit.setPlaceholderText("Optional local chat message displayed when quest starts")
        bf.addRow("Win Message:", self.win_edit)
        bf.addRow("Loss Message:", self.loss_edit)
        bf.addRow("Intro Chat Message:", self.intro_chat_edit)
        lay.addWidget(brief_grp, stretch=1)

        for le in (self.qname_edit, self.prefix_edit, self.disp_edit, self.short_edit, self.win_edit, self.loss_edit, self.intro_chat_edit):
            le.textChanged.connect(self._save_metadata)
        self.diff_combo.currentTextChanged.connect(self._save_metadata)
        self.tpl_combo.currentTextChanged.connect(self._save_metadata)
        self.long_edit.textChanged.connect(self._save_metadata)
        return w

    # ------------------------------------------------------------------ Tab 2: Restrictions & Spawns
    def _build_restrictions_tab(self) -> QWidget:
        w = QWidget()
        split = QSplitter(Qt.Orientation.Horizontal)
        lay = QVBoxLayout(w)
        lay.addWidget(split)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Building & Unit Restrictions:"))
        self.rest_list = QListWidget()
        self.rest_list.currentRowChanged.connect(self._on_rest_selected)
        ll.addWidget(self.rest_list, stretch=1)

        btn_row = QHBoxLayout()
        b_add = QPushButton("+ Add Restriction")
        b_add.clicked.connect(self._add_restriction)
        b_rem = QPushButton("Remove")
        b_rem.clicked.connect(self._remove_restriction)
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_rem)
        ll.addLayout(btn_row)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        r_grp = QGroupBox("Restriction Rule ($DisableUnitType / $EnableUnitType / $SetBuildingLimit)")
        rf = QFormLayout(r_grp)
        self.rest_unit_combo = QComboBox()
        self.rest_unit_combo.setEditable(True)
        self.rest_mode_combo = QComboBox()
        self.rest_mode_combo.addItems(list(RESTRICTION_MODES))
        self.rest_limit_spin = QSpinBox()
        self.rest_limit_spin.setRange(0, 99)
        rf.addRow("Building / Unit Name:", self.rest_unit_combo)
        rf.addRow("Rule Mode:", self.rest_mode_combo)
        rf.addRow("Max Limit:", self.rest_limit_spin)
        rl.addWidget(r_grp)

        self.rest_unit_combo.currentTextChanged.connect(self._save_current_restriction)
        self.rest_mode_combo.currentTextChanged.connect(self._save_current_restriction)
        self.rest_limit_spin.valueChanged.connect(self._save_current_restriction)

        spawns_grp = QGroupBox("Starting Spawns Summary (from Buildings, Units & Special Items)")
        sl = QVBoxLayout(spawns_grp)
        self.spawns_summary = QPlainTextEdit()
        self.spawns_summary.setReadOnly(True)
        b_ref_spawns = QPushButton("Refresh Spawns Summary")
        b_ref_spawns.clicked.connect(self.refresh_spawns_summary)
        sl.addWidget(self.spawns_summary, stretch=1)
        sl.addWidget(b_ref_spawns)
        rl.addWidget(spawns_grp, stretch=1)

        split.addWidget(right)
        split.setSizes([320, 640])
        return w

    # ------------------------------------------------------------------ Tab 3: Waves & Events
    def _build_waves_tab(self) -> QWidget:
        w = QWidget()
        split = QSplitter(Qt.Orientation.Horizontal)
        lay = QVBoxLayout(w)
        lay.addWidget(split)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Timed & Repeating Waves:"))
        self.wave_list = QListWidget()
        self.wave_list.currentRowChanged.connect(self._on_wave_selected)
        ll.addWidget(self.wave_list, stretch=1)

        btn_row = QHBoxLayout()
        b_add = QPushButton("+ Add Wave")
        b_add.clicked.connect(self._add_wave)
        b_rem = QPushButton("Remove")
        b_rem.clicked.connect(self._remove_wave)
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_rem)
        ll.addLayout(btn_row)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        w_grp = QGroupBox("Wave Event Details")
        wf = QFormLayout(w_grp)
        self.wave_name_edit = QLineEdit()
        self.wave_delay_spin = QSpinBox()
        self.wave_delay_spin.setRange(0, 3600000)
        self.wave_delay_spin.setSingleStep(5000)
        self.wave_repeat_spin = QSpinBox()
        self.wave_repeat_spin.setRange(0, 3600000)
        self.wave_repeat_spin.setSingleStep(5000)
        self.wave_unit_combo = QComboBox()
        self.wave_unit_combo.setEditable(True)
        self.wave_count_spin = QSpinBox()
        self.wave_count_spin.setRange(0, 50)
        self.wave_min_dist_spin = QSpinBox()
        self.wave_min_dist_spin.setRange(100, 5000)
        self.wave_min_dist_spin.setSingleStep(50)
        self.wave_max_dist_spin = QSpinBox()
        self.wave_max_dist_spin.setRange(100, 5000)
        self.wave_max_dist_spin.setSingleStep(50)
        self.wave_beacon_chk = QCheckBox("Show minimap beacon on wave lead unit")
        self.wave_chat_edit = QLineEdit()
        self.wave_chat_edit.setPlaceholderText("Optional localized $LocalChatMessage when wave fires")

        wf.addRow("Wave Identifier:", self.wave_name_edit)
        wf.addRow("Initial Delay (ms):", self.wave_delay_spin)
        wf.addRow("Repeat Interval (ms, 0 = one-shot):", self.wave_repeat_spin)
        wf.addRow("Unit GPL Name:", self.wave_unit_combo)
        wf.addRow("Spawn Count:", self.wave_count_spin)
        wf.addRow("Min Dist from Palace:", self.wave_min_dist_spin)
        wf.addRow("Max Dist from Palace:", self.wave_max_dist_spin)
        wf.addRow("", self.wave_beacon_chk)
        wf.addRow("Chat Notification:", self.wave_chat_edit)
        rl.addWidget(w_grp)
        rl.addStretch(1)

        self.wave_name_edit.textChanged.connect(self._save_current_wave)
        self.wave_delay_spin.valueChanged.connect(self._save_current_wave)
        self.wave_repeat_spin.valueChanged.connect(self._save_current_wave)
        self.wave_unit_combo.currentTextChanged.connect(self._save_current_wave)
        self.wave_count_spin.valueChanged.connect(self._save_current_wave)
        self.wave_min_dist_spin.valueChanged.connect(self._save_current_wave)
        self.wave_max_dist_spin.valueChanged.connect(self._save_current_wave)
        self.wave_beacon_chk.toggled.connect(self._save_current_wave)
        self.wave_chat_edit.textChanged.connect(self._save_current_wave)

        split.addWidget(right)
        split.setSizes([320, 640])
        return w

    # ------------------------------------------------------------------ Tab 4: Objectives & Raw GPL
    def _build_objectives_tab(self) -> QWidget:
        w = QWidget()
        split = QSplitter(Qt.Orientation.Horizontal)
        lay = QVBoxLayout(w)
        lay.addWidget(split)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Victory Objectives:"))
        self.obj_list = QListWidget()
        self.obj_list.currentRowChanged.connect(self._on_obj_selected)
        ll.addWidget(self.obj_list, stretch=1)

        btn_row = QHBoxLayout()
        b_add = QPushButton("+ Add Objective")
        b_add.clicked.connect(self._add_objective)
        b_rem = QPushButton("Remove")
        b_rem.clicked.connect(self._remove_objective)
        btn_row.addWidget(b_add)
        btn_row.addWidget(b_rem)
        ll.addLayout(btn_row)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        o_grp = QGroupBox("Objective Settings")
        of = QFormLayout(o_grp)
        self.obj_kind_combo = QComboBox()
        self.obj_kind_combo.addItems(list(OBJECTIVE_KINDS))

        tgt_row = QHBoxLayout()
        self.obj_targets_edit = QLineEdit()
        self.obj_targets_edit.setPlaceholderText("Comma-separated GPL names (blank = any matching lairs/monsters)")
        b_fill_tgts = QPushButton("Fill Project Lairs/Bosses")
        b_fill_tgts.clicked.connect(self._fill_project_targets)
        tgt_row.addWidget(self.obj_targets_edit, stretch=1)
        tgt_row.addWidget(b_fill_tgts)

        self.obj_days_spin = QSpinBox()
        self.obj_days_spin.setRange(1, 365)
        self.obj_gold_spin = QSpinBox()
        self.obj_gold_spin.setRange(100, 1000000)
        self.obj_gold_spin.setSingleStep(1000)
        self.obj_interval_spin = QSpinBox()
        self.obj_interval_spin.setRange(500, 60000)
        self.obj_interval_spin.setSingleStep(500)
        self.obj_chat_edit = QLineEdit()
        self.obj_chat_edit.setPlaceholderText("Optional localized chat message printed on victory")

        of.addRow("Objective Kind:", self.obj_kind_combo)
        of.addRow("Target Names:", tgt_row)
        of.addRow("Survive Days:", self.obj_days_spin)
        of.addRow("Gold Threshold:", self.obj_gold_spin)
        of.addRow("Check Interval (ms):", self.obj_interval_spin)
        of.addRow("Victory Chat Message:", self.obj_chat_edit)
        rl.addWidget(o_grp)

        self.obj_kind_combo.currentTextChanged.connect(self._save_current_objective)
        self.obj_targets_edit.textChanged.connect(self._save_current_objective)
        self.obj_days_spin.valueChanged.connect(self._save_current_objective)
        self.obj_gold_spin.valueChanged.connect(self._save_current_objective)
        self.obj_interval_spin.valueChanged.connect(self._save_current_objective)
        self.obj_chat_edit.textChanged.connect(self._save_current_objective)

        raw_grp = QGroupBox("Raw GPL Escape Hatch")
        raw_l = QFormLayout(raw_grp)
        self.raw_init_edit = QPlainTextEdit()
        self.raw_init_edit.setPlaceholderText("// Inserted inside Quest entry function before end")
        self.raw_extra_edit = QPlainTextEdit()
        self.raw_extra_edit.setPlaceholderText("// Extra top-level GPL helper functions")
        raw_l.addRow("Quest Init Snippet:", self.raw_init_edit)
        raw_l.addRow("Extra Top-Level GPL:", self.raw_extra_edit)
        rl.addWidget(raw_grp, stretch=1)

        self.raw_init_edit.textChanged.connect(self._save_raw_gpl)
        self.raw_extra_edit.textChanged.connect(self._save_raw_gpl)

        split.addWidget(right)
        split.setSizes([320, 640])
        return w

    # ------------------------------------------------------------------ Helpers & Sync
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

    def _resolve_template_path(self, tpl_value: str) -> Path:
        p = Path(tpl_value)
        if not p.is_absolute():
            p = Path(self.config.majesty_dir) / p
        return p

    def _update_entry_length_status(self) -> None:
        qname = self.project.quest_name
        q_path = self._resolve_template_path(self.project.template_q)
        if q_path.exists():
            try:
                max_len = len(read_q_entry_name(q_path))
                if len(qname) <= max_len:
                    self.qname_len_lbl.setText(f"{len(qname)} / {max_len} chars (OK)")
                    self.qname_len_lbl.setStyleSheet("color: #6ee7b7; font-weight: bold;")
                else:
                    self.qname_len_lbl.setText(f"{len(qname)} / {max_len} chars (EXCEEDS TEMPLATE)")
                    self.qname_len_lbl.setStyleSheet("color: #f87171; font-weight: bold;")
                return
            except Exception:
                pass
        self.qname_len_lbl.setText(f"{len(qname)} chars (template missing)")
        self.qname_len_lbl.setStyleSheet("color: #fbbf24;")

    def _browse_custom_q(self) -> None:
        start_dir = str(self.config.quests_mx_dir if self.config.quests_mx_dir.exists() else self.config.majesty_dir)
        path, _ = QFileDialog.getOpenFileName(self, "Select Custom .q Map File", start_dir, "Majesty Quest Map (*.q)")
        if not path:
            return
        prev_loading = self._loading
        self._loading = True
        try:
            idx = self.tpl_combo.findData(path)
            if idx >= 0:
                self.tpl_combo.setCurrentIndex(idx)
            else:
                try:
                    entry = read_q_entry_name(path)
                    self.tpl_combo.addItem(f"{path} (max {len(entry)} chars)", path)
                    self.tpl_combo.setCurrentIndex(self.tpl_combo.count() - 1)
                except Exception:
                    self.tpl_combo.setCurrentText(path)
            self.project.template_q = path
        finally:
            self._loading = prev_loading
        self._update_entry_length_status()
        self.project_changed.emit()

    def _launch_rgseditor(self) -> None:
        exe = self.config.rgseditor_path
        if not exe.exists():
            QMessageBox.warning(self, "RGSeditor Not Found", f"Could not find RGSeditor.exe at:\n{exe}")
            return
        subprocess.Popen([str(exe)], cwd=str(exe.parent))

    def set_project(self, project: QuestProject) -> None:
        self.project = project
        self.refresh_all()

    def refresh_all(self) -> None:
        prev_loading = self._loading
        self._loading = True
        try:
            self._populate_templates()

            self.qname_edit.setText(self.project.quest_name)
            self.prefix_edit.setText(self.project.file_prefix)
            self.disp_edit.setText(self.project.display_name)
            self.diff_combo.setCurrentText(self.project.difficulty)
            idx = self.tpl_combo.findData(self.project.template_q)
            if idx >= 0:
                self.tpl_combo.setCurrentIndex(idx)
            else:
                self.tpl_combo.setCurrentText(self.project.template_q)
            self.short_edit.setText(self.project.short_description)
            self.long_edit.setPlainText(self.project.long_description)
            self.long_preview.setPlainText(self.project.long_description.replace("[newline]", "\n"))
            self.win_edit.setText(self.project.win_message)
            self.loss_edit.setText(self.project.loss_message)
            self.intro_chat_edit.setText(self.project.quest_logic.intro_chat_message)

            self._refresh_choice_combos()
            self._refresh_rest_list(select_row=0 if self.project.quest_logic.restrictions else -1)
            self._refresh_wave_list(select_row=0 if self.project.quest_logic.waves else -1)
            self._refresh_obj_list(select_row=0 if self.project.quest_logic.objectives else -1)

            self.raw_init_edit.setPlainText(self.project.quest_logic.raw_gpl_init)
            self.raw_extra_edit.setPlainText(self.project.quest_logic.raw_gpl_extra)
        finally:
            self._loading = prev_loading

        self._update_entry_length_status()
        self.refresh_spawns_summary()

    def _refresh_choice_combos(self) -> None:
        cur_rest = self.rest_unit_combo.currentText()
        self.rest_unit_combo.clear()
        b_names = list(COMMON_MX_BUILDINGS) + [
            b.name for b in self.project.buildings if b.name not in COMMON_MX_BUILDINGS
        ]
        self.rest_unit_combo.addItems(b_names)
        if cur_rest:
            self.rest_unit_combo.setCurrentText(cur_rest)

        cur_wave = self.wave_unit_combo.currentText()
        self.wave_unit_combo.clear()
        proj_units = [u.name for u in self.project.units if u.kind in ("monster", "boss")]
        u_names = proj_units + [u for u in _COMMON_WAVE_UNITS if u not in proj_units]
        self.wave_unit_combo.addItems(u_names)
        if cur_wave:
            self.wave_unit_combo.setCurrentText(cur_wave)

    def refresh_spawns_summary(self) -> None:
        lines: list[str] = []
        for b in self.project.buildings:
            if b.place_count > 0:
                lines.append(
                    f"[Building/{b.kind}] {b.name} x{b.place_count} (dist {b.min_dist}..{b.max_dist})"
                )
        for u in self.project.units:
            if u.place_count > 0:
                lines.append(
                    f"[Unit/{u.kind}] {u.name} x{u.place_count} (dist {u.min_dist}..{u.max_dist})"
                )
        for it in self.project.items:
            lines.append(f"[Item] {it.name} -> {it.placement_mode}: {it.placement_target or 'Palace'}")
        if not lines:
            lines.append("(No starting building, unit, or special item spawns configured.)")
        self.spawns_summary.setPlainText("\n".join(lines))

    def _save_metadata(self) -> None:
        if self._loading:
            return
        self.project.quest_name = self.qname_edit.text().strip()
        self.project.file_prefix = self.prefix_edit.text().strip()
        self.project.display_name = self.disp_edit.text().strip()
        self.project.difficulty = self.diff_combo.currentText()
        cur_txt = self.tpl_combo.currentText().strip()
        data = self.tpl_combo.currentData()
        if data and (self.tpl_combo.findText(cur_txt) >= 0):
            self.project.template_q = str(data)
        else:
            self.project.template_q = cur_txt.split(" (max ")[0].strip()
        self.project.short_description = self.short_edit.text()
        self.project.long_description = self.long_edit.toPlainText()
        self.long_preview.setPlainText(self.project.long_description.replace("[newline]", "\n"))
        self.project.win_message = self.win_edit.text()
        self.project.loss_message = self.loss_edit.text()
        self.project.quest_logic.intro_chat_message = self.intro_chat_edit.text()
        self._update_entry_length_status()
        self.project_changed.emit()

    # ------------------------------------------------------------------ Restrictions CRUD
    def _refresh_rest_list(self, *, select_row: int = -1) -> None:
        self.rest_list.clear()
        for r in self.project.quest_logic.restrictions:
            suffix = f" ({r.limit})" if r.mode == "limit" else ""
            self.rest_list.addItem(f"[{r.mode}{suffix}] {r.unit_name}")
        if 0 <= select_row < self.rest_list.count():
            self.rest_list.setCurrentRow(select_row)
        else:
            self._on_rest_selected(-1)

    def _on_rest_selected(self, row: int) -> None:
        rests = self.project.quest_logic.restrictions
        has_sel = 0 <= row < len(rests)
        for w in (self.rest_unit_combo, self.rest_mode_combo, self.rest_limit_spin):
            w.setEnabled(has_sel)
        if not has_sel:
            return
        prev_loading = self._loading
        self._loading = True
        try:
            r = rests[row]
            self.rest_unit_combo.setCurrentText(r.unit_name)
            self.rest_mode_combo.setCurrentText(r.mode)
            self.rest_limit_spin.setValue(r.limit)
            self.rest_limit_spin.setEnabled(r.mode == "limit")
        finally:
            self._loading = prev_loading

    def _add_restriction(self) -> None:
        self.project.quest_logic.restrictions.append(BuildingRestrictionSpec())
        self._refresh_rest_list(select_row=len(self.project.quest_logic.restrictions) - 1)
        self.project_changed.emit()

    def _remove_restriction(self) -> None:
        row = self.rest_list.currentRow()
        rests = self.project.quest_logic.restrictions
        if 0 <= row < len(rests):
            rests.pop(row)
            self._refresh_rest_list(select_row=min(row, len(rests) - 1))
            self.project_changed.emit()

    def _save_current_restriction(self) -> None:
        if self._loading:
            return
        row = self.rest_list.currentRow()
        rests = self.project.quest_logic.restrictions
        if not (0 <= row < len(rests)):
            return
        r = rests[row]
        r.unit_name = self.rest_unit_combo.currentText().strip()
        r.mode = self.rest_mode_combo.currentText()
        r.limit = self.rest_limit_spin.value()
        self.rest_limit_spin.setEnabled(r.mode == "limit")
        suffix = f" ({r.limit})" if r.mode == "limit" else ""
        if item := self.rest_list.item(row):
            item.setText(f"[{r.mode}{suffix}] {r.unit_name}")
        self.project_changed.emit()

    # ------------------------------------------------------------------ Waves CRUD
    def _refresh_wave_list(self, *, select_row: int = -1) -> None:
        self.wave_list.clear()
        for w in self.project.quest_logic.waves:
            timing = f"every {w.repeat_interval_ms // 1000}s" if w.repeat_interval_ms > 0 else f"at {w.delay_ms // 1000}s"
            self.wave_list.addItem(f"{w.name} ({w.count}x {w.unit_name}, {timing})")
        if 0 <= select_row < self.wave_list.count():
            self.wave_list.setCurrentRow(select_row)
        else:
            self._on_wave_selected(-1)

    def _on_wave_selected(self, row: int) -> None:
        waves = self.project.quest_logic.waves
        has_sel = 0 <= row < len(waves)
        for widget in (
            self.wave_name_edit,
            self.wave_delay_spin,
            self.wave_repeat_spin,
            self.wave_unit_combo,
            self.wave_count_spin,
            self.wave_min_dist_spin,
            self.wave_max_dist_spin,
            self.wave_beacon_chk,
            self.wave_chat_edit,
        ):
            widget.setEnabled(has_sel)
        if not has_sel:
            return
        prev_loading = self._loading
        self._loading = True
        try:
            w = waves[row]
            self.wave_name_edit.setText(w.name)
            self.wave_delay_spin.setValue(w.delay_ms)
            self.wave_repeat_spin.setValue(w.repeat_interval_ms)
            self.wave_unit_combo.setCurrentText(w.unit_name)
            self.wave_count_spin.setValue(w.count)
            self.wave_min_dist_spin.setValue(w.min_dist)
            self.wave_max_dist_spin.setValue(w.max_dist)
            self.wave_beacon_chk.setChecked(w.minimap_beacon)
            self.wave_chat_edit.setText(w.chat_message)
        finally:
            self._loading = prev_loading

    def _add_wave(self) -> None:
        idx = len(self.project.quest_logic.waves) + 1
        self.project.quest_logic.waves.append(WaveEventSpec(name=f"Wave_{idx}"))
        self._refresh_wave_list(select_row=idx - 1)
        self.project_changed.emit()

    def _remove_wave(self) -> None:
        row = self.wave_list.currentRow()
        waves = self.project.quest_logic.waves
        if 0 <= row < len(waves):
            waves.pop(row)
            self._refresh_wave_list(select_row=min(row, len(waves) - 1))
            self.project_changed.emit()

    def _save_current_wave(self) -> None:
        if self._loading:
            return
        row = self.wave_list.currentRow()
        waves = self.project.quest_logic.waves
        if not (0 <= row < len(waves)):
            return
        w = waves[row]
        w.name = self.wave_name_edit.text().strip()
        w.delay_ms = self.wave_delay_spin.value()
        w.repeat_interval_ms = self.wave_repeat_spin.value()
        w.unit_name = self.wave_unit_combo.currentText().strip()
        w.count = self.wave_count_spin.value()
        w.min_dist = self.wave_min_dist_spin.value()
        w.max_dist = self.wave_max_dist_spin.value()
        w.minimap_beacon = self.wave_beacon_chk.isChecked()
        w.chat_message = self.wave_chat_edit.text()
        timing = f"every {w.repeat_interval_ms // 1000}s" if w.repeat_interval_ms > 0 else f"at {w.delay_ms // 1000}s"
        if item := self.wave_list.item(row):
            item.setText(f"{w.name} ({w.count}x {w.unit_name}, {timing})")
        self.project_changed.emit()

    # ------------------------------------------------------------------ Objectives & Raw GPL CRUD
    def _refresh_obj_list(self, *, select_row: int = -1) -> None:
        self.obj_list.clear()
        for idx, obj in enumerate(self.project.quest_logic.objectives, start=1):
            self.obj_list.addItem(self._format_obj_label(idx, obj))
        if 0 <= select_row < self.obj_list.count():
            self.obj_list.setCurrentRow(select_row)
        else:
            self._on_obj_selected(-1)

    @staticmethod
    def _format_obj_label(idx: int, obj: QuestObjectiveSpec) -> str:
        if obj.kind == "survive_days":
            return f"#{idx} survive_days ({obj.days}d)"
        if obj.kind == "gold_threshold":
            return f"#{idx} gold_threshold ({obj.gold_amount}g)"
        tgts = ", ".join(obj.target_names) if obj.target_names else "any"
        return f"#{idx} {obj.kind} ({tgts})"

    def _update_obj_field_states(self, kind: str | None) -> None:
        has_sel = kind is not None
        self.obj_kind_combo.setEnabled(has_sel)
        self.obj_interval_spin.setEnabled(has_sel and kind != "survive_days")
        self.obj_chat_edit.setEnabled(has_sel)
        self.obj_targets_edit.setEnabled(has_sel and kind in ("destroy_lairs", "defeat_units"))
        self.obj_days_spin.setEnabled(has_sel and kind == "survive_days")
        self.obj_gold_spin.setEnabled(has_sel and kind == "gold_threshold")

    def _on_obj_selected(self, row: int) -> None:
        objs = self.project.quest_logic.objectives
        if not (0 <= row < len(objs)):
            self._update_obj_field_states(None)
            return
        prev_loading = self._loading
        self._loading = True
        try:
            obj = objs[row]
            self.obj_kind_combo.setCurrentText(obj.kind)
            self.obj_targets_edit.setText(", ".join(obj.target_names))
            self.obj_days_spin.setValue(obj.days)
            self.obj_gold_spin.setValue(obj.gold_amount)
            self.obj_interval_spin.setValue(obj.check_interval_ms)
            self.obj_chat_edit.setText(obj.victory_chat_message)
            self._update_obj_field_states(obj.kind)
        finally:
            self._loading = prev_loading

    def _add_objective(self) -> None:
        self.project.quest_logic.objectives.append(QuestObjectiveSpec())
        self._refresh_obj_list(select_row=len(self.project.quest_logic.objectives) - 1)
        self.project_changed.emit()

    def _remove_objective(self) -> None:
        row = self.obj_list.currentRow()
        objs = self.project.quest_logic.objectives
        if 0 <= row < len(objs):
            objs.pop(row)
            self._refresh_obj_list(select_row=min(row, len(objs) - 1))
            self.project_changed.emit()

    def _fill_project_targets(self) -> None:
        row = self.obj_list.currentRow()
        objs = self.project.quest_logic.objectives
        if not (0 <= row < len(objs)):
            return
        kind = self.obj_kind_combo.currentText()
        if kind == "destroy_lairs":
            names = [b.name for b in self.project.buildings if b.kind == "lair"]
        elif kind == "defeat_units":
            names = [u.name for u in self.project.units if u.kind in ("monster", "boss")]
        else:
            names = []
        self.obj_targets_edit.setText(", ".join(names))

    def _save_current_objective(self) -> None:
        if self._loading:
            return
        row = self.obj_list.currentRow()
        objs = self.project.quest_logic.objectives
        if not (0 <= row < len(objs)):
            return
        obj = objs[row]
        obj.kind = self.obj_kind_combo.currentText()
        obj.target_names = [t.strip() for t in self.obj_targets_edit.text().split(",") if t.strip()]
        obj.days = self.obj_days_spin.value()
        obj.gold_amount = self.obj_gold_spin.value()
        obj.check_interval_ms = self.obj_interval_spin.value()
        obj.victory_chat_message = self.obj_chat_edit.text()
        self._update_obj_field_states(obj.kind)
        if item := self.obj_list.item(row):
            item.setText(self._format_obj_label(row + 1, obj))
        self.project_changed.emit()

    def _save_raw_gpl(self) -> None:
        if self._loading:
            return
        self.project.quest_logic.raw_gpl_init = self.raw_init_edit.toPlainText()
        self.project.quest_logic.raw_gpl_extra = self.raw_extra_edit.toPlainText()
        self.project_changed.emit()
