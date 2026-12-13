"""Majesty Gold HD `TILE` (raw/RLE 8-bit sprites) and `SPLT` (256-color palette) codecs.

Palette conventions:
- Indices `0..246` (max 247): ordinary opaque RGB colors.
- Indices `247..254`: `(0, 255, 0)` green effect-edge key colors.
- Index `255`: `(255, 0, 255)` magenta shadow key.
- RLE runs MUST NEVER mix key indices (`>= 247`) with ordinary indices (`< 247`).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

TILE_HEADER_SIZE = 26
MAX_PALETTE_COLORS = 247
EFFECT_KEY_START = 247
SHADOW_INDEX = 255

SPLT_HEADER = b"\x00\x00\x00\x01\x00\x00\x00\x00"


@dataclass(frozen=True)
class TileHeader:
    tile_type: int  # 1 = raw, 3 = RLE
    h: int
    w: int
    stride: int
    flags: int
    hx: int
    hy: int
    n: int
    f16: int
    inline: int
    pal: int


def parse_tile_header(data: bytes) -> TileHeader:
    ty, h, w, stride, flags, hx, hy, n, f16, _u18, inline, pal = struct.unpack_from(
        "<4HH2h4HI", data, 0
    )
    return TileHeader(ty, h, w, stride, flags, hx, hy, n, f16, inline, pal)


def decode_inline_palette(data: bytes, hdr: TileHeader) -> np.ndarray | None:
    """Decode a tile's inline `SPLT` palette if `hdr.inline == 1` and bounds are valid."""
    if hdr.inline == 1 and hdr.pal + 8 + 256 * 4 <= len(data):
        return decode_splt(data[hdr.pal :])
    return None


def tile_set_palette(data: bytes, pal: int) -> bytes:
    buf = bytearray(data)
    struct.pack_into("<H", buf, 22, pal)
    return bytes(buf)


def decode_splt(data: bytes) -> np.ndarray:
    """Decode an `SPLT` record to an `(256, 3)` uint8 RGB NumPy array."""
    if len(data) < 8 + 256 * 4:
        raise ValueError(f"SPLT record too short: {len(data)} bytes")
    arr = np.frombuffer(data, dtype=np.uint8, offset=8, count=256 * 4).reshape(256, 4)
    return arr[:, :3].copy()


def encode_splt(colors: list[tuple[int, int, int]]) -> bytes:
    """Encode up to 247 `(R, G, B)` tuples into a Majesty `SPLT` record."""
    if len(colors) > MAX_PALETTE_COLORS:
        raise ValueError(f"Majesty palette supports at most {MAX_PALETTE_COLORS} colors, got {len(colors)}")
    entries = (
        list(colors)
        + [(0, 0, 0)] * (MAX_PALETTE_COLORS - len(colors))
        + [(0, 255, 0)] * 8
        + [(255, 0, 255)]
    )
    return SPLT_HEADER + b"".join(bytes((r, g, b, 0)) for r, g, b in entries)


def decode_tile_indices(data: bytes) -> tuple[TileHeader, np.ndarray, np.ndarray]:
    """Decode an 8-bit `TILE` into `(header, indices[h, w], mask[h, w])` uint8 arrays.

    `mask` is 1 where a pixel is present and 0 where transparent.
    """
    hdr = parse_tile_header(data)
    w, h = hdr.w, hdr.h
    idx = np.zeros((h, w), dtype=np.uint8)
    mask = np.zeros((h, w), dtype=np.uint8)
    d = TILE_HEADER_SIZE

    if hdr.tile_type in (1, 2):
        stride = hdr.stride or w
        for y in range(h):
            row_start = d + y * stride
            idx[y, :] = np.frombuffer(data, dtype=np.uint8, offset=row_start, count=w)
        mask[:, :] = 1
        return hdr, idx, mask

    if hdr.tile_type != 3:
        raise ValueError(f"Unsupported Majesty TILE type: {hdr.tile_type}")

    row_offs = struct.unpack_from(f"<{h}I", data, d)
    for y in range(h):
        p = d + row_offs[y]
        while True:
            end_x, count_flag = struct.unpack_from("<HH", data, p)
            p += 4
            is_last = count_flag & 0x8000
            count = count_flag & 0x7FFF
            if count:
                start_x = end_x - count
                idx[y, start_x:end_x] = np.frombuffer(data, dtype=np.uint8, offset=p, count=count)
                mask[y, start_x:end_x] = 1
                p += count
            if is_last:
                break
    return hdr, idx, mask


