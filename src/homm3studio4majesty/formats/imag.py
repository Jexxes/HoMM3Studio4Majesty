"""Majesty Gold HD `IMAG` (v4/v5 multi-set, multi-direction sprite container) reader & writer."""

from __future__ import annotations

import copy
import struct
from dataclasses import dataclass, field

from .tile import parse_tile_header, tile_set_palette

DIRECTION_NAMES = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


@dataclass
class ImagFrameRef:
    dx: int
    dy: int
    tile_id: int
    flags: int = 0

    @property
    def is_shadow(self) -> bool:
        return bool(self.flags & 0x01)

    @property
    def is_position_only(self) -> bool:
        return bool(self.flags & 0x08)


@dataclass
class ImagBlock:
    prefix: bytes
    layers: int
    frames: list[ImagFrameRef]
    trailing: bytes = b""

    @property
    def origin(self) -> tuple[int, int]:
        return struct.unpack_from("<hh", self.prefix, 0)

    @property
    def num_frames(self) -> int:
        return len(self.frames) // max(1, self.layers)

    def get_footprint(self, version: int) -> tuple[int, int, int, int] | None:
        """Return `(x0, y0, x1, y1)` footprint rect if `flags & 1` is set."""
        _nl, _nf, flags = struct.unpack_from("<HHI", self.prefix, 4)
        if not (flags & 1):
            return None
        off = 24 if version >= 5 else 20
        if len(self.prefix) < off + 8:
            return None
        return struct.unpack_from("<4h", self.prefix, off)

    def set_footprint(self, version: int, rect: tuple[int, int, int, int]) -> None:
        """Update the footprint rect `(x0, y0, x1, y1)` in-place (requires `flags & 1`)."""
        _nl, _nf, flags = struct.unpack_from("<HHI", self.prefix, 4)
        if not (flags & 1):
            return
        off = 24 if version >= 5 else 20
        if len(self.prefix) >= off + 8:
            buf = bytearray(self.prefix)
            struct.pack_into("<4h", buf, off, *rect)
            self.prefix = bytes(buf)


@dataclass
class ImagSet:
    set_id: int
    head: bytes  # 64-byte set header
    blocks: list[ImagBlock]
    delay_override: int | None = None

    @property
    def delay_ms(self) -> int:
        if self.delay_override is not None:
            return self.delay_override
        return struct.unpack_from("<i", self.head, 0x1C)[0]

    @delay_ms.setter
    def delay_ms(self, value: int) -> None:
        self.delay_override = int(value)

    @property
    def is_overlay(self) -> bool:
        return self.set_id >= 0x01000000

    @property
    def base_set_id(self) -> int:
        return self.set_id & 0xFFFFFF


@dataclass
class ImagSprite:
    version: int
    header_raw: bytes  # 24 bytes (0x00..0x17)
    sets: list[ImagSet] = field(default_factory=list)

    def get_set(self, set_id: int) -> ImagSet | None:
        for s in self.sets:
            if s.set_id == set_id:
                return s
        return None

    def overlay_sets_for(self, base_set_id: int) -> list[ImagSet]:
        return [s for s in self.sets if s.is_overlay and s.base_set_id == base_set_id]


def split_block(data: bytes, offset: int, version: int) -> tuple[int, int, int]:
    """Return `(frames_start, layers, num_frames)` for a v4/v5 direction block."""
    nl, nf, flags = struct.unpack_from("<HHI", data, offset + 4)
    q = offset + (24 if version >= 5 else 20) + 8 * (flags & 7).bit_count()
    while True:
        npt = struct.unpack_from("<I", data, q)[0]
        q += 4
        if npt == 0:
            break
        q += 8 * npt
    return q, max(1, nl), nf


def read_imag(data: bytes) -> ImagSprite:
    """Parse an `IMAG` v4 or v5 record."""
    version = struct.unpack_from("<I", data, 0)[0]
    if version < 4:
        raise ValueError(f"IMAG version {version} is not supported (expected v4/v5)")
    set_count = struct.unpack_from("<I", data, 0x14)[0]
    set_table = [struct.unpack_from("<II", data, 0x18 + 8 * i) for i in range(set_count)]
    sets: list[ImagSet] = []
    for i, (sid, off) in enumerate(set_table):
        set_end = set_table[i + 1][1] if i + 1 < set_count else len(data)
        dir_count = struct.unpack_from("<I", data, off)[0]
        dir_offs = struct.unpack_from(f"<{dir_count}I", data, off + 0x40)
        blocks: list[ImagBlock] = []
        for k_dir, do in enumerate(dir_offs):
            p = off + do
            blk_end = (off + dir_offs[k_dir + 1]) if (k_dir + 1 < dir_count) else set_end
            q, nl, nf = split_block(data, p, version)
            frames: list[ImagFrameRef] = []
            for k in range(nl * nf):
                dx, dy, packed = struct.unpack_from("<hhI", data, q + 8 * k)
                frames.append(ImagFrameRef(dx, dy, packed & 0xFFFFFF, packed >> 24))
            frames_end = q + 8 * nl * nf
            trailing = bytes(data[frames_end:blk_end]) if blk_end > frames_end else b""
            blocks.append(ImagBlock(bytes(data[p:q]), nl, frames, trailing=trailing))
        sets.append(ImagSet(sid, bytes(data[off : off + 0x40]), blocks))
    return ImagSprite(version, bytes(data[:0x18]), sets)


