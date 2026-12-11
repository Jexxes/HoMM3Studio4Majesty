"""PySide6 Editor Panel for Custom Spells & Effect Sprites (Overlays, Projectiles, Actions & Sovereign Overrides)."""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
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
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...art.converters import ArchivePool, HOMM3_NOTABLE_EFFECTS, convert_effect_to_bundle
from ...art.exporters import export_sprite_sheet
from ...art.sprite_model import load_from_cam
from ...config import StudioConfig
from ...formats.cam import CamArchive, build_cam_bytes
from ...formats.imag import merge_bundles
from ...formats.setnames import load_set_names
from ...model.assets import (
    EFFECT_ANCHOR_MODES,
    EFFECT_KINDS,
    SOVEREIGN_SPELL_SLOTS,
    SPELL_BUFF_STATS,
    SPELL_EFFECT_MODES,
    SPELL_KINDS,
    SPELL_TYPES,
    ArtSourceSpec,
    EffectSpec,
    SpellSpec,
)
from ...model.project import QuestProject
from ..dialogs.sheet_import_dialog import IMAGE_OR_JSON_FILTER, SpriteSheetImportDialog
from ..widgets.sprite_canvas import SpriteCanvas
from ..widgets.timeline_bar import TimelineBar
from .buildings_panel import ART_KINDS


