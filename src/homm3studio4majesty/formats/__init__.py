"""Clean-room binary format readers and writers for Majesty Gold HD and HoMM3."""

from .cam import CamArchive, CamEntry, write_cam
from .h3_def import H3Def
from .h3_lod import H3Lod
from .h3_pak import H3Pak
from .imag import ImagBlock, ImagSet, ImagSprite, merge_bundles, read_imag, write_imag
from .q_template import patch_q_entry_name, read_q_entry_name
from .setnames import SetNameTable, load_set_names
from .tile import (
    EFFECT_KEY_START,
    MAX_PALETTE_COLORS,
    SHADOW_INDEX,
    TileHeader,
    decode_splt,
    decode_tile_indices,
    decode_tile_rgba,
    encode_raw_tile,
    encode_rle_tile,
    encode_splt,
    parse_tile_header,
    tile_set_palette,
)

__all__ = [
    "CamArchive",
    "CamEntry",
    "write_cam",
    "TileHeader",
    "MAX_PALETTE_COLORS",
    "EFFECT_KEY_START",
    "SHADOW_INDEX",
    "parse_tile_header",
    "tile_set_palette",
    "decode_splt",
    "encode_splt",
    "decode_tile_indices",
    "decode_tile_rgba",
    "encode_raw_tile",
    "encode_rle_tile",
    "ImagBlock",
    "ImagSet",
    "ImagSprite",
    "read_imag",
    "write_imag",
    "merge_bundles",
    "H3Lod",
    "H3Def",
    "H3Pak",
    "read_q_entry_name",
    "patch_q_entry_name",
    "SetNameTable",
    "load_set_names",
]