def write_imag(sprite: ImagSprite) -> bytes:
    """Serialize an `ImagSprite` back into Majesty `IMAG` binary format."""
    n = len(sprite.sets)
    out = bytearray(sprite.header_raw[:0x14]) + struct.pack("<I", n)
    table_pos = len(out)
    out += b"\0" * (8 * n)

    for i, s in enumerate(sprite.sets):
        off = len(out)
        struct.pack_into("<II", out, table_pos + 8 * i, s.set_id, off)
        nd = len(s.blocks)
        head_s = bytearray(s.head)
        struct.pack_into("<I", head_s, 0, nd)
        if s.delay_override is not None:
            struct.pack_into("<i", head_s, 0x1C, s.delay_override)
        out += head_s

        dir_table = len(out)
        out += b"\0" * (4 * nd)
        for k, blk in enumerate(s.blocks):
            struct.pack_into("<I", out, dir_table + 4 * k, len(out) - off)
            prefix = bytearray(blk.prefix)
            nl = max(1, blk.layers)
            struct.pack_into("<HH", prefix, 4, nl, len(blk.frames) // nl)
            out += prefix
            for f in blk.frames:
                out += struct.pack("<hhI", f.dx, f.dy, (f.flags << 24) | (f.tile_id & 0xFFFFFF))
            if blk.trailing:
                out += blk.trailing
    return bytes(out)


def make_default_block_prefix(
    version: int = 4,
    *,
    ox: int = 0,
    oy: int = 0,
    footprint: tuple[int, int, int, int] | None = None,
) -> bytes:
    """Create a valid v4/v5 block prefix (with optional footprint rect and empty polygon list)."""
    flags = 1 if footprint is not None else 0
    buf = bytearray(24 if version >= 5 else 20)
    struct.pack_into("<hhHHI", buf, 0, ox, oy, 1, 1, flags)
    if footprint is not None:
        buf += struct.pack("<4h", *footprint)
    buf += struct.pack("<I", 0)  # terminator for polygon loops
    return bytes(buf)


def make_default_set_head(num_dirs: int = 1, delay_ms: int = 100) -> bytes:
    """Create a 64-byte set header with `num_dirs` and `delay_ms`."""
    head = bytearray(64)
    struct.pack_into("<I", head, 0, num_dirs)
    struct.pack_into("<i", head, 0x1C, delay_ms)
    return bytes(head)


def make_default_imag_header(version: int = 4) -> bytes:
    """Create a 24-byte `IMAG` v4/v5 header."""
    hdr = bytearray(24)
    struct.pack_into("<I", hdr, 0, version)
    return bytes(hdr)


def merge_bundles(
    bundles: list[dict],
    *,
    tile_name: str = "H3",
) -> list[tuple[str, list[tuple[int | str, str, bytes]]]]:
    """Merge independent sprite bundles into `.cam` sections (`IMAG`, `TILE`, `SPLT`).

    Each bundle is a dict:
        {
            "imags": [(ident_4char, name, ImagSprite), ...],
            "tiles": [tile_bytes, ...],
            "pals": [splt_bytes, ...],
        }
    Tile and palette indices are offset cleanly without mutating the input sprites.
    Position-only keyframes (`flags & 0x08`) are left untouched.
    """
    imags: list[tuple[int | str, str, bytes]] = []
    tiles: list[bytes] = []
    pals: list[bytes] = []

    for bundle in bundles:
        t0, p0 = len(tiles), len(pals)
        pals.extend(bundle["pals"])
        for t in bundle["tiles"]:
            th = parse_tile_header(t)
            tiles.append(tile_set_palette(t, th.pal + p0))
        for ident, name, sprite in bundle["imags"]:
            cloned = copy.deepcopy(sprite)
            for s in cloned.sets:
                for blk in s.blocks:
                    for f in blk.frames:
                        if not f.is_position_only:
                            f.tile_id += t0
            imags.append((ident, name, write_imag(cloned)))

    return [
        ("IMAG", imags),
        ("TILE", [(i, tile_name, t) for i, t in enumerate(tiles)]),
        ("SPLT", [(i, "", p) for i, p in enumerate(pals)]),
    ]