def decode_tile_rgba(
    data: bytes,
    palette_rgb: np.ndarray,
    *,
    shadow_alpha: int = 128,
    as_shadow_layer: bool = False,
) -> tuple[TileHeader, np.ndarray, np.ndarray]:
    """Decode a `TILE` + `SPLT` palette into `(header, picture_rgba[h,w,4], shadow_mask[h,w])`.

    - `picture_rgba`: opaque pixels (indices 0..246) have alpha 255; shadow pixels (255) and
      transparent pixels have alpha 0 in `picture_rgba` (unless `as_shadow_layer` is True, in
      which case all present pixels go into `shadow_mask`).
    - `shadow_mask`: uint8 array where shadow pixels have value `shadow_alpha` (0 elsewhere).
    """
    hdr, idx, mask = decode_tile_indices(data)
    h, w = hdr.h, hdr.w
    pic = np.zeros((h, w, 4), dtype=np.uint8)
    shad = np.zeros((h, w), dtype=np.uint8)

    if as_shadow_layer:
        shad[mask == 1] = shadow_alpha
        return hdr, pic, shad

    present = mask == 1
    is_shadow = present & (idx == SHADOW_INDEX)
    is_opaque = present & (idx < EFFECT_KEY_START)

    if np.any(is_opaque):
        pic[is_opaque, :3] = palette_rgb[idx[is_opaque]]
        pic[is_opaque, 3] = 255
    if np.any(is_shadow):
        shad[is_shadow] = shadow_alpha

    return hdr, pic, shad


def encode_rle_tile(
    w: int,
    h: int,
    indices: bytes | bytearray | np.ndarray,
    mask: bytes | bytearray | np.ndarray,
    hx: int,
    hy: int,
    pal: int,
    *,
    n: int = 7,
    stride: int | None = None,
    flags: int = 0x20,
) -> bytes:
    """Encode an 8-bit indexed image + presence mask into a type-3 RLE `TILE`.

    Strictly splits runs so key colors (`>= 247`) never mix with ordinary colors (`< 247`).
    """
    idx_bytes = indices.tobytes() if isinstance(indices, np.ndarray) else bytes(indices)
    mask_bytes = mask.tobytes() if isinstance(mask, np.ndarray) else bytes(mask)

    rows: list[bytes] = []
    for y in range(h):
        row_off = y * w
        runs: list[tuple[int, int]] = []
        x = 0
        while x < w:
            if not mask_bytes[row_off + x]:
                x += 1
                continue
            start = x
            is_key = idx_bytes[row_off + x] >= EFFECT_KEY_START
            while (
                x < w
                and mask_bytes[row_off + x]
                and (idx_bytes[row_off + x] >= EFFECT_KEY_START) == is_key
            ):
                x += 1
            runs.append((start, x))

        if not runs:
            rows.append(struct.pack("<HH", 0, 0x8000))
            continue

        row_buf = bytearray()
        last_idx = len(runs) - 1
        for k, (s, e) in enumerate(runs):
            count_flag = (e - s) | (0x8000 if k == last_idx else 0)
            row_buf += struct.pack("<HH", e, count_flag)
            row_buf += idx_bytes[row_off + s : row_off + e]
        rows.append(bytes(row_buf))

    offs: list[int] = []
    pos = 4 * h
    for r in rows:
        offs.append(pos)
        pos += len(r)

    hdr = struct.pack(
        "<4HH2h6H",
        3,
        h,
        w,
        w if stride is None else stride,
        flags,
        hx,
        hy,
        n,
        0,
        0,
        0,
        pal,
        0,
    )
    return hdr + struct.pack(f"<{h}I", *offs) + b"".join(rows)


def encode_raw_tile(
    w: int,
    h: int,
    indices: bytes | bytearray | np.ndarray,
    pal: int,
    *,
    hx: int = 0,
    hy: int = 0,
    flags: int = 0x20,
) -> bytes:
    """Encode an 8-bit indexed image into a type-1 raw `TILE` (e.g., 100x100 interface icons)."""
    idx_bytes = indices.tobytes() if isinstance(indices, np.ndarray) else bytes(indices)
    hdr = struct.pack("<4HH2h6H", 1, h, w, w, flags, hx, hy, 0, 0xFF, 0, 0, pal, 0)
    return hdr + idx_bytes
