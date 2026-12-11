"""Interactive Sprite Sheet Import Dialog:
Pair any edited or AI-generated image (e.g., `Gemini_Generated_Image_...png`) with an existing
Studio `*_sheet.json` (like `AH17_sheet.json`) OR slice by a custom `Cols x Rows` grid, with live
border flood-fill background removal and animated preview.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...art.importers import (
    find_sibling_sheet_json,
    has_opaque_corners,
    import_sprite_sheet,
    import_sprite_sheet_grid,
)
from ...art.sprite_model import UnifiedSprite
from ..widgets.sprite_canvas import BACKGROUNDS, SpriteCanvas
from ..widgets.timeline_bar import TimelineBar

IMAGE_OR_JSON_FILTER = "Sprite Sheets & JSON (*.png *.jpg *.jpeg *.webp *.bmp *.json);;Images (*.png *.jpg *.jpeg *.webp *.bmp);;JSON (*.json)"


class SpriteSheetImportDialog(QDialog):
    """Configure and live-preview sprite sheet slicing + AI solid-background removal."""

    def __init__(
        self,
        initial_path: str | Path = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import Sprite Sheet (Replace Image / Pair JSON / Custom Grid)")
        self.resize(980, 620)
        self.result_sprite: UnifiedSprite | None = None

        self._build_ui()
        if initial_path:
            self._populate_from_initial(Path(initial_path))

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split, stretch=1)

        # ---- Left: Controls ----
        left = QWidget()
        ll = QVBoxLayout(left)

        # 1. Image File
        img_grp = QGroupBox("1. Sprite Sheet Image (.png / .jpg / .webp)")
        igf = QFormLayout(img_grp)
        img_row = QHBoxLayout()
        self.img_edit = QLineEdit()
        self.img_edit.setPlaceholderText("Pick your new sprite sheet image (e.g. Gemini_Generated_Image.png)...")
        b_img = QPushButton("Browse Image...")
        b_img.clicked.connect(self._pick_image)
        img_row.addWidget(self.img_edit, stretch=1)
        img_row.addWidget(b_img)
        igf.addRow("Image File:", img_row)
        self.img_info_lbl = QLabel("")
        igf.addRow("", self.img_info_lbl)
        ll.addWidget(img_grp)

        # 2. Layout Mode (JSON vs Custom Grid)
        lay_grp = QGroupBox("2. Frame Slicing Layout")
        lgf = QVBoxLayout(lay_grp)

        self.rb_json = QRadioButton("Use Layout JSON (e.g. pair new image with AH17_sheet.json)")
        self.rb_json.setChecked(True)
        lgf.addWidget(self.rb_json)

        json_form = QFormLayout()
        j_row = QHBoxLayout()
        self.json_edit = QLineEdit()
        self.json_edit.setPlaceholderText("Optional layout JSON (auto-matched from folder)...")
        b_json = QPushButton("Browse JSON...")
        b_json.clicked.connect(self._pick_json)
        j_row.addWidget(self.json_edit, stretch=1)
        j_row.addWidget(b_json)
        json_form.addRow("Layout JSON:", j_row)
        self.keep_shadow_chk = QCheckBox("Keep original Shadow sheet from JSON (e.g. AH17_sheet_shadow.png)")
        self.keep_shadow_chk.setChecked(True)
        json_form.addRow("", self.keep_shadow_chk)
        lgf.addLayout(json_form)

        self.rb_grid = QRadioButton("Slice by Custom Grid (no JSON file needed)")
        lgf.addWidget(self.rb_grid)

        grid_form = QFormLayout()
        self.cols_spin = QSpinBox(); self.cols_spin.setRange(1, 64); self.cols_spin.setValue(9)
        self.rows_spin = QSpinBox(); self.rows_spin.setRange(1, 64); self.rows_spin.setValue(8)
        self.pad_spin = QSpinBox(); self.pad_spin.setRange(0, 32); self.pad_spin.setValue(2)
        rc_row = QHBoxLayout()
        rc_row.addWidget(QLabel("Cols:")); rc_row.addWidget(self.cols_spin)
        rc_row.addWidget(QLabel("Rows:")); rc_row.addWidget(self.rows_spin)
        rc_row.addWidget(QLabel("Pad:")); rc_row.addWidget(self.pad_spin)
        grid_form.addRow("Grid:", rc_row)

        self.grid_layout_combo = QComboBox()
        self.grid_layout_combo.addItem("HoMM3 8-Dir Map Hero (72 cells: 8 Stand + 64 Walk)", "8dir_hero")
        self.grid_layout_combo.addItem("8 Directions (1 row per direction)", "8dir_rows")
        self.grid_layout_combo.addItem("Single Animation Sequence", "single_anim")
        grid_form.addRow("Preset:", self.grid_layout_combo)
        lgf.addLayout(grid_form)
        ll.addWidget(lay_grp)

        # 3. Background Removal (for AI / RGB sheets)
        bg_grp = QGroupBox("3. Background Removal (for AI / Opaque Sheets)")
        bgf = QFormLayout(bg_grp)
        self.rm_bg_chk = QCheckBox("Remove solid background color")
        self.rm_bg_chk.setChecked(True)
        bgf.addRow("", self.rm_bg_chk)

        self.tol_spin = QSpinBox()
        self.tol_spin.setRange(1, 140)
        self.tol_spin.setValue(32)
        bgf.addRow("Color Tolerance:", self.tol_spin)

        self.flood_chk = QCheckBox("Flood-fill from cell borders only (protects dark interior pixels)")
        self.flood_chk.setChecked(True)
        bgf.addRow("", self.flood_chk)
        ll.addWidget(bg_grp)

        b_refresh = QPushButton("Refresh Slice Preview")
        b_refresh.clicked.connect(self.update_preview)
        ll.addWidget(b_refresh)
        ll.addStretch()
        split.addWidget(left)

        # ---- Right: Live Sliced Animation Preview ----
        right = QWidget()
        rl = QVBoxLayout(right)
        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel("Preview BG:"))
        self.bg_combo = QComboBox()
        self.bg_combo.addItems(list(BACKGROUNDS.keys()))
        self.bg_combo.setCurrentText("Checker")
        self.bg_combo.currentTextChanged.connect(lambda t: self.canvas.set_background(t))
        top_bar.addWidget(self.bg_combo)
        self.status_lbl = QLabel("")
        top_bar.addWidget(self.status_lbl, stretch=1)
        rl.addLayout(top_bar)

        self.canvas = SpriteCanvas()
        self.canvas.set_background("Checker")
        self.canvas.interactive_edit = False
        rl.addWidget(self.canvas, stretch=1)

        self.timeline = TimelineBar()
        self.timeline.turntable_chk.setChecked(True)
        self.timeline.frame_changed.connect(self.canvas.set_frame)
        rl.addWidget(self.timeline)
        split.addWidget(right)
        split.setSizes([460, 520])

        # Dialog OK / Cancel
        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        # Auto-refresh preview when controls change
        for sig in (
            self.rb_json.toggled,
            self.keep_shadow_chk.toggled,
            self.rm_bg_chk.toggled,
            self.flood_chk.toggled,
            self.tol_spin.valueChanged,
            self.cols_spin.valueChanged,
            self.rows_spin.valueChanged,
            self.pad_spin.valueChanged,
            self.grid_layout_combo.currentIndexChanged,
        ):
            sig.connect(lambda *_: self.update_preview())

    def _populate_from_initial(self, path: Path) -> None:
        if not path.exists():
            return
        if path.suffix.lower() == ".json":
            self.json_edit.setText(str(path))
            self.rb_json.setChecked(True)
            try:
                meta = json.loads(path.read_text(encoding="utf-8")).get("meta", {})
                if meta.get("image"):
                    img_p = path.parent / meta["image"]
                    if img_p.exists():
                        self.img_edit.setText(str(img_p))
                        self._inspect_image(img_p)
            except Exception:
                pass
        else:
            self.img_edit.setText(str(path))
            self._inspect_image(path)
            sib = find_sibling_sheet_json(path)
            if sib is not None:
                self.json_edit.setText(str(sib))
                self.rb_json.setChecked(True)
            else:
                self.rb_grid.setChecked(True)
        self.update_preview()

    def _inspect_image(self, img_path: Path) -> None:
        try:
            import numpy as np

            with Image.open(img_path) as im:
                rgba = np.asarray(im.convert("RGBA"), dtype=np.uint8)
            opaque = has_opaque_corners(rgba)
            self.rm_bg_chk.blockSignals(True)
            self.rm_bg_chk.setChecked(opaque)
            self.rm_bg_chk.blockSignals(False)
            note = "Opaque RGB background (auto-remove enabled)" if opaque else "Has alpha transparency"
            self.img_info_lbl.setText(f"{rgba.shape[1]}x{rgba.shape[0]} px — {note}")
        except Exception as exc:
            self.img_info_lbl.setText(f"Could not read image: {exc}")

    def _pick_image(self) -> None:
        start = self.img_edit.text() or self.json_edit.text()
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Sprite Sheet Image",
            start,
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not path:
            return
        p = Path(path)
        self.img_edit.setText(str(p))
        self._inspect_image(p)
        if not self.json_edit.text().strip():
            sib = find_sibling_sheet_json(p)
            if sib is not None:
                self.json_edit.setText(str(sib))
                self.rb_json.setChecked(True)
        self.update_preview()

    def _pick_json(self) -> None:
        start = self.json_edit.text() or self.img_edit.text()
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Layout Sheet JSON", start, "Sprite Sheet JSON (*.json)"
        )
        if not path:
            return
        self.json_edit.setText(path)
        self.rb_json.setChecked(True)
        self.update_preview()

    def update_preview(self) -> None:
        img_txt = self.img_edit.text().strip()
        json_txt = self.json_edit.text().strip()
        rm_mode = "always" if self.rm_bg_chk.isChecked() else "never"

        try:
            if self.rb_json.isChecked():
                if not json_txt:
                    self.status_lbl.setText("Pick a Layout JSON (or switch to Custom Grid).")
                    return
                spr = import_sprite_sheet(
                    json_txt,
                    override_image_path=img_txt if img_txt else None,
                    remove_bg=rm_mode,
                    bg_tolerance=self.tol_spin.value(),
                    flood_from_borders=self.flood_chk.isChecked(),
                    keep_json_shadow=self.keep_shadow_chk.isChecked(),
                )
            else:
                if not img_txt:
                    self.status_lbl.setText("Pick an image file first.")
                    return
                spr = import_sprite_sheet_grid(
                    img_txt,
                    cols=self.cols_spin.value(),
                    rows=self.rows_spin.value(),
                    padding=self.pad_spin.value(),
                    layout=str(self.grid_layout_combo.currentData()),
                    remove_bg=rm_mode,
                    bg_tolerance=self.tol_spin.value(),
                    flood_from_borders=self.flood_chk.isChecked(),
                )
            self.result_sprite = spr
            self.timeline.set_sprite(spr)
            total = sum(len(d.frames) for s in spr.sets for d in s.directions)
            self.status_lbl.setText(f"Sliced {len(spr.sets)} set(s), {total} frame(s)")
        except Exception as exc:
            self.status_lbl.setText(f"Error: {exc}")

    def _on_accept(self) -> None:
        self.update_preview()
        if self.result_sprite is None:
            QMessageBox.warning(self, "Cannot Import", "Please select a valid sprite sheet image/JSON first.")
            return
        self.accept()
