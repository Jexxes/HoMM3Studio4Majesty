"""Unified Asset Browser & Inspector for Majesty `.cam`, HoMM3 `.lod`/`.def`, and HD `.pak` archives."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...art.exporters import export_layered_psd, export_png_sequence, export_sprite_sheet
from ...art.sprite_model import SpriteFrame, UnifiedSprite, load_from_cam, load_from_def, load_from_pak
from ...config import StudioConfig
from ...formats.cam import CamArchive
from ...formats.h3_catalog import (
    H3_CATEGORIES,
    MAJESTY_CATEGORIES,
    classify_h3_sprite,
    classify_majesty_imag,
    format_h3_display_label,
)
from ...formats.h3_def import H3Def
from ...formats.h3_lod import H3Lod
from ...formats.h3_pak import H3Pak
from ...formats.setnames import SetNameTable, load_set_names
from ..widgets.palette_view import PaletteView
from ..widgets.sprite_canvas import BACKGROUNDS, SpriteCanvas
from ..widgets.timeline_bar import TimelineBar


class BrowserPanel(QWidget):
    """Browse all local Majesty & HoMM3 archives, inspect animations/palettes, and export for PS/AE."""

    send_to_roundtrip = Signal(object)  # UnifiedSprite

    def __init__(self, config: StudioConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.set_names: SetNameTable = load_set_names(config.data_dir)

        self._sources: list[tuple[str, str, Path]] = []  # (label, kind, path)
        self._cam_cache: dict[Path, CamArchive] = {}
        self._lod_cache: dict[Path, H3Lod] = {}
        self._pak_cache: dict[Path, H3Pak] = {}
        self._all_items: list[tuple[str, str, str]] = []  # (display_label, key, category)
        self._current_sprite: UnifiedSprite | None = None
        self._warrior_ref: SpriteFrame | None = None

        self._build_ui()
        self.refresh_sources()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter)

        # ---- Left pane: Source + Filter + Asset List ----
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 4, 4)

        ll.addWidget(QLabel("Archive Source:"))
        self.source_combo = QComboBox()
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        ll.addWidget(self.source_combo)

        ll.addWidget(QLabel("Category:"))
        self.category_combo = QComboBox()
        self.category_combo.currentIndexChanged.connect(self._apply_filter)
        ll.addWidget(self.category_combo)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter sprites (e.g. AH00, AVCDUNG, BBH1, AVL1)...")
        self.filter_edit.textChanged.connect(self._apply_filter)
        ll.addWidget(self.filter_edit)

        self.expand_hero_chk = QCheckBox("Expand HoMM3 map heroes (AHnn) to 8 directions")
        self.expand_hero_chk.setChecked(True)
        self.expand_hero_chk.toggled.connect(self._reload_current_selection)
        ll.addWidget(self.expand_hero_chk)

        self.fill_holes_chk = QCheckBox("Fill HoMM3 flag/selection holes (index 5)")
        self.fill_holes_chk.setChecked(True)
        self.fill_holes_chk.toggled.connect(self._reload_current_selection)
        ll.addWidget(self.fill_holes_chk)

        self.item_list = QListWidget()
        self.item_list.currentItemChanged.connect(self._on_item_selected)
        ll.addWidget(self.item_list, stretch=1)

        self.count_lbl = QLabel("0 entries")
        ll.addWidget(self.count_lbl)

        splitter.addWidget(left)

        # ---- Center pane: Canvas + Display Toolbar + Timeline ----
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(4, 4, 4, 4)

        # Display options bar
        opt_row = QHBoxLayout()
        opt_row.addWidget(QLabel("BG:"))
        self.bg_combo = QComboBox()
        self.bg_combo.addItems(list(BACKGROUNDS.keys()))
        self.bg_combo.currentTextChanged.connect(lambda t: self.canvas.set_background(t))
        opt_row.addWidget(self.bg_combo)

        self.chk_shadow = QCheckBox("Shadow")
        self.chk_shadow.setChecked(True)
        self.chk_shadow.toggled.connect(lambda v: self.canvas.set_display_options(show_shadow=v))
        opt_row.addWidget(self.chk_shadow)

        self.chk_overlay = QCheckBox("Overlay")
        self.chk_overlay.setChecked(True)
        self.chk_overlay.toggled.connect(lambda v: self.canvas.set_display_options(show_overlay=v))
        opt_row.addWidget(self.chk_overlay)

        self.chk_anchor = QCheckBox("Anchor")
        self.chk_anchor.setChecked(True)
        self.chk_anchor.toggled.connect(lambda v: self.canvas.set_display_options(show_anchor=v))
        opt_row.addWidget(self.chk_anchor)

        self.chk_footprint = QCheckBox("Footprint")
        self.chk_footprint.setChecked(True)
        self.chk_footprint.toggled.connect(lambda v: self.canvas.set_display_options(show_footprint=v))
        opt_row.addWidget(self.chk_footprint)

        self.chk_ref = QCheckBox("Warrior Ref")
        self.chk_ref.toggled.connect(self._on_toggle_scale_ref)
        opt_row.addWidget(self.chk_ref)

        reset_btn = QPushButton("Reset View")
        reset_btn.clicked.connect(lambda: (self.canvas.set_zoom(2.0), self.canvas.reset_view()))
        opt_row.addWidget(reset_btn)
        opt_row.addStretch()
        cl.addLayout(opt_row)

        self.canvas = SpriteCanvas()
        cl.addWidget(self.canvas, stretch=1)

        self.timeline = TimelineBar()
        self.timeline.frame_changed.connect(self.canvas.set_frame)
        cl.addWidget(self.timeline)

        splitter.addWidget(center)

        # ---- Right pane: Palette Inspector + Export Actions ----
        right = QWidget()
        right.setMaximumWidth(260)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 4, 4, 4)

        pal_grp = QGroupBox("Palette (256 entries)")
        pgl = QVBoxLayout(pal_grp)
        self.palette_view = PaletteView()
        pgl.addWidget(self.palette_view, alignment=Qt.AlignmentFlag.AlignCenter)
        pgl.addWidget(QLabel("Green = 247..254 keys\nMagenta = 255 shadow"))
        rl.addWidget(pal_grp)

        exp_grp = QGroupBox("Export for Photoshop / AE")
        egl = QVBoxLayout(exp_grp)

        self.sep_passes_chk = QCheckBox("Separate Shadow/Overlay passes")
        self.sep_passes_chk.setChecked(True)
        egl.addWidget(self.sep_passes_chk)

        btn_seq = QPushButton("Export PNG Sequence (AE)...")
        btn_seq.clicked.connect(lambda: self._export("png_seq"))
        egl.addWidget(btn_seq)

        btn_sheet = QPushButton("Export Sprite Sheet + JSON...")
        btn_sheet.clicked.connect(lambda: self._export("sheet"))
        egl.addWidget(btn_sheet)

        btn_psd = QPushButton("Export Layered PSD (PS)...")
        btn_psd.clicked.connect(lambda: self._export("psd"))
        egl.addWidget(btn_psd)

        btn_rt = QPushButton("Open in Round-Trip Lab →")
        btn_rt.clicked.connect(self._send_to_roundtrip)
        egl.addWidget(btn_rt)

        rl.addWidget(exp_grp)
        rl.addStretch()

        splitter.addWidget(right)
        splitter.setSizes([280, 720, 240])

    def set_config(self, config: StudioConfig) -> None:
        self.config = config
        self.set_names = load_set_names(config.data_dir)
        self._cam_cache.clear()
        self._lod_cache.clear()
        self._pak_cache.clear()
        self._warrior_ref = None
        self.refresh_sources()

    def refresh_sources(self) -> None:
        self._sources.clear()
        self.source_combo.blockSignals(True)
        self.source_combo.clear()

        # Majesty .cam files (maindata first so Studio opens on unit/building sprites)
        for folder_label, folder in (("Majesty Data", self.config.data_dir), ("Majesty MX", self.config.data_mx_dir)):
            if folder.exists():
                cams = [
                    p
                    for p in folder.glob("*.cam")
                    if "maindata" in p.name.lower() or "interface" in p.name.lower() or "xqd1" in p.name.lower()
                ]
                cams.sort(key=lambda p: (0 if "maindata" in p.name.lower() else 1, p.name.lower()))
                for p in cams:
                    self._sources.append((f"[{folder_label}] {p.name}", "cam", p))

        # HoMM3 Complete .lod files
        h3_dir = Path(self.config.homm3_data_dir) if self.config.homm3_data_dir else None
        if h3_dir and h3_dir.exists():
            for p in sorted(h3_dir.glob("*.lod")):
                if "spr" in p.name.lower():
                    self._sources.append((f"[HoMM3] {p.name}", "lod", p))

        # HoMM3 HD Edition .pak files
        hd_dir = Path(self.config.homm3_hd_data_dir) if self.config.homm3_hd_data_dir else None
        if hd_dir and hd_dir.exists():
            for p in sorted(hd_dir.glob("*.pak")):
                if "sprite" in p.name.lower() or "bitmap" in p.name.lower():
                    self._sources.append((f"[HoMM3 HD] {p.name}", "pak", p))

        for label, _, _ in self._sources:
            self.source_combo.addItem(label)
        self.source_combo.blockSignals(False)

        if self._sources:
            self._on_source_changed(0)

    def _on_source_changed(self, idx: int) -> None:
        self._all_items.clear()
        kind = ""
        if 0 <= idx < len(self._sources):
            _label, kind, path = self._sources[idx]
            try:
                if kind == "cam":
                    cam = self._cam_cache.get(path) or CamArchive(path)
                    self._cam_cache[path] = cam
                    for e in cam.entries("IMAG"):
                        disp = f"{e.id_str}  —  {e.name}" if e.name else e.id_str
                        cat = classify_majesty_imag(e.id_str)
                        self._all_items.append((disp, e.id_str, cat))
                elif kind == "lod":
                    lod = self._lod_cache.get(path) or H3Lod(path)
                    self._lod_cache[path] = lod
                    for nm in sorted(lod.names(".def"), key=str.lower):
                        cat, _ = classify_h3_sprite(nm)
                        self._all_items.append((format_h3_display_label(nm), nm, cat))
                elif kind == "pak":
                    pak = self._pak_cache.get(path) or H3Pak(path)
                    self._pak_cache[path] = pak
                    for nm in sorted(pak.names(), key=str.lower):
                        cat, _ = classify_h3_sprite(nm)
                        self._all_items.append((format_h3_display_label(nm), nm, cat))
            except Exception as exc:
                QMessageBox.warning(self, "Archive Load Error", f"Could not open {path}:\n{exc}")

        counts: dict[str, int] = {}
        for _, _, cat in self._all_items:
            counts[cat] = counts.get(cat, 0) + 1
        ordered_cats = MAJESTY_CATEGORIES if kind == "cam" else H3_CATEGORIES
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem(f"All ({len(self._all_items)})", "")
        for cat in ordered_cats:
            if cat in counts:
                self.category_combo.addItem(f"{cat} ({counts[cat]})", cat)
        for cat in sorted(counts):
            if cat not in ordered_cats:
                self.category_combo.addItem(f"{cat} ({counts[cat]})", cat)
        self.category_combo.blockSignals(False)
        self._apply_filter()

    def _apply_filter(self) -> None:
        q = self.filter_edit.text().strip().lower()
        selected_cat = self.category_combo.currentData() or ""
        self.item_list.blockSignals(True)
        self.item_list.clear()
        shown = 0
        for disp, key, cat in self._all_items:
            if selected_cat and cat != selected_cat:
                continue
            if not q or q in disp.lower():
                item = QListWidgetItem(disp)
                item.setData(Qt.ItemDataRole.UserRole, key)
                self.item_list.addItem(item)
                shown += 1
        self.item_list.blockSignals(False)
        self.count_lbl.setText(f"{shown} / {len(self._all_items)} entries")

    def _reload_current_selection(self) -> None:
        cur = self.item_list.currentItem()
        if cur is not None:
            self._on_item_selected(cur, None)

    def _on_item_selected(self, current: QListWidgetItem | None, _prev) -> None:
        if current is None:
            return
        src_idx = self.source_combo.currentIndex()
        if src_idx < 0 or src_idx >= len(self._sources):
            return
        _label, kind, path = self._sources[src_idx]
        key = current.data(Qt.ItemDataRole.UserRole)
        try:
            if kind == "cam":
                cam = self._cam_cache[path]
                sprite = load_from_cam(cam, key, self.set_names)
            elif kind == "lod":
                lod = self._lod_cache[path]
                def_obj = H3Def(lod.read(key))
                sprite = load_from_def(
                    def_obj,
                    Path(key).stem,
                    fill_selection_holes=self.fill_holes_chk.isChecked(),
                    expand_map_hero_8dir=self.expand_hero_chk.isChecked(),
                )
            elif kind == "pak":
                pak = self._pak_cache[path]
                sprite = load_from_pak(pak, key)
            else:
                return
        except Exception as exc:
            self._current_sprite = None
            self.palette_view.set_palette(None)
            self.canvas.set_frame(None)
            self.timeline.set_sprite(None)
            self.count_lbl.setText(f"Decode error ({key}): {exc}")
            return

        self._current_sprite = sprite
        self.palette_view.set_palette(sprite.palette_rgb)
        self.timeline.set_sprite(sprite)

    def _on_toggle_scale_ref(self, checked: bool) -> None:
        if checked and self._warrior_ref is None:
            main_cam = self.config.data_dir / "maindata.cam"
            if main_cam.exists():
                try:
                    cam = self._cam_cache.get(main_cam) or CamArchive(main_cam)
                    self._cam_cache[main_cam] = cam
                    war = load_from_cam(cam, "AVL1", self.set_names)
                    # Prefer Stand (set 8) facing South (dir 4)
                    for s in war.sets:
                        if s.set_id == 8 and len(s.directions) > 4 and s.directions[4].frames:
                            self._warrior_ref = s.directions[4].frames[0]
                            break
                    if self._warrior_ref is None:
                        self._warrior_ref = war.first_frame()
                except Exception:
                    pass
        self.canvas.set_scale_reference(self._warrior_ref if checked else None)
        self.canvas.set_display_options(show_scale_ref=checked)

    def _export(self, kind: str) -> None:
        if self._current_sprite is None:
            QMessageBox.information(self, "Nothing Selected", "Select a sprite first.")
            return
        default_dir = Path(self.config.exports_dir)
        default_dir.mkdir(parents=True, exist_ok=True)
        out_dir = QFileDialog.getExistingDirectory(self, "Choose Export Folder", str(default_dir))
        if not out_dir:
            return
        try:
            if kind == "png_seq":
                res = export_png_sequence(
                    self._current_sprite, out_dir, separate_passes=self.sep_passes_chk.isChecked()
                )
            elif kind == "sheet":
                res = export_sprite_sheet(
                    self._current_sprite, out_dir, separate_passes=self.sep_passes_chk.isChecked()
                )
            elif kind == "psd":
                res = export_layered_psd(self._current_sprite, out_dir, include_guides=True)
            else:
                return
            QMessageBox.information(self, "Export Complete", f"Exported successfully to:\n{res}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))

    def _send_to_roundtrip(self) -> None:
        if self._current_sprite is None:
            QMessageBox.information(self, "Nothing Selected", "Select a sprite first.")
            return
        self.send_to_roundtrip.emit(self._current_sprite)
