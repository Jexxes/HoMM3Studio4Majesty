"""Full round-trip tests for PNG Sequences, Sprite Sheets + JSON, Layered PSDs,
247-color Majesty `.cam` compilation, and headless PySide6 GUI construction.
"""

import os
from pathlib import Path

import numpy as np

from homm3studio4majesty.art.exporters import export_layered_psd, export_png_sequence, export_sprite_sheet
from homm3studio4majesty.art.importers import import_layered_psd, import_png_sequence, import_sprite_sheet
from homm3studio4majesty.art.quantize import compile_unified_sprite_to_bundle
from homm3studio4majesty.art.sprite_model import (
    AnimationDir,
    AnimationSet,
    SpriteFrame,
    UnifiedSprite,
    load_from_cam,
)
from homm3studio4majesty.formats.cam import CamArchive, build_cam_bytes
from homm3studio4majesty.formats.imag import merge_bundles


def _make_synthetic_sprite() -> UnifiedSprite:
    frames = []
    for idx in range(2):
        pic = np.zeros((48, 64, 4), dtype=np.uint8)
        pic[8:36, 12 + idx * 4 : 44 + idx * 4] = (200, 90 + idx * 40, 40, 255)
        pic[14:28, 20:36] = (40, 140, 220, 255)
        shad = np.zeros((48, 64), dtype=np.uint8)
        shad[36:44, 16:48] = 128
        ov = np.zeros((48, 64, 4), dtype=np.uint8)
        ov[4:12, 24:32] = (255, 220, 40, 255)
        frames.append(SpriteFrame(picture=pic, shadow=shad, hx=32, hy=40, overlay=ov, name=f"f{idx}"))

    return UnifiedSprite(
        name="TestTower",
        source_kind="imported",
        imag_id="HT01",
        sets=[
            AnimationSet(
                set_id=208,
                name="Inactive (208)",
                delay_ms=120,
                directions=[AnimationDir(0, "Dir0", frames, footprint=(-24, -10, 24, 8))],
            )
        ],
    )


def _assert_roundtrip_cam(sprite: UnifiedSprite, *, expect_overlay: bool = True) -> None:
    bundle = compile_unified_sprite_to_bundle(sprite, imag_id="HT01", max_colors=247)
    cam_bytes = build_cam_bytes(merge_bundles([bundle]))
    cam = CamArchive(cam_bytes)
    assert cam.numbered_flags["TILE"] == 1
    assert cam.numbered_flags["SPLT"] == 1

    decoded = load_from_cam(cam, "HT01")
    assert len(decoded.sets) == 1
    d = decoded.sets[0].directions[0]
    assert d.footprint == (-24, -10, 24, 8)
    assert len(d.frames) == 2
    fr0 = d.frames[0]
    assert np.any(fr0.picture[:, :, 3] == 255)
    assert np.any(fr0.shadow > 0)
    if expect_overlay:
        assert fr0.overlay is not None and np.any(fr0.overlay[:, :, 3] == 255)


def test_png_sequence_roundtrip(tmp_path: Path) -> None:
    spr = _make_synthetic_sprite()
    manifest = export_png_sequence(spr, tmp_path, separate_passes=True)
    reimported = import_png_sequence(manifest)
    assert len(reimported.sets[0].directions[0].frames) == 2
    assert reimported.sets[0].directions[0].footprint == (-24, -10, 24, 8)
    assert reimported.sets[0].directions[0].frames[0].hx == 32
    _assert_roundtrip_cam(reimported)


def test_sprite_sheet_roundtrip(tmp_path: Path) -> None:
    spr = _make_synthetic_sprite()
    json_path = export_sprite_sheet(spr, tmp_path, separate_passes=True)
    reimported = import_sprite_sheet(json_path)
    assert len(reimported.sets[0].directions[0].frames) == 2
    assert reimported.sets[0].directions[0].footprint == (-24, -10, 24, 8)
    _assert_roundtrip_cam(reimported)


