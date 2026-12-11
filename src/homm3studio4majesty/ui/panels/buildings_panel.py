"""PySide6 Editor Panel for Custom Buildable Buildings, Guilds, and Monster Lairs."""

from __future__ import annotations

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

from ...art.converters import ArchivePool, convert_building_to_bundle
from ...art.exporters import export_sprite_sheet
from ...art.sprite_model import load_from_cam
from ...config import StudioConfig
from ...formats.cam import CamArchive, build_cam_bytes
from ...formats.imag import merge_bundles
from ...formats.setnames import load_set_names
from ...model.assets import ArtSourceSpec, BuildingSpec
from ...model.project import QuestProject
from ..dialogs.sheet_import_dialog import IMAGE_OR_JSON_FILTER, SpriteSheetImportDialog
from ..widgets.sprite_canvas import SpriteCanvas
from ..widgets.timeline_bar import TimelineBar

ART_KINDS = [
    "homm3_def",
    "homm3_pak",
    "majesty_cam",
    "imported_psd",
    "imported_png_seq",
    "imported_sheet",
]


class BuildingsPanel(QWidget):
    """Author custom buildable player buildings and monster lairs with live Majesty `.cam` preview."""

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

        # ---- Left: Building List ----
        left = QWidget()
        left.setMaximumWidth(240)
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Project Buildings & Lairs:"))
        self.list_w = QListWidget()
        self.list_w.currentRowChanged.connect(self._on_select)
        ll.addWidget(self.list_w, stretch=1)

        btn_row1 = QHBoxLayout()
        b_add_lair = QPushButton("+ Lair")
        b_add_lair.clicked.connect(lambda: self._add_building("lair"))
        b_add_bldg = QPushButton("+ Building")
        b_add_bldg.clicked.connect(lambda: self._add_building("player_building"))
        b_add_guild = QPushButton("+ Guild")
        b_add_guild.clicked.connect(lambda: self._add_building("guild"))
        btn_row1.addWidget(b_add_lair)
        btn_row1.addWidget(b_add_bldg)
        btn_row1.addWidget(b_add_guild)
        ll.addLayout(btn_row1)

        btn_row2 = QHBoxLayout()
        b_dup = QPushButton("Duplicate")
        b_dup.clicked.connect(self._duplicate_current)
        b_del = QPushButton("Delete")
        b_del.clicked.connect(self._delete_current)
        btn_row2.addWidget(b_dup)
        btn_row2.addWidget(b_del)
        ll.addLayout(btn_row2)
        split.addWidget(left)

        # ---- Center: Scrollable Property Form ----
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form_host = QWidget()
        fl = QVBoxLayout(form_host)

        # Identity & Delivery
        id_grp = QGroupBox("Identity && Delivery Mode")
        idf = QFormLayout(id_grp)
        self.id_edit = QLineEdit()
        self.id_edit.setMaxLength(4)
        self.name_edit = QLineEdit()
        self.disp_edit = QLineEdit()
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(["lair", "player_building", "guild"])
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["additive", "slot_override"])
        self.tpl_edit = QLineEdit()
        self.tpl_edit.setToolTip("Majesty template building ID (e.g. BBB3 Ancient Castle, ABG1 Library, ABV1 Warriors Guild)")
        self.img_edit = QLineEdit()
        self.img_edit.setMaxLength(4)
        idf.addRow("4-Char Unit ID:", self.id_edit)
        idf.addRow("GPL/XML Name:", self.name_edit)
        idf.addRow("Display Name:", self.disp_edit)
        idf.addRow("Kind:", self.kind_combo)
        idf.addRow("Delivery Mode:", self.mode_combo)
        idf.addRow("Majesty Template ID:", self.tpl_edit)
        idf.addRow("4-Char Image ID:", self.img_edit)
        fl.addWidget(id_grp)

        # Art Source
        art_grp = QGroupBox("Art Source && Fitting")
        af = QFormLayout(art_grp)
        self.art_kind_combo = QComboBox()
        self.art_kind_combo.addItems(ART_KINDS)
        arch_row = QHBoxLayout()
        self.art_arch_edit = QLineEdit()
        b_browse = QPushButton("Browse...")
        b_browse.clicked.connect(self._browse_art)
        b_imp_sheet = QPushButton("Import Sheet (PNG/JPG)...")
        b_imp_sheet.setToolTip("Replace or import any PNG/JPG sprite sheet (e.g. AI/Photoshop edited sheet)")
        b_imp_sheet.clicked.connect(self._import_custom_sheet)
        arch_row.addWidget(self.art_arch_edit, stretch=1)
        arch_row.addWidget(b_browse)
        arch_row.addWidget(b_imp_sheet)
        self.art_entry_edit = QLineEdit()
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.0, 8.0)
        self.scale_spin.setSingleStep(0.1)
        self.scale_spin.setSpecialValueText("0.0 (Auto-Fit Footprint)")
        self.offx_spin = QSpinBox()
        self.offx_spin.setRange(-200, 200)
        self.offy_spin = QSpinBox()
        self.offy_spin.setRange(-200, 200)
        self.holes_chk = QCheckBox("Fill HoMM3 index-5 flag holes")
        af.addRow("Source Kind:", self.art_kind_combo)
        af.addRow("Archive / File Path:", arch_row)
        af.addRow("Entry (.def / IMAG):", self.art_entry_edit)
        af.addRow("Scale:", self.scale_spin)
        af.addRow("Offset X / Y:", self._pair(self.offx_spin, self.offy_spin))
        af.addRow("", self.holes_chk)
        fl.addWidget(art_grp)

        # Stats & Spawns
        st_grp = QGroupBox("Stats, Lair Spawns && Quest Placement")
        sf = QFormLayout(st_grp)
        self.cost_spin = QSpinBox(); self.cost_spin.setRange(0, 50000)
        self.hp_spin = QSpinBox(); self.hp_spin.setRange(10, 50000)
        self.bounty_spin = QSpinBox(); self.bounty_spin.setRange(0, 50000)
        self.income_spin = QSpinBox(); self.income_spin.setRange(0, 5000)
        self.spawns_edit = QLineEdit()
        self.spawns_edit.setPlaceholderText("Comma-separated monster names, e.g. HoMM3_Overlord, Minotaur")
        self.spec_spawn_edit = QLineEdit()
        self.rate_spin = QSpinBox(); self.rate_spin.setRange(1000, 300000); self.rate_spin.setSingleStep(1000)
        self.diff_spin = QSpinBox(); self.diff_spin.setRange(1, 20)
        self.place_cnt_spin = QSpinBox(); self.place_cnt_spin.setRange(0, 20)
        self.min_d_spin = QSpinBox(); self.min_d_spin.setRange(100, 5000)
        self.max_d_spin = QSpinBox(); self.max_d_spin.setRange(200, 8000)
        self.beacon_chk = QCheckBox("Show minimap event beacon on placement")
        self.help_edit = QLineEdit()

        sf.addRow("Build Cost / MaxHP:", self._pair(self.cost_spin, self.hp_spin))
        sf.addRow("Gold Bounty / Income:", self._pair(self.bounty_spin, self.income_spin))
        sf.addRow("Lair Spawn Types:", self.spawns_edit)
        sf.addRow("On-Destroy Spawn:", self.spec_spawn_edit)
        sf.addRow("Spawn Rate (ms) / Diff:", self._pair(self.rate_spin, self.diff_spin))
        sf.addRow("Place Count:", self.place_cnt_spin)
        sf.addRow("Dist Min / Max:", self._pair(self.min_d_spin, self.max_d_spin))
        sf.addRow("", self.beacon_chk)
        sf.addRow("Help Tooltip:", self.help_edit)
        fl.addWidget(st_grp)

        # Guild Recruitment
        self.guild_grp = QGroupBox("Guild Recruitment")
        gf = QFormLayout(self.guild_grp)
        self.guild_mode_combo = QComboBox()
        self.guild_mode_combo.addItems(["slot_override", "embassy_auto"])
        self.guild_mode_combo.setToolTip(
            "slot_override: native hire button (requires Template DialogID). "
            "embassy_auto: additive guild that periodically auto-recruits its hero."
        )
        self.produces_edit = QLineEdit()
        self.produces_edit.setPlaceholderText("Hero GPL Name, e.g. HoMM3_Crusader")
        self.max_members_spin = QSpinBox()
        self.max_members_spin.setRange(1, 20)
        self.recruit_interval_spin = QSpinBox()
        self.recruit_interval_spin.setRange(2000, 300000)
        self.recruit_interval_spin.setSingleStep(1000)
        gf.addRow("Recruitment Mode:", self.guild_mode_combo)
        gf.addRow("Produces Hero(es):", self.produces_edit)
        gf.addRow("Max Guild Members:", self.max_members_spin)
        gf.addRow("Auto-Recruit Interval (ms):", self.recruit_interval_spin)
        fl.addWidget(self.guild_grp)

        # Connect auto-save
        for w in (
            self.id_edit, self.name_edit, self.disp_edit, self.tpl_edit, self.img_edit,
            self.art_arch_edit, self.art_entry_edit, self.spawns_edit, self.spec_spawn_edit,
            self.help_edit, self.produces_edit,
        ):
            w.textChanged.connect(self._save_current)
        for w in (self.kind_combo, self.mode_combo, self.art_kind_combo, self.guild_mode_combo):
            w.currentIndexChanged.connect(self._save_current)
        self.kind_combo.currentTextChanged.connect(self._update_kind_visibility)
        for w in (
            self.scale_spin, self.offx_spin, self.offy_spin, self.cost_spin, self.hp_spin,
            self.bounty_spin, self.income_spin, self.rate_spin, self.diff_spin,
            self.place_cnt_spin, self.min_d_spin, self.max_d_spin,
            self.max_members_spin, self.recruit_interval_spin,
        ):
            w.valueChanged.connect(self._save_current)
        for w in (self.holes_chk, self.beacon_chk):
            w.toggled.connect(self._save_current)

        fl.addStretch()
        scroll.setWidget(form_host)
        split.addWidget(scroll)

        # ---- Right: Live Converted Majesty Preview ----
        right = QWidget()
        rl = QVBoxLayout(right)
        b_prev = QPushButton("Convert && Refresh Majesty .cam Preview")
        b_prev.clicked.connect(lambda: self._preview_current(silent=False))
        rl.addWidget(b_prev)
        self.canvas = SpriteCanvas()
        self.canvas.interactive_edit = False
        rl.addWidget(self.canvas, stretch=1)
        self.timeline = TimelineBar()
        self.timeline.frame_changed.connect(self.canvas.set_frame)
        rl.addWidget(self.timeline)
        split.addWidget(right)
        split.setSizes([210, 440, 450])

    @staticmethod
    def _pair(a: QWidget, b: QWidget) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(a)
        lay.addWidget(b)
        return w

    def set_project(self, project: QuestProject) -> None:
        self.project = project
        self.refresh_list()

    def refresh_list(self) -> None:
        cur = self.list_w.currentRow()
        self.list_w.blockSignals(True)
        self.list_w.clear()
        for b in self.project.buildings:
            tag = "Lair" if b.kind == "lair" else ("Guild" if b.kind == "guild" else "Bldg")
            self.list_w.addItem(f"[{tag}] {b.display_name} ({b.id})")
        self.list_w.blockSignals(False)
        if self.project.buildings:
            self.list_w.setCurrentRow(max(0, min(cur, len(self.project.buildings) - 1)))
            self._on_select(self.list_w.currentRow())

    def _current(self) -> BuildingSpec | None:
        row = self.list_w.currentRow()
        if 0 <= row < len(self.project.buildings):
            return self.project.buildings[row]
        return None

    def _update_kind_visibility(self, kind: str) -> None:
        self.guild_grp.setVisible(kind == "guild")

    def _on_select(self, row: int) -> None:
        b = self._current()
        if b is None:
            return
        self._loading = True
        self.id_edit.setText(b.id)
        self.name_edit.setText(b.name)
        self.disp_edit.setText(b.display_name)
        self.kind_combo.setCurrentText(b.kind)
        self.mode_combo.setCurrentText(b.delivery_mode)
        self.tpl_edit.setText(b.template_building_id)
        self.img_edit.setText(b.image_id)
        self.art_kind_combo.setCurrentText(b.art.kind)
        self.art_arch_edit.setText(b.art.archive)
        self.art_entry_edit.setText(b.art.entry)
        self.scale_spin.setValue(b.art.scale)
        self.offx_spin.setValue(b.art.offset_x)
        self.offy_spin.setValue(b.art.offset_y)
        self.holes_chk.setChecked(b.art.fill_selection_holes)
        self.cost_spin.setValue(b.cost)
        self.hp_spin.setValue(b.max_hp)
        self.bounty_spin.setValue(b.gold_bounty)
        self.income_spin.setValue(b.income_amount)
        self.spawns_edit.setText(", ".join(b.spawn_types))
        self.spec_spawn_edit.setText(b.special_spawn_type)
        self.rate_spin.setValue(b.base_spawn_rate)
        self.diff_spin.setValue(b.difficulty)
        self.place_cnt_spin.setValue(b.place_count)
        self.min_d_spin.setValue(b.min_dist)
        self.max_d_spin.setValue(b.max_dist)
        self.beacon_chk.setChecked(b.minimap_beacon)
        self.help_edit.setText(b.help_text)
        self.guild_mode_combo.setCurrentText(b.guild_recruit_mode)
        self.produces_edit.setText(", ".join(b.produces))
        self.max_members_spin.setValue(b.max_guild_members)
        self.recruit_interval_spin.setValue(b.auto_recruit_interval_ms)
        self._update_kind_visibility(b.kind)
        self._loading = False
        self._preview_current(silent=True)

    def _save_current(self) -> None:
        if self._loading:
            return
        b = self._current()
        if b is None:
            return
        b.id = self.id_edit.text().strip()
        b.name = self.name_edit.text().strip()
        b.display_name = self.disp_edit.text().strip()
        b.kind = self.kind_combo.currentText()
        b.delivery_mode = self.mode_combo.currentText()
        b.template_building_id = self.tpl_edit.text().strip()
        b.image_id = self.img_edit.text().strip()
        b.art.kind = self.art_kind_combo.currentText()
        b.art.archive = self.art_arch_edit.text().strip()
        b.art.entry = self.art_entry_edit.text().strip()
        b.art.scale = float(self.scale_spin.value())
        b.art.offset_x = self.offx_spin.value()
        b.art.offset_y = self.offy_spin.value()
        b.art.fill_selection_holes = self.holes_chk.isChecked()
        b.cost = self.cost_spin.value()
        b.max_hp = self.hp_spin.value()
        b.gold_bounty = self.bounty_spin.value()
        b.income_amount = self.income_spin.value()
        b.spawn_types = [s.strip() for s in self.spawns_edit.text().split(",") if s.strip()]
        b.special_spawn_type = self.spec_spawn_edit.text().strip()
        b.base_spawn_rate = self.rate_spin.value()
        b.difficulty = self.diff_spin.value()
        b.place_count = self.place_cnt_spin.value()
        b.min_dist = self.min_d_spin.value()
        b.max_dist = self.max_d_spin.value()
        b.minimap_beacon = self.beacon_chk.isChecked()
        b.help_text = self.help_edit.text()
        b.guild_recruit_mode = self.guild_mode_combo.currentText()
        b.produces = [s.strip() for s in self.produces_edit.text().split(",") if s.strip()]
        b.max_guild_members = self.max_members_spin.value()
        b.auto_recruit_interval_ms = self.recruit_interval_spin.value()

        row = self.list_w.currentRow()
        tag = "Lair" if b.kind == "lair" else ("Guild" if b.kind == "guild" else "Bldg")
        self.list_w.item(row).setText(f"[{tag}] {b.display_name} ({b.id})")
        self._preview_timer.start()

    def _add_building(self, kind: str) -> None:
        idx = len(self.project.buildings) + 1
        is_lair = kind == "lair"
        is_guild = kind == "guild"
        spec = BuildingSpec(
            id=f"BH{idx:02d}" if is_lair else (f"BG{idx:02d}" if is_guild else f"AH{idx:02d}"),
            name=(
                f"HoMM3_Lair_{idx}"
                if is_lair
                else (f"HoMM3_Guild_{idx}" if is_guild else f"HoMM3_Building_{idx}")
            ),
            display_name=(
                f"Custom Lair {idx}"
                if is_lair
                else (f"Custom Guild {idx}" if is_guild else f"Custom Building {idx}")
            ),
            kind=kind,
            guild_recruit_mode="embassy_auto" if is_guild else "slot_override",
            template_building_id="BBB3" if is_lair else ("ABV1" if is_guild else "ABG1"),
            image_id=f"HC{idx:02d}",
            produces=[u.name for u in self.project.units if u.kind == "hero"][:1] if is_guild else [],
            art=ArtSourceSpec(entry="AVCCAST0.def" if is_guild else "AVCDUNG0.def"),
        )
        self.project.buildings.append(spec)
        self.refresh_list()
        self.list_w.setCurrentRow(len(self.project.buildings) - 1)

    def _duplicate_current(self) -> None:
        b = self._current()
        if b is None:
            return
        import copy

        dup = copy.deepcopy(b)
        idx = len(self.project.buildings) + 1
        dup.id = f"BH{idx:02d}"
        dup.name = f"{b.name}_{idx}"
        dup.image_id = f"HC{idx:02d}"
        self.project.buildings.append(dup)
        self.refresh_list()
        self.list_w.setCurrentRow(len(self.project.buildings) - 1)

    def _delete_current(self) -> None:
        row = self.list_w.currentRow()
        if 0 <= row < len(self.project.buildings):
            self.project.buildings.pop(row)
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
        b = self._current()
        if b is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Sprite Sheet Image (PNG/JPG) or JSON", self.config.exports_dir, IMAGE_OR_JSON_FILTER
        )
        if not path:
            return
        dlg = SpriteSheetImportDialog(initial_path=path, parent=self)
        if dlg.exec() == SpriteSheetImportDialog.DialogCode.Accepted and dlg.result_sprite is not None:
            out_dir = Path(self.config.exports_dir) / "custom_sheets" / b.name
            json_path = export_sprite_sheet(dlg.result_sprite, out_dir, separate_passes=True)
            self.art_kind_combo.setCurrentText("imported_sheet")
            self.art_arch_edit.setText(str(json_path))
            self.art_entry_edit.setText("")
            self._preview_current(silent=False)

    def _preview_current(self, *, silent: bool = False) -> None:
        b = self._current()
        if b is None:
            return
        pool = ArchivePool(self.config)
        try:
            bundle = convert_building_to_bundle(b, pool)
            cam_bytes = build_cam_bytes(merge_bundles([bundle]))
            cam = CamArchive(cam_bytes)
            spr = load_from_cam(cam, b.image_id, self.set_names)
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