class SpellsPanel(QWidget):
    """Author custom Spells (Actions & Sovereign Overrides) and Effect Sprites (Overlays & Projectiles)."""

    def __init__(self, project: QuestProject, config: StudioConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.config = config
        self.set_names = load_set_names(config.data_dir)
        self._loading_eff = False
        self._loading_sp = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(lambda: self._preview_effect(silent=True))
        self._build_ui()
        self.refresh_list()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self.sub_tabs = QTabWidget()
        root.addWidget(self.sub_tabs)

        self.sub_tabs.addTab(self._build_spells_tab(), "Spells (Actions && Sovereign)")
        self.sub_tabs.addTab(self._build_effects_tab(), "Effect Sprites (Overlays && Projectiles)")

    # ------------------------------------------------------------------
    # Sub-tab 1: Spells
    # ------------------------------------------------------------------
    def _build_spells_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split)

        left = QWidget()
        left.setMaximumWidth(260)
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Project Spells:"))
        self.sp_list = QListWidget()
        self.sp_list.currentRowChanged.connect(self._on_select_spell)
        ll.addWidget(self.sp_list, stretch=1)

        r1 = QHBoxLayout()
        b_add = QPushButton("+ Action Spell")
        b_add.clicked.connect(lambda: self._add_spell("action"))
        b_sov = QPushButton("+ Sovereign")
        b_sov.clicked.connect(lambda: self._add_spell("sovereign_override"))
        r1.addWidget(b_add)
        r1.addWidget(b_sov)
        ll.addLayout(r1)

        r2 = QHBoxLayout()
        b_dup = QPushButton("Duplicate")
        b_dup.clicked.connect(self._dup_spell)
        b_del = QPushButton("Delete")
        b_del.clicked.connect(self._del_spell)
        r2.addWidget(b_dup)
        r2.addWidget(b_del)
        ll.addLayout(r2)
        split.addWidget(left)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        fl = QVBoxLayout(host)

        # Identity
        id_grp = QGroupBox("Spell Identity && Delivery")
        idf = QFormLayout(id_grp)
        self.sp_id_edit = QLineEdit(); self.sp_id_edit.setMaxLength(4)
        self.sp_name_edit = QLineEdit()
        self.sp_disp_edit = QLineEdit()
        self.sp_kind_combo = QComboBox(); self.sp_kind_combo.addItems(list(SPELL_KINDS))
        self.sp_sov_combo = QComboBox(); self.sp_sov_combo.setEditable(True)
        self.sp_sov_combo.addItems(list(SOVEREIGN_SPELL_SLOTS))
        self.sp_type_combo = QComboBox(); self.sp_type_combo.setEditable(True)
        self.sp_type_combo.addItems(list(SPELL_TYPES))
        self.sp_sound_edit = QLineEdit()
        self.sp_sound_edit.setPlaceholderText("Optional Majesty sound (e.g. Energy_Blast, Healing, Lightning_Bolt)")

        idf.addRow("4-Char Action ID:", self.sp_id_edit)
        idf.addRow("GPL/XML Name:", self.sp_name_edit)
        idf.addRow("Display Name:", self.sp_disp_edit)
        idf.addRow("Spell Kind:", self.sp_kind_combo)
        idf.addRow("Sovereign Slot:", self.sp_sov_combo)
        idf.addRow("SpellType:", self.sp_type_combo)
        idf.addRow("Cast Sound:", self.sp_sound_edit)
        fl.addWidget(id_grp)

        # Effect & Numbers
        eff_grp = QGroupBox("Effect Behaviour && Parameters")
        ef = QFormLayout(eff_grp)
        self.sp_mode_combo = QComboBox(); self.sp_mode_combo.addItems(list(SPELL_EFFECT_MODES))
        self.sp_power_spin = QSpinBox(); self.sp_power_spin.setRange(-1000, 10000)
        self.sp_radius_spin = QSpinBox(); self.sp_radius_spin.setRange(10, 2000)
        self.sp_buff_combo = QComboBox(); self.sp_buff_combo.addItems(list(SPELL_BUFF_STATS.keys()))
        self.sp_summon_edit = QLineEdit()
        self.sp_summon_cnt = QSpinBox(); self.sp_summon_cnt.setRange(1, 20)
        self.sp_dur_spin = QSpinBox(); self.sp_dur_spin.setRange(0, 600000); self.sp_dur_spin.setSingleStep(1000)
        self.sp_cd_spin = QSpinBox(); self.sp_cd_spin.setRange(0, 600000); self.sp_cd_spin.setSingleStep(1000)
        self.sp_lvl_spin = QSpinBox(); self.sp_lvl_spin.setRange(0, 50)
        self.sp_rank_spin = QSpinBox(); self.sp_rank_spin.setRange(1, 10)
        self.sp_ov_combo = QComboBox(); self.sp_ov_combo.setEditable(True)
        self.sp_proj_combo = QComboBox(); self.sp_proj_combo.setEditable(True)

        ef.addRow("Effect Mode:", self.sp_mode_combo)
        ef.addRow("Power (Dmg/Heal/Buff):", self.sp_power_spin)
        ef.addRow("AoE Radius:", self.sp_radius_spin)
        ef.addRow("Buff Attribute:", self.sp_buff_combo)
        ef.addRow("Summon Unit:", self.sp_summon_edit)
        ef.addRow("Summon Count:", self.sp_summon_cnt)
        ef.addRow("Effector Duration (ms):", self.sp_dur_spin)
        ef.addRow("Cooldown Timeout (ms):", self.sp_cd_spin)
        ef.addRow("Required Level / Rank:", self._pair(self.sp_lvl_spin, self.sp_rank_spin))
        ef.addRow("Visual Overlay:", self.sp_ov_combo)
        ef.addRow("Projectile Missile:", self.sp_proj_combo)
        fl.addWidget(eff_grp)

        # Raw GPL
        self.sp_raw_grp = QGroupBox("Raw GPL Body (used when Effect Mode == 'raw_gpl')")
        rl = QVBoxLayout(self.sp_raw_grp)
        self.sp_raw_edit = QPlainTextEdit()
        self.sp_raw_edit.setMinimumHeight(130)
        self.sp_raw_edit.setPlaceholderText(
            'Example:\n  if ($IsValidGamePiece(target)) $spell_attack(thisAgent, target, 30);'
        )
        rl.addWidget(self.sp_raw_edit)
        fl.addWidget(self.sp_raw_grp)

        for widget in (self.sp_id_edit, self.sp_name_edit, self.sp_disp_edit, self.sp_sound_edit, self.sp_summon_edit):
            widget.textChanged.connect(self._save_spell)
        self.sp_raw_edit.textChanged.connect(self._save_spell)
        for widget in (
            self.sp_kind_combo,
            self.sp_sov_combo,
            self.sp_type_combo,
            self.sp_mode_combo,
            self.sp_buff_combo,
            self.sp_ov_combo,
            self.sp_proj_combo,
        ):
            widget.currentTextChanged.connect(self._save_spell)
        self.sp_kind_combo.currentTextChanged.connect(self._update_spell_visibility)
        self.sp_mode_combo.currentTextChanged.connect(self._update_spell_visibility)
        for widget in (
            self.sp_power_spin,
            self.sp_radius_spin,
            self.sp_summon_cnt,
            self.sp_dur_spin,
            self.sp_cd_spin,
            self.sp_lvl_spin,
            self.sp_rank_spin,
        ):
            widget.valueChanged.connect(self._save_spell)

        fl.addStretch()
        scroll.setWidget(host)
        split.addWidget(scroll)
        split.setSizes([240, 760])
        return w

    # ------------------------------------------------------------------
    # Sub-tab 2: Effects
    # ------------------------------------------------------------------
    def _build_effects_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split)

        left = QWidget()
        left.setMaximumWidth(250)
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Project Effect Sprites:"))
        self.eff_list = QListWidget()
        self.eff_list.currentRowChanged.connect(self._on_select_effect)
        ll.addWidget(self.eff_list, stretch=1)

        r1 = QHBoxLayout()
        b_ov = QPushButton("+ Overlay")
        b_ov.clicked.connect(lambda: self._add_effect("overlay"))
        b_pr = QPushButton("+ Projectile")
        b_pr.clicked.connect(lambda: self._add_effect("projectile"))
        r1.addWidget(b_ov)
        r1.addWidget(b_pr)
        ll.addLayout(r1)

        r2 = QHBoxLayout()
        b_dup = QPushButton("Duplicate")
        b_dup.clicked.connect(self._dup_effect)
        b_del = QPushButton("Delete")
        b_del.clicked.connect(self._del_effect)
        r2.addWidget(b_dup)
        r2.addWidget(b_del)
        ll.addLayout(r2)
        split.addWidget(left)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        fl = QVBoxLayout(host)

        id_grp = QGroupBox("Effect Identity && Schema")
        idf = QFormLayout(id_grp)
        self.eff_id_edit = QLineEdit(); self.eff_id_edit.setMaxLength(4)
        self.eff_name_edit = QLineEdit()
        self.eff_disp_edit = QLineEdit()
        self.eff_kind_combo = QComboBox(); self.eff_kind_combo.addItems(list(EFFECT_KINDS))
        self.eff_mode_combo = QComboBox(); self.eff_mode_combo.addItems(["additive", "slot_override"])
        self.eff_tpl_edit = QLineEdit()
        self.eff_img_edit = QLineEdit(); self.eff_img_edit.setMaxLength(4)
        self.eff_anchor_combo = QComboBox(); self.eff_anchor_combo.addItems(list(EFFECT_ANCHOR_MODES))
        self.eff_attach_spin = QSpinBox(); self.eff_attach_spin.setRange(0, 10)
        self.eff_prio_spin = QSpinBox(); self.eff_prio_spin.setRange(-10, 10)
        self.eff_move_edit = QLineEdit()
        self.eff_sound_edit = QLineEdit()

        idf.addRow("4-Char ID:", self.eff_id_edit)
        idf.addRow("GPL/XML Name:", self.eff_name_edit)
        idf.addRow("Display Name:", self.eff_disp_edit)
        idf.addRow("Kind:", self.eff_kind_combo)
        idf.addRow("Delivery Mode:", self.eff_mode_combo)
        idf.addRow("Template IMAG (HRB1/WPa2/WRC1):", self.eff_tpl_edit)
        idf.addRow("4-Char Image ID:", self.eff_img_edit)
        idf.addRow("Anchor Mode:", self.eff_anchor_combo)
        idf.addRow("Attachment Point ID:", self.eff_attach_spin)
        idf.addRow("Stack Priority:", self.eff_prio_spin)
        idf.addRow("Projectile Movement Class:", self.eff_move_edit)
        idf.addRow("Default Sound:", self.eff_sound_edit)
        fl.addWidget(id_grp)

        art_grp = QGroupBox("Effect Art Source (HoMM3 Spell .def or Custom Sheet)")
        af = QFormLayout(art_grp)
        self.eff_preset_combo = QComboBox()
        self.eff_preset_combo.addItem("— Select HoMM3 Spell Effect Preset —", None)
        for def_name, label, anchor, sc in HOMM3_NOTABLE_EFFECTS:
            self.eff_preset_combo.addItem(f"{label} ({def_name})", (def_name, anchor, sc))
        self.eff_preset_combo.currentIndexChanged.connect(self._on_effect_preset)

        self.eff_art_kind = QComboBox(); self.eff_art_kind.addItems(ART_KINDS)
        arch_row = QHBoxLayout()
        self.eff_art_arch = QLineEdit()
        b_br = QPushButton("Browse...")
        b_br.clicked.connect(self._browse_eff_art)
        b_imp = QPushButton("Import Sheet (PNG/JPG)...")
        b_imp.clicked.connect(self._import_eff_sheet)
        arch_row.addWidget(self.eff_art_arch, stretch=1)
        arch_row.addWidget(b_br)
        arch_row.addWidget(b_imp)
        self.eff_art_entry = QLineEdit()
        self.eff_scale_spin = QDoubleSpinBox()
        self.eff_scale_spin.setRange(0.1, 8.0); self.eff_scale_spin.setSingleStep(0.05)
        self.eff_offx_spin = QSpinBox(); self.eff_offx_spin.setRange(-300, 300)
        self.eff_offy_spin = QSpinBox(); self.eff_offy_spin.setRange(-300, 300)

        af.addRow("HoMM3 Effect Preset:", self.eff_preset_combo)
        af.addRow("Source Kind:", self.eff_art_kind)
        af.addRow("Archive / File Path:", arch_row)
        af.addRow("Entry (.def / IMAG):", self.eff_art_entry)
        af.addRow("Scale Factor:", self.eff_scale_spin)
        af.addRow("Offset X / Y:", self._pair(self.eff_offx_spin, self.eff_offy_spin))
        fl.addWidget(art_grp)

        for widget in (
            self.eff_id_edit,
            self.eff_name_edit,
            self.eff_disp_edit,
            self.eff_tpl_edit,
            self.eff_img_edit,
            self.eff_move_edit,
            self.eff_sound_edit,
            self.eff_art_arch,
            self.eff_art_entry,
        ):
            widget.textChanged.connect(self._save_effect)
        for widget in (self.eff_kind_combo, self.eff_mode_combo, self.eff_anchor_combo, self.eff_art_kind):
            widget.currentTextChanged.connect(self._save_effect)
        for widget in (
            self.eff_attach_spin,
            self.eff_prio_spin,
            self.eff_scale_spin,
            self.eff_offx_spin,
            self.eff_offy_spin,
        ):
            widget.valueChanged.connect(self._save_effect)

        fl.addStretch()
        scroll.setWidget(host)
        split.addWidget(scroll)

        right = QWidget()
        rl = QVBoxLayout(right)
        b_prev = QPushButton("Convert && Refresh Effect .cam Preview")
        b_prev.clicked.connect(lambda: self._preview_effect(silent=False))
        rl.addWidget(b_prev)
        self.canvas = SpriteCanvas()
        self.canvas.interactive_edit = False
        rl.addWidget(self.canvas, stretch=1)
        self.timeline = TimelineBar()
        self.timeline.frame_changed.connect(self.canvas.set_frame)
        rl.addWidget(self.timeline)
        split.addWidget(right)
        split.setSizes([210, 440, 450])
        return w

    @staticmethod
    def _pair(a: QWidget, b: QWidget) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(a)
        lay.addWidget(b)
        return w

    # ------------------------------------------------------------------
    # Refresh & Selection
    # ------------------------------------------------------------------
    def set_project(self, project: QuestProject) -> None:
        self.project = project
        self.refresh_list()

    def refresh_list(self) -> None:
        # Refresh spells list
        sp_row = self.sp_list.currentRow()
        self.sp_list.blockSignals(True)
        self.sp_list.clear()
        for sp in self.project.spells:
            tag = "Sov" if sp.kind == "sovereign_override" else sp.effect_mode
            self.sp_list.addItem(f"[{tag}] {sp.display_name} ({sp.id})")
        self.sp_list.blockSignals(False)

        # Refresh effects list
        ef_row = self.eff_list.currentRow()
        self.eff_list.blockSignals(True)
        self.eff_list.clear()
        for eff in self.project.effects:
            tag = "Proj" if eff.kind == "projectile" else "Ov"
            self.eff_list.addItem(f"[{tag}] {eff.display_name} ({eff.id})")
        self.eff_list.blockSignals(False)

        self._refresh_effect_combos()

        if self.project.spells:
            self.sp_list.setCurrentRow(max(0, min(sp_row, len(self.project.spells) - 1)))
            self._on_select_spell(self.sp_list.currentRow())
        if self.project.effects:
            self.eff_list.setCurrentRow(max(0, min(ef_row, len(self.project.effects) - 1)))
            self._on_select_effect(self.eff_list.currentRow())
        else:
            self.timeline.set_sprite(None)
            self.canvas.set_error_message("No Effect Sprites in project.\nClick '+ Overlay' or '+ Projectile'.")

    def _refresh_effect_combos(self) -> None:
        cur_ov = self.sp_ov_combo.currentText()
        cur_pr = self.sp_proj_combo.currentText()
        self.sp_ov_combo.blockSignals(True)
        self.sp_ov_combo.clear()
        self.sp_ov_combo.addItem("")
        for e in self.project.effects:
            if e.kind == "overlay":
                self.sp_ov_combo.addItem(e.name)
        self.sp_ov_combo.setCurrentText(cur_ov)
        self.sp_ov_combo.blockSignals(False)

        self.sp_proj_combo.blockSignals(True)
        self.sp_proj_combo.clear()
        self.sp_proj_combo.addItem("")
        for e in self.project.effects:
            if e.kind == "projectile":
                self.sp_proj_combo.addItem(e.name)
        self.sp_proj_combo.setCurrentText(cur_pr)
        self.sp_proj_combo.blockSignals(False)

    def _current_spell(self) -> SpellSpec | None:
        row = self.sp_list.currentRow()
        return self.project.spells[row] if 0 <= row < len(self.project.spells) else None

    def _current_effect(self) -> EffectSpec | None:
        row = self.eff_list.currentRow()
        return self.project.effects[row] if 0 <= row < len(self.project.effects) else None

    def _update_spell_visibility(self) -> None:
        kind = self.sp_kind_combo.currentText()
        mode = self.sp_mode_combo.currentText()
        is_sov = kind == "sovereign_override"
        self.sp_id_edit.setEnabled(not is_sov)
        self.sp_sov_combo.setEnabled(is_sov)
        self.sp_proj_combo.setEnabled(not is_sov)
        self.sp_radius_spin.setEnabled(mode == "aoe_damage")
        self.sp_buff_combo.setEnabled(mode == "buff")
        self.sp_summon_edit.setEnabled(mode == "summon")
        self.sp_summon_cnt.setEnabled(mode == "summon")
        self.sp_raw_grp.setVisible(mode == "raw_gpl")

    def _on_select_spell(self, row: int) -> None:
        sp = self._current_spell()
        if sp is None:
            return
        self._loading_sp = True
        self._refresh_effect_combos()
        self.sp_id_edit.setText(sp.id)
        self.sp_name_edit.setText(sp.name)
        self.sp_disp_edit.setText(sp.display_name)
        self.sp_kind_combo.setCurrentText(sp.kind)
        self.sp_sov_combo.setCurrentText(sp.sovereign_slot)
        self.sp_type_combo.setCurrentText(sp.spell_type)
        self.sp_sound_edit.setText(sp.sound)
        self.sp_mode_combo.setCurrentText(sp.effect_mode)
        self.sp_power_spin.setValue(sp.power)
        self.sp_radius_spin.setValue(sp.aoe_radius)
        self.sp_buff_combo.setCurrentText(sp.buff_stat)
        self.sp_summon_edit.setText(sp.summon_unit)
        self.sp_summon_cnt.setValue(sp.summon_count)
        self.sp_dur_spin.setValue(sp.effector_duration_ms)
        self.sp_cd_spin.setValue(sp.timeout_duration_ms)
        self.sp_lvl_spin.setValue(sp.character_level)
        self.sp_rank_spin.setValue(sp.spell_rank)
        self.sp_ov_combo.setCurrentText(sp.overlay_name)
        self.sp_proj_combo.setCurrentText(sp.projectile_name)
        self.sp_raw_edit.setPlainText(sp.raw_gpl_body)
        self._update_spell_visibility()
        self._loading_sp = False

    def _save_spell(self) -> None:
        if self._loading_sp:
            return
        sp = self._current_spell()
        if sp is None:
            return
        sp.id = self.sp_id_edit.text().strip()
        sp.name = self.sp_name_edit.text().strip()
        sp.display_name = self.sp_disp_edit.text().strip()
        sp.kind = self.sp_kind_combo.currentText()
        sp.sovereign_slot = self.sp_sov_combo.currentText().strip()
        sp.spell_type = self.sp_type_combo.currentText().strip()
        sp.sound = self.sp_sound_edit.text().strip()
        sp.effect_mode = self.sp_mode_combo.currentText()
        sp.power = self.sp_power_spin.value()
        sp.aoe_radius = self.sp_radius_spin.value()
        sp.buff_stat = self.sp_buff_combo.currentText()
        sp.summon_unit = self.sp_summon_edit.text().strip()
        sp.summon_count = self.sp_summon_cnt.value()
        sp.effector_duration_ms = self.sp_dur_spin.value()
        sp.timeout_duration_ms = self.sp_cd_spin.value()
        sp.character_level = self.sp_lvl_spin.value()
        sp.spell_rank = self.sp_rank_spin.value()
        sp.overlay_name = self.sp_ov_combo.currentText().strip()
        sp.projectile_name = self.sp_proj_combo.currentText().strip()
        sp.raw_gpl_body = self.sp_raw_edit.toPlainText()

        row = self.sp_list.currentRow()
        if 0 <= row < self.sp_list.count():
            tag = "Sov" if sp.kind == "sovereign_override" else sp.effect_mode
            self.sp_list.item(row).setText(f"[{tag}] {sp.display_name} ({sp.id})")

    def _add_spell(self, kind: str) -> None:
        idx = len(self.project.spells)
        ov_default = next((e.name for e in self.project.effects if e.kind == "overlay"), "")
        spec = SpellSpec(
            id=f"HS{idx:02d}",
            name=f"HoMM3_Spell_{idx}",
            display_name=f"Custom Spell {idx}",
            kind=kind,
            overlay_name=ov_default,
        )
        self.project.spells.append(spec)
        self.refresh_list()
        self.sp_list.setCurrentRow(len(self.project.spells) - 1)

    def _dup_spell(self) -> None:
        sp = self._current_spell()
        if sp is None:
            return
        idx = len(self.project.spells)
        dup = copy.deepcopy(sp)
        dup.id = f"HS{idx:02d}"
        dup.name = f"{sp.name}_{idx}"
        self.project.spells.append(dup)
        self.refresh_list()
        self.sp_list.setCurrentRow(len(self.project.spells) - 1)

    def _del_spell(self) -> None:
        row = self.sp_list.currentRow()
        if 0 <= row < len(self.project.spells):
            self.project.spells.pop(row)
            self.refresh_list()

    # ------------------------------------------------------------------
    # Effect handlers
    # ------------------------------------------------------------------
    def _on_select_effect(self, row: int) -> None:
        eff = self._current_effect()
        if eff is None:
            return
        self._loading_eff = True
        self.eff_id_edit.setText(eff.id)
        self.eff_name_edit.setText(eff.name)
        self.eff_disp_edit.setText(eff.display_name)
        self.eff_kind_combo.setCurrentText(eff.kind)
        self.eff_mode_combo.setCurrentText(eff.delivery_mode)
        self.eff_tpl_edit.setText(eff.template_effect_id)
        self.eff_img_edit.setText(eff.image_id)
        self.eff_anchor_combo.setCurrentText(eff.anchor_mode)
        self.eff_attach_spin.setValue(eff.attachment_point_id)
        self.eff_prio_spin.setValue(eff.stack_priority)
        self.eff_move_edit.setText(eff.movement_class)
        self.eff_sound_edit.setText(eff.default_sound)
        self.eff_art_kind.setCurrentText(eff.art.kind)
        self.eff_art_arch.setText(eff.art.archive)
        self.eff_art_entry.setText(eff.art.entry)
        self.eff_scale_spin.setValue(eff.art.scale if eff.art.scale > 0 else 1.0)
        self.eff_offx_spin.setValue(eff.art.offset_x)
        self.eff_offy_spin.setValue(eff.art.offset_y)
        self.eff_preset_combo.blockSignals(True)
        self.eff_preset_combo.setCurrentIndex(0)
        self.eff_preset_combo.blockSignals(False)
        self._loading_eff = False
        self._preview_effect(silent=True)

    def _on_effect_preset(self, idx: int) -> None:
        if self._loading_eff or idx <= 0:
            return
        data = self.eff_preset_combo.itemData(idx)
        if not data:
            return
        def_name, anchor, sc = data
        self.eff_art_kind.setCurrentText("homm3_def")
        self.eff_art_arch.setText("H3sprite.lod")
        self.eff_art_entry.setText(def_name)
        self.eff_anchor_combo.setCurrentText(anchor)
        self.eff_scale_spin.setValue(float(sc))

    def _save_effect(self) -> None:
        if self._loading_eff:
            return
        eff = self._current_effect()
        if eff is None:
            return
        eff.id = self.eff_id_edit.text().strip()
        eff.name = self.eff_name_edit.text().strip()
        eff.display_name = self.eff_disp_edit.text().strip()
        eff.kind = self.eff_kind_combo.currentText()
        eff.delivery_mode = self.eff_mode_combo.currentText()
        eff.template_effect_id = self.eff_tpl_edit.text().strip()
        eff.image_id = self.eff_img_edit.text().strip()
        eff.anchor_mode = self.eff_anchor_combo.currentText()
        eff.attachment_point_id = self.eff_attach_spin.value()
        eff.stack_priority = self.eff_prio_spin.value()
        eff.movement_class = self.eff_move_edit.text().strip()
        eff.default_sound = self.eff_sound_edit.text().strip()
        eff.art.kind = self.eff_art_kind.currentText()
        eff.art.archive = self.eff_art_arch.text().strip()
        eff.art.entry = self.eff_art_entry.text().strip()
        eff.art.scale = float(self.eff_scale_spin.value())
        eff.art.offset_x = self.eff_offx_spin.value()
        eff.art.offset_y = self.eff_offy_spin.value()

        row = self.eff_list.currentRow()
        if 0 <= row < self.eff_list.count():
            tag = "Proj" if eff.kind == "projectile" else "Ov"
            self.eff_list.item(row).setText(f"[{tag}] {eff.display_name} ({eff.id})")
        self._refresh_effect_combos()
        self._preview_timer.start()

    def _add_effect(self, kind: str) -> None:
        idx = len(self.project.effects)
        is_proj = kind == "projectile"
        spec = EffectSpec(
            id=f"HE{idx:02d}",
            name=f"HoMM3_Effect_{idx}",
            display_name=f"Custom {'Projectile' if is_proj else 'Overlay'} {idx}",
            kind=kind,
            template_effect_id="WPa2" if is_proj else "HRB1",
            image_id=f"HC{50 + idx:02d}",
            art=ArtSourceSpec(
                kind="homm3_def",
                archive="H3sprite.lod",
                entry="C07SPF0.def" if is_proj else "C04SPE0.def",
                scale=0.6,
                fill_selection_holes=False,
            ),
        )
        self.project.effects.append(spec)
        self.refresh_list()
        self.eff_list.setCurrentRow(len(self.project.effects) - 1)

    def _dup_effect(self) -> None:
        eff = self._current_effect()
        if eff is None:
            return
        idx = len(self.project.effects)
        dup = copy.deepcopy(eff)
        dup.id = f"HE{idx:02d}"
        dup.name = f"{eff.name}_{idx}"
        dup.image_id = f"HC{50 + idx:02d}"
        self.project.effects.append(dup)
        self.refresh_list()
        self.eff_list.setCurrentRow(len(self.project.effects) - 1)

    def _del_effect(self) -> None:
        row = self.eff_list.currentRow()
        if 0 <= row < len(self.project.effects):
            self.project.effects.pop(row)
            self.refresh_list()

    def _browse_eff_art(self) -> None:
        kind = self.eff_art_kind.currentText()
        if kind == "imported_sheet":
            self._import_eff_sheet()
            return
        if kind.startswith("imported_"):
            path, _ = QFileDialog.getOpenFileName(
                self, "Select Imported Art File", self.config.exports_dir, "Art (*.psd *.json *.png *.jpg *.jpeg *.webp)"
            )
            if path:
                self.eff_art_arch.setText(path)
        else:
            start = self.config.homm3_data_dir if kind == "homm3_def" else self.config.homm3_hd_data_dir
            path, _ = QFileDialog.getOpenFileName(self, "Select Archive", start, "Archives (*.lod *.pak *.cam)")
            if path:
                self.eff_art_arch.setText(path)

    def _import_eff_sheet(self) -> None:
        eff = self._current_effect()
        if eff is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Sprite Sheet Image (PNG/JPG) or JSON", self.config.exports_dir, IMAGE_OR_JSON_FILTER
        )
        if not path:
            return
        dlg = SpriteSheetImportDialog(initial_path=path, parent=self)
        if dlg.exec() == SpriteSheetImportDialog.DialogCode.Accepted and dlg.result_sprite is not None:
            out_dir = Path(self.config.exports_dir) / "custom_sheets" / eff.name
            json_path = export_sprite_sheet(dlg.result_sprite, out_dir, separate_passes=True)
            self.eff_art_kind.setCurrentText("imported_sheet")
            self.eff_art_arch.setText(str(json_path))
            self.eff_art_entry.setText("")
            self._preview_effect(silent=False)

    def _preview_effect(self, *, silent: bool = False) -> None:
        eff = self._current_effect()
        if eff is None:
            return
        pool = ArchivePool(self.config)
        try:
            bundle = convert_effect_to_bundle(eff, pool)
            cam_bytes = build_cam_bytes(merge_bundles([bundle]))
            cam = CamArchive(cam_bytes)
            spr = load_from_cam(cam, eff.image_id, self.set_names)
            self.timeline.set_sprite(spr)
        except Exception as exc:
            self.timeline.set_sprite(None)
            self.canvas.set_error_message(
                f"Preview unavailable:\n{exc}\n\n(Check File -> Local Paths & Settings or Art Source)"
            )
            if not silent:
                QMessageBox.critical(self, "Effect Preview Failed", str(exc))
        finally:
            pool.close()
