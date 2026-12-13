"""PySide6 Editor Panel for Custom Enemies, Bosses (and Heroes in M3)."""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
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
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...art.converters import ArchivePool, convert_unit_to_bundle
from ...art.exporters import export_sprite_sheet
from ...art.sprite_model import load_from_cam
from ...config import StudioConfig
from ...formats.cam import CamArchive, build_cam_bytes
from ...formats.imag import merge_bundles
from ...formats.setnames import load_set_names
from ...model.assets import (
    HERO_ARMORS,
    HERO_DECISION_TREES,
    HERO_PRIMARY_STATS,
    HERO_WEAPONS,
    ArtSourceSpec,
    UnitSpec,
)
from ...model.project import QuestProject
from ..dialogs.sheet_import_dialog import IMAGE_OR_JSON_FILTER, SpriteSheetImportDialog
from ..widgets.sprite_canvas import SpriteCanvas
from ..widgets.timeline_bar import TimelineBar
from .buildings_panel import ART_KINDS


class UnitsPanel(QWidget):
    """Author custom Enemies and Bosses using HoMM3 map-hero sprites or custom 8-dir imports."""

    def __init__(self, project: QuestProject, config: StudioConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.config = config
        self.set_names = load_set_names(config.data_dir)
        self._loading = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(lambda: self._preview_current(silent=True))
        self._build_ui()
        self.refresh_list()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split)

        # ---- Left: Unit List ----
        left = QWidget()
        left.setMaximumWidth(240)
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Project Enemies, Bosses & Heroes:"))
        self.list_w = QListWidget()
        self.list_w.currentRowChanged.connect(self._on_select)
        ll.addWidget(self.list_w, stretch=1)

        r1 = QHBoxLayout()
        b_add_m = QPushButton("+ Monster")
        b_add_m.clicked.connect(lambda: self._add_unit("monster"))
        b_add_b = QPushButton("+ Boss")
        b_add_b.clicked.connect(lambda: self._add_unit("boss"))
        b_add_h = QPushButton("+ Hero")
        b_add_h.clicked.connect(lambda: self._add_unit("hero"))
        r1.addWidget(b_add_m)
        r1.addWidget(b_add_b)
        r1.addWidget(b_add_h)
        ll.addLayout(r1)

        r2 = QHBoxLayout()
        b_dup = QPushButton("Duplicate")
        b_dup.clicked.connect(self._duplicate_current)
        b_del = QPushButton("Delete")
        b_del.clicked.connect(self._delete_current)
        r2.addWidget(b_dup)
        r2.addWidget(b_del)
        ll.addLayout(r2)
        split.addWidget(left)

        # ---- Center: Form ----
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        fl = QVBoxLayout(host)

        id_grp = QGroupBox("Unit Identity")
        idf = QFormLayout(id_grp)
        self.id_edit = QLineEdit(); self.id_edit.setMaxLength(4)
        self.name_edit = QLineEdit()
        self.disp_edit = QLineEdit()
        self.kind_combo = QComboBox(); self.kind_combo.addItems(["monster", "boss", "hero"])
        self.img_edit = QLineEdit(); self.img_edit.setMaxLength(4)
        idf.addRow("4-Char Unit ID:", self.id_edit)
        idf.addRow("GPL/XML Name:", self.name_edit)
        idf.addRow("Display Name:", self.disp_edit)
        idf.addRow("Kind:", self.kind_combo)
        idf.addRow("4-Char Image ID:", self.img_edit)
        fl.addWidget(id_grp)

        art_grp = QGroupBox("Art Source (HoMM3 Map Hero AH00_..AH17_ or Custom Sheet)")
        af = QFormLayout(art_grp)
        self.art_kind_combo = QComboBox(); self.art_kind_combo.addItems(ART_KINDS)
        arch_row = QHBoxLayout()
        self.art_arch_edit = QLineEdit()
        b_browse = QPushButton("Browse...")
        b_browse.clicked.connect(self._browse_art)
        b_imp_sheet = QPushButton("Import Sheet (PNG/JPG)...")
        b_imp_sheet.setToolTip("Replace or import a PNG/JPG sprite sheet (e.g. Gemini_Generated_Sheet + AH17_sheet.json)")
        b_imp_sheet.clicked.connect(self._import_custom_sheet)
        arch_row.addWidget(self.art_arch_edit, stretch=1)
        arch_row.addWidget(b_browse)
        arch_row.addWidget(b_imp_sheet)
        self.art_entry_edit = QLineEdit()
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.1, 4.0); self.scale_spin.setSingleStep(0.05)
        af.addRow("Source Kind:", self.art_kind_combo)
        af.addRow("Archive / Path:", arch_row)
        af.addRow("Entry (.def / IMAG):", self.art_entry_edit)
        af.addRow("Scale:", self.scale_spin)
        fl.addWidget(art_grp)

        st_grp = QGroupBox("Combat Stats, AI && Boss Triggers")
        sf = QFormLayout(st_grp)
        self.hp_spin = QSpinBox(); self.hp_spin.setRange(5, 50000)
        self.spd_spin = QSpinBox(); self.spd_spin.setRange(1, 10)
        self.atk_spin = QSpinBox(); self.atk_spin.setRange(1, 200)
        self.par_spin = QSpinBox(); self.par_spin.setRange(0, 200)
        self.ddg_spin = QSpinBox(); self.ddg_spin.setRange(0, 200)
        self.mres_spin = QSpinBox(); self.mres_spin.setRange(0, 100)
        self.wdmg_spin = QSpinBox(); self.wdmg_spin.setRange(1, 500)
        self.admg_spin = QSpinBox(); self.admg_spin.setRange(0, 200)
        self.gold_spin = QSpinBox(); self.gold_spin.setRange(0, 50000)
        self.xp_spin = QSpinBox(); self.xp_spin.setRange(0, 50000)
        self.ai_combo = QComboBox(); self.ai_combo.addItems(["Raider", "Wandering"])
        self.rcrit_chk = QCheckBox("Resist Critical Hits")
        self.rev_chk = QCheckBox("Reveal Area on Birth (Boss)")
        self.beacon_chk = QCheckBox("Minimap Beacon")
        self.win_chk = QCheckBox("Declare Quest Victory on Death (Boss)")
        self.place_spin = QSpinBox(); self.place_spin.setRange(0, 30)
        self.help_edit = QLineEdit()

        sf.addRow("MaxHP / Speed:", self._pair(self.hp_spin, self.spd_spin))
        sf.addRow("Attack / Parry / Dodge:", self._triple(self.atk_spin, self.par_spin, self.ddg_spin))
        sf.addRow("Weapon Dmg / Armor / MagRes:", self._triple(self.wdmg_spin, self.admg_spin, self.mres_spin))
        sf.addRow("Gold Drop / Experience:", self._pair(self.gold_spin, self.xp_spin))
        sf.addRow("AI Script:", self.ai_combo)
        sf.addRow("Quest Spawn Count:", self.place_spin)
        sf.addRow("", self.rcrit_chk)
        sf.addRow("", self.rev_chk)
        sf.addRow("", self.beacon_chk)
        sf.addRow("", self.win_chk)
        sf.addRow("Help Tooltip:", self.help_edit)
        fl.addWidget(st_grp)

        self.hero_grp = QGroupBox("Recruitable Hero Stats, Gear && AI")
        hf = QFormLayout(self.hero_grp)
        self.cost_spin = QSpinBox(); self.cost_spin.setRange(0, 50000)
        self.pstat_combo = QComboBox(); self.pstat_combo.addItems(list(HERO_PRIMARY_STATS.keys()))
        self.vit_spin = QSpinBox(); self.vit_spin.setRange(1, 200)
        self.artf_spin = QSpinBox(); self.artf_spin.setRange(1, 200)
        self.will_spin = QSpinBox(); self.will_spin.setRange(1, 200)
        self.str_spin = QSpinBox(); self.str_spin.setRange(1, 200)
        self.int_spin = QSpinBox(); self.int_spin.setRange(1, 200)
        self.weapon_combo = QComboBox(); self.weapon_combo.addItems(list(HERO_WEAPONS))
        self.armor_combo = QComboBox(); self.armor_combo.addItems(list(HERO_ARMORS))
        self.namegen_edit = QLineEdit()
        self.tree_combo = QComboBox(); self.tree_combo.setEditable(True); self.tree_combo.addItems(list(HERO_DECISION_TREES))
        self.greed_spin = QSpinBox(); self.greed_spin.setRange(0, 100)
        self.loyalty_spin = QSpinBox(); self.loyalty_spin.setRange(0, 100)
        self.retreat_spin = QSpinBox(); self.retreat_spin.setRange(0, 95)
        self.upgw_spin = QSpinBox(); self.upgw_spin.setRange(0, 100)
        self.upga_spin = QSpinBox(); self.upga_spin.setRange(0, 100)
        hf.addRow("Hire Cost / Primary Stat:", self._pair(self.cost_spin, self.pstat_combo))
        hf.addRow("Vitality / Artifice / WillPower:", self._triple(self.vit_spin, self.artf_spin, self.will_spin))
        hf.addRow("Strength / Intelligence:", self._pair(self.str_spin, self.int_spin))
        hf.addRow("Weapon / Armor:", self._pair(self.weapon_combo, self.armor_combo))
        hf.addRow("NameGen / Decision Tree:", self._pair(self.namegen_edit, self.tree_combo))
        hf.addRow("Greed / Loyalty / Retreat %:", self._triple(self.greed_spin, self.loyalty_spin, self.retreat_spin))
        hf.addRow("Upgrade Weapon % / Armor %:", self._pair(self.upgw_spin, self.upga_spin))
        fl.addWidget(self.hero_grp)

        for w in (self.id_edit, self.name_edit, self.disp_edit, self.img_edit, self.art_arch_edit, self.art_entry_edit, self.help_edit, self.namegen_edit):
            w.textChanged.connect(self._save_current)
        for w in (self.kind_combo, self.art_kind_combo, self.ai_combo, self.pstat_combo, self.weapon_combo, self.armor_combo, self.tree_combo):
            w.currentIndexChanged.connect(self._save_current)
        self.tree_combo.currentTextChanged.connect(self._save_current)
        self.kind_combo.currentTextChanged.connect(self._update_kind_visibility)
        for w in (
            self.scale_spin, self.hp_spin, self.spd_spin, self.atk_spin, self.par_spin,
            self.ddg_spin, self.mres_spin, self.wdmg_spin, self.admg_spin, self.gold_spin,
            self.xp_spin, self.place_spin, self.cost_spin, self.vit_spin, self.artf_spin,
            self.will_spin, self.str_spin, self.int_spin, self.greed_spin, self.loyalty_spin,
            self.retreat_spin, self.upgw_spin, self.upga_spin,
        ):
            w.valueChanged.connect(self._save_current)
        for w in (self.rcrit_chk, self.rev_chk, self.beacon_chk, self.win_chk):
            w.toggled.connect(self._save_current)

        fl.addStretch()
        scroll.setWidget(host)
        split.addWidget(scroll)

        # ---- Right: Preview ----
        right = QWidget()
        rl = QVBoxLayout(right)
        b_prev = QPushButton("Convert && Refresh 8-Dir Majesty .cam Preview")
        b_prev.clicked.connect(lambda: self._preview_current(silent=False))
        rl.addWidget(b_prev)
        self.canvas = SpriteCanvas()
        self.canvas.interactive_edit = False
        rl.addWidget(self.canvas, stretch=1)
        self.timeline = TimelineBar()
        self.timeline.turntable_chk.setChecked(True)
        self.timeline.frame_changed.connect(self.canvas.set_frame)
        rl.addWidget(self.timeline)
        split.addWidget(right)
        split.setSizes([210, 440, 450])

    @staticmethod
    def _pair(a: QWidget, b: QWidget) -> QWidget:
        w = QWidget()
        l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(a); l.addWidget(b)
        return w

    @staticmethod
    def _triple(a: QWidget, b: QWidget, c: QWidget) -> QWidget:
        w = QWidget()
        l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(a); l.addWidget(b); l.addWidget(c)
        return w

    def set_project(self, project: QuestProject) -> None:
        self.project = project
        self.refresh_list()

    @staticmethod
    def _unit_tag(kind: str) -> str:
        if kind == "boss":
            return "Boss"
        if kind == "hero":
            return "Hero"
        return "Mob"

    def _update_kind_visibility(self, kind: str) -> None:
        is_hero = kind == "hero"
        self.hero_grp.setVisible(is_hero)
        for w in (self.ai_combo, self.rcrit_chk, self.rev_chk, self.win_chk):
            w.setEnabled(not is_hero)

    def refresh_list(self) -> None:
        cur = self.list_w.currentRow()
        self.list_w.blockSignals(True)
        self.list_w.clear()
        for u in self.project.units:
            self.list_w.addItem(f"[{self._unit_tag(u.kind)}] {u.display_name} ({u.id})")
        self.list_w.blockSignals(False)
        if self.project.units:
            self.list_w.setCurrentRow(max(0, min(cur, len(self.project.units) - 1)))
            self._on_select(self.list_w.currentRow())

    def _current(self) -> UnitSpec | None:
        row = self.list_w.currentRow()
        if 0 <= row < len(self.project.units):
            return self.project.units[row]
        return None

    def _on_select(self, row: int) -> None:
        u = self._current()
        if u is None:
            return
        self._loading = True
        self.id_edit.setText(u.id)
        self.name_edit.setText(u.name)
        self.disp_edit.setText(u.display_name)
        self.kind_combo.setCurrentText(u.kind)
        self.img_edit.setText(u.image_id)
        self.art_kind_combo.setCurrentText(u.art.kind)
        self.art_arch_edit.setText(u.art.archive)
        self.art_entry_edit.setText(u.art.entry)
        self.scale_spin.setValue(u.art.scale if u.art.scale > 0 else 1.10)
        self.hp_spin.setValue(u.max_hp)
        self.spd_spin.setValue(u.speed)
        self.atk_spin.setValue(u.attack)
        self.par_spin.setValue(u.parry)
        self.ddg_spin.setValue(u.dodge)
        self.mres_spin.setValue(u.magic_resistance)
        self.wdmg_spin.setValue(u.weapon_damage)
        self.admg_spin.setValue(u.armor_damage)
        self.gold_spin.setValue(u.gold_drop)
        self.xp_spin.setValue(u.experience)
        self.ai_combo.setCurrentText(u.ai_script)
        self.place_spin.setValue(u.place_count)
        self.rcrit_chk.setChecked(u.resist_critical)
        self.rev_chk.setChecked(u.reveal_on_birth)
        self.beacon_chk.setChecked(u.minimap_beacon)
        self.win_chk.setChecked(u.victory_on_death)
        self.help_edit.setText(u.help_text)
        self.cost_spin.setValue(u.cost)
        self.pstat_combo.setCurrentText(u.primary_stat)
        self.vit_spin.setValue(u.vitality)
        self.artf_spin.setValue(u.artifice)
        self.will_spin.setValue(u.willpower)
        self.str_spin.setValue(u.strength)
        self.int_spin.setValue(u.intelligence)
        self.weapon_combo.setCurrentText(u.allowed_weapon)
        self.armor_combo.setCurrentText(u.allowed_armor)
        self.namegen_edit.setText(u.name_gen_type)
        self.tree_combo.setCurrentText(u.hero_decision_tree)
        self.greed_spin.setValue(u.greed)
        self.loyalty_spin.setValue(u.loyalty)
        self.retreat_spin.setValue(u.hp_retreat_pct)
        self.upgw_spin.setValue(u.upgrade_weapon_chance)
        self.upga_spin.setValue(u.upgrade_armor_chance)
        self._update_kind_visibility(u.kind)
        self._loading = False
        self._preview_current(silent=True)

    def _save_current(self) -> None:
        if self._loading:
            return
        u = self._current()
        if u is None:
            return
        u.id = self.id_edit.text().strip()
        u.name = self.name_edit.text().strip()
        u.display_name = self.disp_edit.text().strip()
        u.kind = self.kind_combo.currentText()
        u.image_id = self.img_edit.text().strip()
        u.art.kind = self.art_kind_combo.currentText()
        u.art.archive = self.art_arch_edit.text().strip()
        u.art.entry = self.art_entry_edit.text().strip()
        u.art.scale = float(self.scale_spin.value())
        u.max_hp = self.hp_spin.value()
        u.speed = self.spd_spin.value()
        u.attack = self.atk_spin.value()
        u.parry = self.par_spin.value()
        u.dodge = self.ddg_spin.value()
        u.magic_resistance = self.mres_spin.value()
        u.weapon_damage = self.wdmg_spin.value()
        u.armor_damage = self.admg_spin.value()
        u.gold_drop = self.gold_spin.value()
        u.experience = self.xp_spin.value()
        u.ai_script = self.ai_combo.currentText()
        u.place_count = self.place_spin.value()
        u.resist_critical = self.rcrit_chk.isChecked()
        u.reveal_on_birth = self.rev_chk.isChecked()
        u.minimap_beacon = self.beacon_chk.isChecked()
        u.victory_on_death = self.win_chk.isChecked()
        u.help_text = self.help_edit.text()
        u.cost = self.cost_spin.value()
        u.primary_stat = self.pstat_combo.currentText()
        u.vitality = self.vit_spin.value()
        u.artifice = self.artf_spin.value()
        u.willpower = self.will_spin.value()
        u.strength = self.str_spin.value()
        u.intelligence = self.int_spin.value()
        u.allowed_weapon = self.weapon_combo.currentText()
        u.allowed_armor = self.armor_combo.currentText()
        u.name_gen_type = self.namegen_edit.text().strip() or "NM15"
        u.hero_decision_tree = self.tree_combo.currentText().strip() or "warrior_tree"
        u.greed = self.greed_spin.value()
        u.loyalty = self.loyalty_spin.value()
        u.hp_retreat_pct = self.retreat_spin.value()
        u.upgrade_weapon_chance = self.upgw_spin.value()
        u.upgrade_armor_chance = self.upga_spin.value()

        row = self.list_w.currentRow()
        self.list_w.item(row).setText(f"[{self._unit_tag(u.kind)}] {u.display_name} ({u.id})")
        self._preview_timer.start()

    def _add_unit(self, kind: str) -> None:
        idx = len(self.project.units)
        is_boss = kind == "boss"
        is_hero = kind == "hero"
        spec = UnitSpec(
            id=f"BH{10 + idx:02d}" if is_hero else f"BK{idx:02d}",
            name=(
                f"HoMM3_Hero_{idx}"
                if is_hero
                else (f"HoMM3_Boss_{idx}" if is_boss else f"HoMM3_Monster_{idx}")
            ),
            display_name=(
                f"Custom Hero {idx}"
                if is_hero
                else (f"Custom Boss {idx}" if is_boss else f"Custom Monster {idx}")
            ),
            kind=kind,
            template_unit_id="AVL1" if is_hero else "BVP1",
            image_id=f"HC{20 + idx:02d}" if is_hero else f"HU{idx:02d}",
            art=ArtSourceSpec(
                kind="homm3_def",
                archive="H3sprite.lod",
                entry="AH00_.def" if is_hero else "AH10_.def",
                scale=1.25 if is_boss else 1.10,
                fill_selection_holes=False,
            ),
            max_hp=24 if is_hero else (450 if is_boss else 110),
            resist_critical=is_boss,
            reveal_on_birth=is_boss,
            minimap_beacon=is_boss,
            place_count=1 if is_boss else 0,
        )
        self.project.units.append(spec)
        self.refresh_list()
        self.list_w.setCurrentRow(len(self.project.units) - 1)

    def _duplicate_current(self) -> None:
        u = self._current()
        if u is None:
            return
        idx = len(self.project.units)
        dup = copy.deepcopy(u)
        dup.id = f"BK{idx:02d}"
        dup.name = f"{u.name}_{idx}"
        dup.image_id = f"HU{idx:02d}"
        self.project.units.append(dup)
        self.refresh_list()
        self.list_w.setCurrentRow(len(self.project.units) - 1)

    def _delete_current(self) -> None:
        row = self.list_w.currentRow()
        if 0 <= row < len(self.project.units):
            self.project.units.pop(row)
            self.refresh_list()

    def _browse_art(self) -> None:
        kind = self.art_kind_combo.currentText()
        if kind == "imported_sheet":
            self._import_custom_sheet()
            return
        if kind.startswith("imported_"):
            path, _ = QFileDialog.getOpenFileName(
                self, "Select Imported Art File", self.config.exports_dir, "Art (*.psd *.json *.png *.jpg *.jpeg *.webp)"
            )
            if path:
                self.art_arch_edit.setText(path)
        else:
            start = self.config.homm3_data_dir if kind == "homm3_def" else self.config.homm3_hd_data_dir
            path, _ = QFileDialog.getOpenFileName(self, "Select Archive", start, "Archives (*.lod *.pak *.cam)")
            if path:
                self.art_arch_edit.setText(path)

    def _import_custom_sheet(self) -> None:
        u = self._current()
        if u is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Sprite Sheet Image (e.g. Gemini_Generated_Sheet.png) or JSON",
            self.config.exports_dir,
            IMAGE_OR_JSON_FILTER,
        )
        if not path:
            return
        dlg = SpriteSheetImportDialog(initial_path=path, parent=self)
        if dlg.exec() == SpriteSheetImportDialog.DialogCode.Accepted and dlg.result_sprite is not None:
            out_dir = Path(self.config.exports_dir) / "custom_sheets" / u.name
            json_path = export_sprite_sheet(dlg.result_sprite, out_dir, separate_passes=True)
            self.art_kind_combo.setCurrentText("imported_sheet")
            self.art_arch_edit.setText(str(json_path))
            self.art_entry_edit.setText("")
            self._preview_current(silent=False)

    def _preview_current(self, *, silent: bool = False) -> None:
        u = self._current()
        if u is None:
            return
        pool = ArchivePool(self.config)
        try:
            bundle = convert_unit_to_bundle(u, pool)
            cam_bytes = build_cam_bytes(merge_bundles([bundle]))
            cam = CamArchive(cam_bytes)
            spr = load_from_cam(cam, u.image_id, self.set_names)
            self.timeline.set_sprite(spr)
        except Exception as exc:
            self.timeline.set_sprite(None)
            self.canvas.set_error_message(
                f"Preview unavailable:\n{exc}\n\n(Check File -> Local Paths & Settings or Art Source path)"
            )
            if not silent:
                QMessageBox.critical(self, "Conversion Preview Failed", str(exc))
        finally:
            pool.close()