def test_layered_psd_roundtrip(tmp_path: Path) -> None:
    spr = _make_synthetic_sprite()
    manifest = export_layered_psd(spr, tmp_path, include_guides=True)
    reimported = import_layered_psd(manifest)
    assert len(reimported.sets[0].directions[0].frames) == 2
    fr0 = reimported.sets[0].directions[0].frames[0]
    assert np.any(fr0.picture[:, :, 3] == 255)
    assert np.any(fr0.shadow > 0)
    assert fr0.overlay is not None and np.any(fr0.overlay[:, :, 3] == 255)
    # Guides layer must NOT bleed into picture
    assert fr0.picture[40, 32, 3] == 0
    _assert_roundtrip_cam(reimported)


def test_ai_generated_opaque_upscaled_sheet_replacement(tmp_path: Path) -> None:
    """Simulate exporting AH17_sheet (.png + _shadow.png + .json), generating a 2x upscaled
    opaque-black-background sheet (like Gemini_Generated_Image.png) with dark interior details,
    and importing the PNG directly!
    """
    from PIL import Image

    spr = _make_synthetic_sprite()
    json_path = export_sprite_sheet(spr, tmp_path, separate_passes=True)

    # Load exported sheet, composite over solid near-black RGB(8, 8, 10), add a dark interior spot, and upscale 2x
    orig_sheet = np.asarray(Image.open(tmp_path / "TestTower_sheet.png").convert("RGBA"), dtype=np.uint8)
    sh, sw = orig_sheet.shape[:2]
    opaque_rgb = np.zeros((sh, sw, 3), dtype=np.uint8)
    opaque_rgb[:, :] = (8, 8, 10)
    fg = orig_sheet[:, :, 3] > 128
    opaque_rgb[fg] = orig_sheet[fg, :3]

    # Put a dark interior pixel (8, 8, 10) completely enclosed inside frame 0's opaque armor box
    # In frame 0 (padded at x=2, y=2), armor spans [8:36, 12:44] -> sheet coords [10:38, 14:46]
    opaque_rgb[22:26, 26:30] = (8, 8, 10)

    upscaled = Image.fromarray(opaque_rgb, mode="RGB").resize((sw * 2, sh * 2), Image.Resampling.NEAREST)
    gemini_png = tmp_path / "Gemini_Generated_Image_test.png"
    upscaled.save(gemini_png)

    # Import directly by passing the PNG path (auto-pairs with TestTower_sheet.json!)
    reimported = import_sprite_sheet(gemini_png)
    assert len(reimported.sets) == 1
    frames = reimported.sets[0].directions[0].frames
    assert len(frames) == 2

    fr0 = frames[0]
    # Border pixel (0, 0) must be transparent (solid black background removed!)
    assert fr0.picture[0, 0, 3] == 0
    # Enclosed dark interior pixel at (21, 25) must STILL BE OPAQUE (protected by border flood-fill!)
    assert fr0.picture[21, 25, 3] == 255
    # Original shadow pass from TestTower_sheet_shadow.png must still be preserved!
    assert np.any(fr0.shadow > 0)
    _assert_roundtrip_cam(reimported, expect_overlay=False)


def test_pyside6_mainwindow_headless_smoke() -> None:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication

    from homm3studio4majesty.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    assert win.tabs.count() == 8
    assert win.quest_editor_panel.qname_edit.text() == win.project.quest_name
    win.roundtrip_panel.load_sprite(_make_synthetic_sprite())
    assert win.roundtrip_panel._compiled_sprite is not None
    # Select Hero in Tab 4 and verify hero controls become visible
    hero_row = next(i for i, u in enumerate(win.project.units) if u.kind == "hero")
    win.units_panel.list_w.setCurrentRow(hero_row)
    assert win.units_panel.hero_grp.isHidden() is False
    # If local HoMM3 data is readable, Tabs 3, 4, 5 & 6 must auto-populate their preview canvas on startup
    if Path(win.config.homm3_data_dir, "H3sprite.lod").exists():
        try:
            with open(Path(win.config.homm3_data_dir, "H3sprite.lod"), "rb") as f:
                f.read(4)
            assert win.buildings_panel.canvas._frame is not None
            assert win.units_panel.canvas._frame is not None
            assert win.items_panel.canvas._frame is not None
            assert win.spells_panel.canvas._frame is not None
        except OSError:
            pass
    win.close()
    app.processEvents()
