"""Byte-exact Majesty `.cam`, `IMAG`, `TILE`, `SPLT`, and `.q` template round-trip tests."""

from pathlib import Path

import pytest

from homm3studio4majesty.config import StudioConfig
from homm3studio4majesty.formats.cam import CamArchive, build_cam_bytes
from homm3studio4majesty.formats.imag import read_imag, write_imag
from homm3studio4majesty.formats.q_template import patch_q_entry_name, read_q_entry_name
from homm3studio4majesty.formats.tile import (
    decode_splt,
    decode_tile_indices,
    encode_raw_tile,
    encode_rle_tile,
    encode_splt,
)

CFG = StudioConfig.load()
KROLM_CAM = Path(CFG.majesty_dir) / "SDK" / "Example" / "Data" / "WrathOfKrolm_maindata.cam"
MAIN_CAM = CFG.data_dir / "maindata.cam"
MX_MAIN_CAM = CFG.data_mx_dir / "mx_maindata.cam"


@pytest.mark.skipif(not KROLM_CAM.exists(), reason="SDK WrathOfKrolm_maindata.cam not found")
def test_krolm_cam_byte_identical_roundtrip() -> None:
    original = KROLM_CAM.read_bytes()
    cam = CamArchive(original)

    assert cam.numbered_flags.get("IMAG") == 0
    assert cam.numbered_flags.get("TILE") == 1
    assert cam.numbered_flags.get("SPLT") == 1

    rebuilt_sections = []
    for tag, entries in cam.sections.items():
        ents = []
        for e in entries:
            ident = e.id_int if e.numbered else e.id_str
            blob = cam.data[e.offset : e.offset + e.size]
            if tag == "IMAG":
                blob = write_imag(read_imag(blob))
            ents.append((ident, e.name, blob))
        rebuilt_sections.append((tag, ents))

    rebuilt = build_cam_bytes(rebuilt_sections)
    assert rebuilt == original


@pytest.mark.skipif(not MAIN_CAM.exists(), reason="Majesty Data/maindata.cam not found")
def test_maindata_building_and_unit_imag_tile_roundtrip() -> None:
    cam = CamArchive(MAIN_CAM)

    # Goblin Camp building (BBH1) and Warrior unit (AVL1)
    for imag_id in ("BBH1", "AVL1"):
        raw = cam.find("IMAG", imag_id)
        spr = read_imag(raw)
        assert write_imag(spr) == raw

    # Verify BBH1 footprint rect exists
    bbh1 = read_imag(cam.find("IMAG", "BBH1"))
    set208 = bbh1.get_set(208)
    assert set208 is not None
    fp = set208.blocks[0].get_footprint(bbh1.version)
    assert fp is not None and fp[2] > fp[0] and fp[3] > fp[1]

    # Verify TILE RLE & raw encode round-trip on first 20 tiles
    for i in range(min(20, len(cam.entries("TILE")))):
        t_raw = cam.get_by_index("TILE", i)
        hdr, idx, mask = decode_tile_indices(t_raw)
        if hdr.tile_type == 3:
            re_t = encode_rle_tile(
                hdr.w, hdr.h, idx, mask, hdr.hx, hdr.hy, hdr.pal, n=hdr.n, stride=hdr.stride, flags=hdr.flags
            )
            _, idx2, mask2 = decode_tile_indices(re_t)
            assert (idx2 == idx).all() and (mask2 == mask).all()
        elif hdr.tile_type == 1:
            re_t = encode_raw_tile(hdr.w, hdr.h, idx, hdr.pal, hx=hdr.hx, hy=hdr.hy, flags=hdr.flags)
            _, idx2, mask2 = decode_tile_indices(re_t)
            assert (idx2 == idx).all() and (mask2 == mask).all()

    # Verify SPLT encode/decode
    splt_bytes = encode_splt([(10, 20, 30), (200, 150, 50)])
    pal = decode_splt(splt_bytes)
    assert tuple(pal[0]) == (10, 20, 30)
    assert tuple(pal[247]) == (0, 255, 0)
    assert tuple(pal[255]) == (255, 0, 255)


def test_q_template_header_patch() -> None:
    fake_q = b"RGMx\x00\x00\x00\x00RGMx\x00\x00\x00\x00fertile_plain\x00rest_of_file"
    assert read_q_entry_name(fake_q) == "fertile_plain"
    patched = patch_q_entry_name(fake_q, "HOMM3_QUEST01")
    assert read_q_entry_name(patched) == "HOMM3_QUEST01"
    assert len(patched) == len(fake_q)
    shorter = patch_q_entry_name(fake_q, "SHORT")
    assert read_q_entry_name(shorter) == "SHORT"
    assert shorter.endswith(b"SHORT\x00rest_of_file")
    with pytest.raises(ValueError):
        patch_q_entry_name(fake_q, "WAY_TOO_LONG_ENTRY_NAME")


ADDINTERFACE_CAM = CFG.data_dir / "addinterface.cam"
ADDINTERFACE_SE_CAM = CFG.data_dir / "addinterface_se.cam"


@pytest.mark.skipif(not ADDINTERFACE_CAM.exists(), reason="Majesty Data/addinterface.cam not found")
def test_addinterface_inline_palette_and_tile_type2_decode() -> None:
    import numpy as np
    from homm3studio4majesty.art.sprite_model import load_from_cam

    cam = CamArchive(ADDINTERFACE_CAM)
    for imag_id in ("DX00", "DXS0"):
        spr = load_from_cam(cam, imag_id)
        assert spr.sets
        assert spr.palette_rgb is not None
        assert spr.palette_rgb.shape == (256, 3)
        fr = spr.first_frame()
        assert fr is not None
        assert np.any(fr.picture[:, :, 3] >= 128)

    if ADDINTERFACE_SE_CAM.exists():
        cam_se = CamArchive(ADDINTERFACE_SE_CAM)
        for e in cam_se.entries("IMAG"):
            spr = load_from_cam(cam_se, e.id_str)
            assert spr.sets
            assert spr.palette_rgb is not None
            assert spr.palette_rgb.shape == (256, 3)
            fr = spr.first_frame()
            assert fr is not None
            assert np.any(fr.picture[:, :, 3] >= 128)
