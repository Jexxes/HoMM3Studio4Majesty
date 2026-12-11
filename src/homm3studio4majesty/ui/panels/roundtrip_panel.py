"""Photoshop / After Effects / AI Sheet Round-Trip Lab:
Import PNG sequences, Sprite Sheet Images (`.png`/`.jpg`) or JSON, or Layered PSDs,
adjust anchor & quantization, compare Original vs. Live Majesty `.cam`-Compiled Preview,
and assign directly to any Building or Unit in your Quest Project.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...art.exporters import export_layered_psd, export_png_sequence, export_sprite_sheet
from ...art.importers import import_layered_psd, import_png_sequence
from ...art.quantize import compile_unified_sprite_to_bundle
from ...art.sprite_model import UnifiedSprite, load_from_cam
from ...config import StudioConfig
from ...formats.cam import CamArchive, build_cam_bytes
from ...formats.imag import merge_bundles
from ...formats.setnames import load_set_names
from ...model.project import QuestProject
from ..dialogs.sheet_import_dialog import IMAGE_OR_JSON_FILTER, SpriteSheetImportDialog
from ..widgets.palette_view import PaletteView
from ..widgets.sprite_canvas import SpriteCanvas
from ..widgets.timeline_bar import TimelineBar


class RoundTripPanel(QWidget):
    """Side-by-side Source vs. Majesty `.cam`-compiled preview with live PS/AE/AI import & export."""

    project_asset_updated = Signal(str)  # "building" | "unit"

    def __init__(
        self,
        config: StudioConfig,
        project: QuestProject | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.project = project
        self.set_names = load_set_names(config.data_dir)
        self._source_sprite: UnifiedSprite | None = None
        self._compiled_sprite: UnifiedSprite | None = None
        self._last_cam_bytes: bytes | None = None
        self._build_ui()

    def set_project(self, project: QuestProject) -> None:
        self.project = project

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)

        top = QHBoxLayout()
        btn_imp_seq = QPushButton("Import PNG Sequence / Folder...")
        btn_imp_seq.clicked.connect(self._import_png_seq)
        top.addWidget(btn_imp_seq)

        btn_imp_sheet = QPushButton("Import Sprite Sheet (PNG/JPG or JSON)...")
        btn_imp_sheet.clicked.connect(self._import_sheet)
        top.addWidget(btn_imp_sheet)

        btn_imp_psd = QPushButton("Import Layered PSD...")
        btn_imp_psd.clicked.connect(self._import_psd)
        top.addWidget(btn_imp_psd)

        top.addStretch()
        top.addWidget(QLabel("IMAG ID:"))
        self.imag_id_edit = QLineEdit("HC00")
        self.imag_id_edit.setMaxLength(4)
        self.imag_id_edit.setFixedWidth(56)
        top.addWidget(self.imag_id_edit)

        top.addWidget(QLabel("Max Colors:"))
        self.colors_spin = QSpinBox()
        self.colors_spin.setRange(8, 247)
        self.colors_spin.setValue(247)
        top.addWidget(self.colors_spin)

        btn_compile = QPushButton("Compile → Preview Majesty .cam")
        btn_compile.clicked.connect(self.recompile_preview)
        top.addWidget(btn_compile)

        btn_save_cam = QPushButton("Save Test .cam...")
        btn_save_cam.clicked.connect(self._save_test_cam)
        top.addWidget(btn_save_cam)
        root.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)

        left_grp = QGroupBox("Source / Imported (drag red anchor crosshair to adjust)")
        ll = QVBoxLayout(left_grp)
        self.src_canvas = SpriteCanvas()
        self.src_canvas.anchor_changed.connect(self._on_anchor_dragged)
        ll.addWidget(self.src_canvas, stretch=1)
        self.src_timeline = TimelineBar()
        self.src_timeline.frame_changed.connect(self.src_canvas.set_frame)
        ll.addWidget(self.src_timeline)
        split.addWidget(left_grp)

        right_grp = QGroupBox("Majesty Engine Preview (Quantized 247c + TILE/SPLT/IMAG Round-Trip)")
        rl = QVBoxLayout(right_grp)
        self.mj_canvas = SpriteCanvas()
        self.mj_canvas.interactive_edit = False
        rl.addWidget(self.mj_canvas, stretch=1)
        self.mj_timeline = TimelineBar()
        self.mj_timeline.frame_changed.connect(self.mj_canvas.set_frame)
        rl.addWidget(self.mj_timeline)
        split.addWidget(right_grp)

        pal_grp = QGroupBox("Compiled SPLT && Actions")
        pal_grp.setMaximumWidth(250)
        pl = QVBoxLayout(pal_grp)
        self.pal_view = PaletteView()
        pl.addWidget(self.pal_view, alignment=Qt.AlignmentFlag.AlignCenter)
        self.stats_lbl = QLabel("Import an image/sheet or send a sprite\nfrom Tab 1 to preview.")
        self.stats_lbl.setWordWrap(True)
        pl.addWidget(self.stats_lbl)

        btn_assign = QPushButton("Assign to Project Unit / Building...")
        btn_assign.setToolTip("Save this imported sprite into custom_sheets/ and assign it to an Enemy, Boss, or Building")
        btn_assign.clicked.connect(self._assign_to_project_asset)
        pl.addWidget(btn_assign)

        btn_reexp_psd = QPushButton("Export Layered PSD...")
        btn_reexp_psd.clicked.connect(lambda: self._reexport("psd"))
        pl.addWidget(btn_reexp_psd)

        btn_reexp_seq = QPushButton("Export PNG Sequence...")
        btn_reexp_seq.clicked.connect(lambda: self._reexport("png_seq"))
        pl.addWidget(btn_reexp_seq)

        btn_reexp_sheet = QPushButton("Export Sheet + JSON...")
        btn_reexp_sheet.clicked.connect(lambda: self._reexport("sheet"))
        pl.addWidget(btn_reexp_sheet)

        pl.addStretch()
        split.addWidget(pal_grp)

        split.setSizes([475, 475, 240])
        root.addWidget(split, stretch=1)

    def load_sprite(self, sprite: UnifiedSprite) -> None:
        self._source_sprite = sprite
        if sprite.imag_id and len(sprite.imag_id) == 4:
            self.imag_id_edit.setText(sprite.imag_id)
        self.src_timeline.set_sprite(sprite)
        self.recompile_preview()

    def _on_anchor_dragged(self, hx: int, hy: int) -> None:
        cur_dir = self.src_timeline.current_dir()
        if cur_dir is not None:
            for fr in cur_dir.frames:
                fr.hx = hx
                fr.hy = hy

    def recompile_preview(self) -> None:
        if self._source_sprite is None:
            return
        imag_id = (self.imag_id_edit.text().strip() or "HC00").ljust(4, "0")[:4]
        try:
            bundle = compile_unified_sprite_to_bundle(
                self._source_sprite,
                imag_id=imag_id,
                imag_name=self._source_sprite.name,
                max_colors=self.colors_spin.value(),
            )
            sections = merge_bundles([bundle])
            cam_bytes = build_cam_bytes(sections)
            self._last_cam_bytes = cam_bytes
            cam = CamArchive(cam_bytes)
            decoded = load_from_cam(cam, imag_id, self.set_names)
            self._compiled_sprite = decoded
            self.mj_timeline.set_sprite(decoded)
            self.pal_view.set_palette(decoded.palette_rgb)
            self.stats_lbl.setText(
                f"IMAG: {imag_id}\n"
                f"Tiles: {len(bundle['tiles'])}\n"
                f"Palettes: {len(bundle['pals'])}\n"
                f"Archive: {len(cam_bytes):,} bytes"
            )
        except Exception as exc:
            QMessageBox.critical(self, "Compile Failed", str(exc))

    def _import_png_seq(self) -> None:
        start = self.config.exports_dir
        path, _ = QFileDialog.getOpenFileName(
            self, "Select manifest.json (or Cancel to pick a raw PNG folder)", start, "Manifest (*.json)"
        )
        if not path:
            path = QFileDialog.getExistingDirectory(self, "Select Folder of PNG Frames", start)
        if not path:
            return
        try:
            self.load_sprite(import_png_sequence(path))
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", str(exc))

    def _import_sheet(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Sprite Sheet Image (PNG/JPG) or Layout JSON",
            self.config.exports_dir,
            IMAGE_OR_JSON_FILTER,
        )
        if not path:
            return
        dlg = SpriteSheetImportDialog(initial_path=path, parent=self)
        if dlg.exec() == SpriteSheetImportDialog.DialogCode.Accepted and dlg.result_sprite is not None:
            self.load_sprite(dlg.result_sprite)

    def _import_psd(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Layered PSD or PSD Manifest JSON",
            self.config.exports_dir,
            "PSD / Manifest (*.psd *.json)",
        )
        if not path:
            return
        try:
            self.load_sprite(import_layered_psd(path))
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", str(exc))

    def _assign_to_project_asset(self) -> None:
        if self._source_sprite is None:
            QMessageBox.information(self, "No Sprite Loaded", "Import a sprite sheet/sequence first.")
            return
        if self.project is None or (not self.project.units and not self.project.buildings):
            QMessageBox.information(self, "No Project Assets", "Add a Unit or Building in Tabs 3–4 first.")
            return

        choices: list[str] = []
        targets: list[tuple[str, object]] = []
        for u in self.project.units:
            choices.append(f"[Unit: {u.kind}] {u.display_name} ({u.id})")
            targets.append(("unit", u))
        for b in self.project.buildings:
            choices.append(f"[Building: {b.kind}] {b.display_name} ({b.id})")
            targets.append(("building", b))

        picked, ok = QInputDialog.getItem(
            self,
            "Assign Imported Sprite to Project Asset",
            "Choose which Unit or Building should use this imported sprite:",
            choices,
            0,
            False,
        )
        if not ok or not picked:
            return
        idx = choices.index(picked)
        kind, asset = targets[idx]

        out_dir = Path(self.config.exports_dir) / "custom_sheets" / asset.name
        json_path = export_sprite_sheet(self._source_sprite, out_dir, separate_passes=True)
        asset.art.kind = "imported_sheet"
        asset.art.archive = str(json_path)
        asset.art.entry = ""
        if kind == "unit" and asset.art.scale == 0.65:
            # Keep current scale (user can tweak in Tab 4)
            pass
        self.project_asset_updated.emit(kind)
        QMessageBox.information(
            self,
            "Assigned",
            f"Saved sliced sheet to:\n{json_path}\n\nand assigned it to '{asset.display_name}'.",
        )

    def _save_test_cam(self) -> None:
        if self._last_cam_bytes is None:
            QMessageBox.information(self, "Nothing Compiled", "Compile a sprite first.")
            return
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save Compiled .cam Archive", self.config.builds_dir, "Majesty CAM (*.cam)"
        )
        if not out_path:
            return
        Path(out_path).write_bytes(self._last_cam_bytes)
        QMessageBox.information(self, "Saved", f"Wrote {len(self._last_cam_bytes):,} bytes to:\n{out_path}")

    def _reexport(self, kind: str) -> None:
        if self._source_sprite is None:
            return
        out_dir = QFileDialog.getExistingDirectory(self, "Choose Export Folder", self.config.exports_dir)
        if not out_dir:
            return
        try:
            if kind == "psd":
                res = export_layered_psd(self._source_sprite, out_dir)
            elif kind == "png_seq":
                res = export_png_sequence(self._source_sprite, out_dir)
            else:
                res = export_sprite_sheet(self._source_sprite, out_dir)
            QMessageBox.information(self, "Exported", f"Saved to:\n{res}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))
