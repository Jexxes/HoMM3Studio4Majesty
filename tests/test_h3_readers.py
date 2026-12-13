"""Tests for HoMM3 Complete (.lod/.def) and HD Edition (.pak) readers."""

import struct
import zlib
from pathlib import Path

import numpy as np
import pytest

from homm3studio4majesty.art.sprite_model import load_from_def, load_from_pak
from homm3studio4majesty.config import StudioConfig
from homm3studio4majesty.formats.h3_def import H3Def
from homm3studio4majesty.formats.h3_lod import H3Lod
from homm3studio4majesty.formats.h3_pak import H3Pak

CFG = StudioConfig.load()
H3_SPR = Path(CFG.homm3_data_dir) / "H3sprite.lod" if CFG.homm3_data_dir else Path("__missing__")
HD_PAK = (
    Path(CFG.homm3_hd_data_dir) / "sprite_DXT_com_x3.pak"
    if CFG.homm3_hd_data_dir
    else Path("__missing__")
)


def _can_read(p: Path) -> bool:
    try:
        with p.open("rb") as f:
            f.read(4)
        return True
    except OSError:
        return False


def test_synthetic_lod_and_def_fmt0_and_hole_fill(tmp_path: Path) -> None:
    """Self-contained synthetic .lod + .def (format 0) test that runs even without HoMM3 installed."""
    # Build a 4x4 format-0 DEF with opaque color 8, shadow 4, and index-5 flag hole
    w, h = 4, 4
    pal = bytearray(256 * 3)
    pal[8 * 3 : 8 * 3 + 3] = bytes((210, 120, 60))
    pixels = bytes(
        [
            8, 8, 8, 8,
            8, 5, 8, 8,
            8, 8, 8, 4,
            0, 4, 4, 0,
        ]
    )
    frame_off = 16 + 768 + 16 + 13 + 4
    def_bytes = bytearray()
    def_bytes += struct.pack("<4I", 0x43, w, h, 1)
    def_bytes += pal
    def_bytes += struct.pack("<2I", 0, 1) + b"\0" * 8
    def_bytes += b"frame0".ljust(13, b"\0")
    def_bytes += struct.pack("<I", frame_off)
    def_bytes += struct.pack("<6I2i", len(pixels), 0, w, h, w, h, 0, 0) + pixels

    # Wrap in a zlib-compressed .lod archive
    comp = zlib.compress(bytes(def_bytes))
    data_off = 0x5C + 32
    lod_bytes = (
        b"LOD\0"
        + struct.pack("<2I", 200, 1)
        + b"\0" * 80
        + b"TEST.DEF".ljust(16, b"\0")
        + struct.pack("<4I", data_off, len(def_bytes), 0, len(comp))
        + comp
    )
    lod_path = tmp_path / "test.lod"
    lod_path.write_bytes(lod_bytes)

    lod = H3Lod(lod_path)
    assert lod.has("test.def")
    d = H3Def(lod.read("TEST.DEF"))
    spr = load_from_def(d, "TEST", fill_selection_holes=True)
    fr = spr.first_frame()
    assert fr is not None
    # Index-5 hole at (1, 1) should be filled from surrounding color 8
    assert tuple(fr.picture[1, 1]) == (210, 120, 60, 255)
    # Shadow pixel at (2, 3) should have shadow alpha 128
    assert int(fr.shadow[2, 3]) == 128


@pytest.mark.skipif(not _can_read(H3_SPR), reason="Local HoMM3 Complete H3sprite.lod not readable")
def test_homm3_lod_and_def_decoding() -> None:
    lod = H3Lod(H3_SPR)
    assert lod.has("AH00_.def")
    assert lod.has("AVCDUNG0.def")

    hero_def = H3Def(lod.read("AH00_.def"))
    hero = load_from_def(hero_def, "AH00_", expand_map_hero_8dir=True)
    assert len(hero.sets) == 2
    assert [s.set_id for s in hero.sets] == [8, 1]
    assert len(hero.sets[1].directions) == 8
    assert len(hero.sets[1].directions[0].frames) == 8

    town_def = H3Def(lod.read("AVCDUNG0.def"))
    town = load_from_def(town_def, "AVCDUNG0", fill_selection_holes=True)
    fr = town.first_frame()
    assert fr is not None
    assert np.any(fr.picture[:, :, 3] == 255)
    assert np.any(fr.shadow > 0)


@pytest.mark.skipif(not _can_read(HD_PAK), reason="Local HoMM3 HD Edition .pak not readable")
def test_homm3_hd_pak_decoding() -> None:
    pak = H3Pak(HD_PAK)
    try:
        names = pak.names()
        assert len(names) > 100
        spr = load_from_pak(pak, names[0])
        fr = spr.first_frame()
        assert fr is not None and fr.width > 0 and fr.height > 0
    finally:
        pak.close()


def test_h3_sprite_catalog_categorization() -> None:
    from homm3studio4majesty.formats.h3_catalog import (
        classify_h3_sprite,
        classify_majesty_imag,
        format_h3_display_label,
    )

    for i in range(18):
        cat, label = classify_h3_sprite(f"AH{i:02d}_.def")
        assert cat == "Map Heroes (AH)"
        assert label
    assert classify_h3_sprite("AH17_.def") == ("Map Heroes (AH)", "Conflux Elementalist")
    assert classify_h3_sprite("CH17.def") == ("Combat Heroes (CH)", "Conflux Elementalist (Combat)")
    assert classify_h3_sprite("AVChforZ.def") == ("Towns & Castles (AVC)", "Conflux")
    assert classify_h3_sprite("AVCCASZ0.def") == ("Towns & Castles (AVC)", "Castle")
    assert classify_h3_sprite("AVA0098.def") == ("Artifacts (AVA)", "Boots of Speed")
    assert classify_h3_sprite("C03SPA1.def") == ("Spells & Effects", "Lightning Hit Sparks")
    assert classify_h3_sprite("C04SPE0.def") == ("Spells & Effects", "Death Ripple")
    assert classify_h3_sprite("CCAVLR.def")[0] == "Combat Creatures"
    assert classify_h3_sprite("AVGcavl0.def")[0] == "Map Buildings & Dwellings"
    assert classify_h3_sprite("AVWdrag0.def")[0] == "Map Monsters (AVW)"
    assert classify_h3_sprite("AVLtr1.def")[0] == "Landscape & Resources"
    # Extensionless HD .pak names
    assert classify_h3_sprite("AVCDUNZ0") == ("Towns & Castles (AVC)", "Dungeon")
    assert classify_h3_sprite("AH10_") == ("Map Heroes (AH)", "Dungeon Overlord")
    assert "Conflux Elementalist" in format_h3_display_label("AH17_.def")

    assert classify_majesty_imag("ABV1") == "Buildings & Lairs"
    assert classify_majesty_imag("AVL1") == "Heroes & Monsters"
    assert classify_majesty_imag("WRC2") == "Spells & Effects"
    assert classify_majesty_imag("DX00") == "UI & Other"
