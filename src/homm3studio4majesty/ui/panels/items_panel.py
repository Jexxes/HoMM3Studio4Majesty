"""PySide6 Editor Panel for Custom Special / Inventory Items (SDK SpecialItemsExample)."""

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
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...art.converters import ArchivePool, convert_item_to_bundle, homm3_artifact_map_def, load_homm3_artifact_names
from ...art.exporters import export_sprite_sheet
from ...art.sprite_model import load_from_cam
from ...config import StudioConfig
from ...formats.cam import CamArchive, build_cam_bytes
from ...formats.imag import merge_bundles
from ...formats.setnames import load_set_names
from ...model.assets import ITEM_BONUSES, ArtSourceSpec, ItemBonus, ItemSpec
from ...model.project import QuestProject
from ..dialogs.sheet_import_dialog import IMAGE_OR_JSON_FILTER, SpriteSheetImportDialog
from ..widgets.sprite_canvas import SpriteCanvas
from ..widgets.timeline_bar import TimelineBar
from .buildings_panel import ART_KINDS


class ItemsPanel(QWidget):
    """Author custom Special / Inventory Items with permanent TransferScript bonuses and HoMM3/custom art."""

    def __init__(self, project: QuestProject, config: StudioConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.config = config
        self.set_names = load_set_names(config.data_dir)
        self._loading = False
        self._artifact_catalog: list[tuple[int, str]] = []
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(lambda: self._preview_current(silent=True))
        self._build_ui()
        self._refresh_artifact_catalog()
        self.refresh_list()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split)

        # ---- Left: Item List ----
        left = QWidget()
        left.setMaximumWidth(240)
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Project Special Items:"))
        self.list_w = QListWidget()
        self.list_w.currentRowChanged.connect(self._on_select)
        ll.addWidget(self.list_w, stretch=1)

        r1 = QHBoxLayout()
        b_add = QPushButton("+ Item")
        b_add.clicked.connect(self._add_item)
        b_dup = QPushButton("Duplicate")
        b_dup.clicked.connect(self._duplicate_current)
        b_del = QPushButton("Delete")
        b_del.clicked.connect(self._delete_current)
        r1.addWidget(b_add)
        r1.addWidget(b_dup)
        r1.addWidget(b_del)
        ll.addLayout(r1)
        split.addWidget(left)

        # ---- Center: Scrollable Form ----
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        fl = QVBoxLayout(host)

        # Identity
        id_grp = QGroupBox("Item Identity")
        idf = QFormLayout(id_grp)
        self.id_edit = QLineEdit(); self.id_edit.setMaxLength(4)
        self.name_edit = QLineEdit()
        self.disp_edit = QLineEdit()
        self.img_edit = QLineEdit(); self.img_edit.setMaxLength(4)
        self.drop_combo = QComboBox()
        self.drop_combo.addItem("2 — Drop immediately on death", 2)
        self.drop_combo.addItem("1 — Drop when gravestone expires", 1)
        self.drop_combo.addItem("0 — Destroy on owner death", 0)
        self.help_edit = QLineEdit()
        idf.addRow("4-Char Item ID:", self.id_edit)
        idf.addRow("GPL/XML Name:", self.name_edit)
        idf.addRow("Display Name:", self.disp_edit)
        idf.addRow("4-Char Image ID:", self.img_edit)
        idf.addRow("CanDropItem:", self.drop_combo)
        idf.addRow("Help Tooltip:", self.help_edit)
        fl.addWidget(id_grp)

        # Art Source
        art_grp = QGroupBox("Art Source (HoMM3 Artifact or Custom Import)")
        af = QFormLayout(art_grp)
        self.art_mode_combo = QComboBox()
        self.art_mode_combo.addItems(["homm3_artifact", "custom"])
        self.art_preset_combo = QComboBox()
        self.art_preset_combo.currentIndexChanged.connect(self._on_preset_picked)
        self.art_idx_spin = QSpinBox()
        self.art_idx_spin.setRange(0, 200)
        self.art_idx_spin.valueChanged.connect(self._on_artifact_idx_changed)

        self.art_kind_combo = QComboBox(); self.art_kind_combo.addItems(ART_KINDS)
        arch_row = QHBoxLayout()
        self.art_arch_edit = QLineEdit()
        b_browse = QPushButton("Browse...")
        b_browse.clicked.connect(self._browse_art)
        b_imp_sheet = QPushButton("Import Sheet (PNG/JPG)...")
        b_imp_sheet.clicked.connect(self._import_custom_sheet)
        arch_row.addWidget(self.art_arch_edit, stretch=1)
        arch_row.addWidget(b_browse)
        arch_row.addWidget(b_imp_sheet)
        self.art_entry_edit = QLineEdit()
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.1, 8.0); self.scale_spin.setSingleStep(0.1)
        self.offx_spin = QSpinBox(); self.offx_spin.setRange(-200, 200)
        self.offy_spin = QSpinBox(); self.offy_spin.setRange(-200, 200)

        af.addRow("Art Mode:", self.art_mode_combo)
        af.addRow("HoMM3 Artifact:", self.art_preset_combo)
        af.addRow("Artifact Index:", self.art_idx_spin)
        af.addRow("Custom Source Kind:", self.art_kind_combo)
        af.addRow("Archive / File Path:", arch_row)
        af.addRow("Entry (.def / IMAG):", self.art_entry_edit)
        af.addRow("Scale:", self.scale_spin)
        af.addRow("Offset X / Y:", self._pair(self.offx_spin, self.offy_spin))
        fl.addWidget(art_grp)

        # Placement & Bonuses
        pl_grp = QGroupBox("Quest Placement && TransferScript Bonuses")
        pf = QFormLayout(pl_grp)
        self.place_mode_combo = QComboBox()
        self.place_mode_combo.addItems(["palace", "building", "unit"])
        self.place_target_combo = QComboBox()
        self.place_target_combo.setEditable(True)
        self.spells_edit = QLineEdit()
        self.spells_edit.setPlaceholderText("Optional comma-separated spell names granted on pickup")

        self.bonus_list = QListWidget()
        self.bonus_list.setMaximumHeight(110)
        self.bonus_stat_combo = QComboBox()
        self.bonus_stat_combo.addItems(list(ITEM_BONUSES.keys()))
        self.bonus_amt_spin = QSpinBox()
        self.bonus_amt_spin.setRange(-1000, 10000)
        self.bonus_amt_spin.setValue(10)
        b_add_bonus = QPushButton("+ Add Bonus")
        b_add_bonus.clicked.connect(self._add_bonus)
        b_rem_bonus = QPushButton("Remove Selected")
        b_rem_bonus.clicked.connect(self._remove_bonus)
        brow = QHBoxLayout()
        brow.addWidget(self.bonus_stat_combo, stretch=1)
        brow.addWidget(self.bonus_amt_spin)
        brow.addWidget(b_add_bonus)
        brow.addWidget(b_rem_bonus)

        pf.addRow("Placement Mode:", self.place_mode_combo)
        pf.addRow("Placement Target:", self.place_target_combo)
        pf.addRow("Grant Spells:", self.spells_edit)
        pf.addRow("Bonuses:", self.bonus_list)
        pf.addRow("", brow)
        fl.addWidget(pl_grp)

        for w in (self.id_edit, self.name_edit, self.disp_edit, self.img_edit, self.help_edit, self.art_arch_edit, self.art_entry_edit, self.spells_edit):
            w.textChanged.connect(self._save_current)
        for w in (self.drop_combo, self.art_mode_combo, self.art_kind_combo, self.place_mode_combo, self.place_target_combo):
            w.currentIndexChanged.connect(self._save_current)
        self.place_target_combo.currentTextChanged.connect(self._save_current)
        self.art_mode_combo.currentTextChanged.connect(self._update_art_mode_visibility)
        self.place_mode_combo.currentTextChanged.connect(self._refresh_placement_targets)
        for w in (self.scale_spin, self.offx_spin, self.offy_spin):
            w.valueChanged.connect(self._save_current)

        fl.addStretch()
        scroll.setWidget(host)
        split.addWidget(scroll)

        # ---- Right: Live Preview ----
        right = QWidget()
        rl = QVBoxLayout(right)
        b_prev = QPushButton("Convert && Refresh Item .cam Preview")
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

    def _refresh_artifact_catalog(self) -> None:
        pool = ArchivePool(self.config)
        try:
            self._artifact_catalog = load_homm3_artifact_names(pool)
        finally:
            pool.close()
        self.art_preset_combo.blockSignals(True)
        self.art_preset_combo.clear()
        for idx, name in self._artifact_catalog:
            self.art_preset_combo.addItem(f"[{idx:03d}] {name}", idx)
        self.art_preset_combo.blockSignals(False)

    def set_project(self, project: QuestProject) -> None:
        self.project = project
        self.refresh_list()

    def refresh_list(self) -> None:
        cur = self.list_w.currentRow()
        self.list_w.blockSignals(True)
        self.list_w.clear()
        for it in self.project.items:
            self.list_w.addItem(f"[Item] {it.display_name} ({it.id})")
        self.list_w.blockSignals(False)
        if self.project.items:
            self.list_w.setCurrentRow(max(0, min(cur, len(self.project.items) - 1)))
            self._on_select(self.list_w.currentRow())
        else:
            self.timeline.set_sprite(None)
            self.canvas.set_error_message("No Special Items in project.\nClick '+ Item' to create one.")

    def _current(self) -> ItemSpec | None:
        row = self.list_w.currentRow()
        if 0 <= row < len(self.project.items):
            return self.project.items[row]
        return None

    def _update_art_mode_visibility(self, mode: str) -> None:
        is_h3 = mode == "homm3_artifact"
        self.art_preset_combo.setEnabled(is_h3)
        self.art_idx_spin.setEnabled(is_h3)
        self.art_kind_combo.setEnabled(not is_h3)
        self.art_arch_edit.setEnabled(not is_h3)
        self.art_entry_edit.setEnabled(not is_h3)

    def _refresh_placement_targets(self, mode: str) -> None:
        it = self._current()
        current_target = it.placement_target if it is not None else self.place_target_combo.currentText()
        self.place_target_combo.blockSignals(True)
        self.place_target_combo.clear()
        if mode == "building":
            for b in self.project.buildings:
                self.place_target_combo.addItem(b.name)
            self.place_target_combo.setEnabled(True)
        elif mode == "unit":
            for u in self.project.units:
                self.place_target_combo.addItem(u.name)
            self.place_target_combo.setEnabled(True)
        else:
            self.place_target_combo.setEnabled(False)
        if current_target:
            self.place_target_combo.setCurrentText(current_target)
        self.place_target_combo.blockSignals(False)

    def _on_preset_picked(self, combo_idx: int) -> None:
        if self._loading or combo_idx < 0:
            return
        art_idx = self.art_preset_combo.itemData(combo_idx)
        if art_idx is not None:
            self.art_idx_spin.setValue(int(art_idx))

    def _on_artifact_idx_changed(self, value: int) -> None:
        if self._loading:
            return
        idx = self.art_preset_combo.findData(value)
        if idx >= 0:
            self.art_preset_combo.blockSignals(True)
            self.art_preset_combo.setCurrentIndex(idx)
            self.art_preset_combo.blockSignals(False)
        self.art_entry_edit.setText(homm3_artifact_map_def(value))
        self._save_current()

    def _on_select(self, row: int) -> None:
        it = self._current()
        if it is None:
            return
        self._loading = True
        self.id_edit.setText(it.id)
        self.name_edit.setText(it.name)
        self.disp_edit.setText(it.display_name)
        self.img_edit.setText(it.image_id)
        d_idx = self.drop_combo.findData(it.can_drop_item)
        if d_idx >= 0:
            self.drop_combo.setCurrentIndex(d_idx)
        self.help_edit.setText(it.help_text)
        self.art_mode_combo.setCurrentText(it.art_mode)
        self.art_idx_spin.setValue(it.artifact_index)
        p_idx = self.art_preset_combo.findData(it.artifact_index)
        if p_idx >= 0:
            self.art_preset_combo.setCurrentIndex(p_idx)
        self.art_kind_combo.setCurrentText(it.art.kind)
        self.art_arch_edit.setText(it.art.archive)
        self.art_entry_edit.setText(it.art.entry)
        self.scale_spin.setValue(it.art.scale if it.art.scale > 0 else 1.0)
        self.offx_spin.setValue(it.art.offset_x)
        self.offy_spin.setValue(it.art.offset_y)
        self.place_mode_combo.setCurrentText(it.placement_mode)
        self._refresh_placement_targets(it.placement_mode)
        self.place_target_combo.setCurrentText(it.placement_target)
        self.spells_edit.setText(", ".join(it.grant_spells))
        self._refresh_bonus_list(it)
        self._update_art_mode_visibility(it.art_mode)
        self._loading = False
        self._preview_current(silent=True)

    def _refresh_bonus_list(self, it: ItemSpec) -> None:
        self.bonus_list.clear()
        for b in it.bonuses:
            sign = "+" if b.amount >= 0 else ""
            self.bonus_list.addItem(f"{b.stat}: {sign}{b.amount}")

    def _add_bonus(self) -> None:
        it = self._current()
        if it is None:
            return
        it.bonuses.append(ItemBonus(self.bonus_stat_combo.currentText(), self.bonus_amt_spin.value()))
        self._refresh_bonus_list(it)

    def _remove_bonus(self) -> None:
        it = self._current()
        row = self.bonus_list.currentRow()
        if it is not None and 0 <= row < len(it.bonuses):
            it.bonuses.pop(row)
            self._refresh_bonus_list(it)

    def _save_current(self) -> None:
        if self._loading:
            return
        it = self._current()
        if it is None:
            return
        it.id = self.id_edit.text().strip()
        it.name = self.name_edit.text().strip()
        it.display_name = self.disp_edit.text().strip()
        it.image_id = self.img_edit.text().strip()
        drop_val = self.drop_combo.currentData()
        if drop_val is not None:
            it.can_drop_item = int(drop_val)
        it.help_text = self.help_edit.text()
        it.art_mode = self.art_mode_combo.currentText()
        it.artifact_index = self.art_idx_spin.value()
        it.art.kind = self.art_kind_combo.currentText()
        it.art.archive = self.art_arch_edit.text().strip()
        it.art.entry = self.art_entry_edit.text().strip()
        it.art.scale = float(self.scale_spin.value())
        it.art.offset_x = self.offx_spin.value()
        it.art.offset_y = self.offy_spin.value()
        it.placement_mode = self.place_mode_combo.currentText()
        it.placement_target = self.place_target_combo.currentText().strip()
        it.grant_spells = [s.strip() for s in self.spells_edit.text().split(",") if s.strip()]

        row = self.list_w.currentRow()
        if 0 <= row < self.list_w.count():
            self.list_w.item(row).setText(f"[Item] {it.display_name} ({it.id})")
        self._preview_timer.start()

    def _add_item(self) -> None:
        idx = len(self.project.items)
        spec = ItemSpec(
            id=f"BI{idx:02d}",
            name=f"HoMM3_Artifact_{idx}",
            display_name=f"Custom Artifact {idx}",
            image_id=f"HC{40 + idx:02d}",
            artifact_index=7,
        )
        self.project.items.append(spec)
        self.refresh_list()
        self.list_w.setCurrentRow(len(self.project.items) - 1)

    def _duplicate_current(self) -> None:
        it = self._current()
        if it is None:
            return
        idx = len(self.project.items)
        dup = copy.deepcopy(it)
        dup.id = f"BI{idx:02d}"
        dup.name = f"{it.name}_{idx}"
        dup.image_id = f"HC{40 + idx:02d}"
        self.project.items.append(dup)
        self.refresh_list()
        self.list_w.setCurrentRow(len(self.project.items) - 1)

    def _delete_current(self) -> None:
        row = self.list_w.currentRow()
        if 0 <= row < len(self.project.items):
            self.project.items.pop(row)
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
        it = self._current()
        if it is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Sprite Sheet Image (PNG/JPG) or JSON", self.config.exports_dir, IMAGE_OR_JSON_FILTER
        )
        if not path:
            return
        dlg = SpriteSheetImportDialog(initial_path=path, parent=self)
        if dlg.exec() == SpriteSheetImportDialog.DialogCode.Accepted and dlg.result_sprite is not None:
            out_dir = Path(self.config.exports_dir) / "custom_sheets" / it.name
            json_path = export_sprite_sheet(dlg.result_sprite, out_dir, separate_passes=True)
            self.art_mode_combo.setCurrentText("custom")
            self.art_kind_combo.setCurrentText("imported_sheet")
            self.art_arch_edit.setText(str(json_path))
            self.art_entry_edit.setText("")
            self._preview_current(silent=False)

    def _preview_current(self, *, silent: bool = False) -> None:
        it = self._current()
        if it is None:
            return
        pool = ArchivePool(self.config)
        try:
            bundle = convert_item_to_bundle(it, pool)
            cam_bytes = build_cam_bytes(merge_bundles([bundle]))
            cam = CamArchive(cam_bytes)
            spr = load_from_cam(cam, it.image_id, self.set_names)
            self.timeline.set_sprite(spr)
        except Exception as exc:
            self.timeline.set_sprite(None)
            self.canvas.set_error_message(
                f"Preview unavailable:\n{exc}\n\n(Check File -> Local Paths & Settings or Art Source)"
            )
            if not silent:
                QMessageBox.critical(self, "Conversion Preview Failed", str(exc))
        finally:
            pool.close()
