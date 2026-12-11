"""Read-only reader for Heroes III HD Edition (Ubisoft) `.pak` archives with fast NumPy DXT1/DXT5 decoding."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class PakEntry:
    name: str
    offset: int
    text_size: int
    sheet_count: int
    total_sheet_bytes: int
    sheet_sizes: tuple[int, ...]
    sheet_info: tuple[int, ...]


def decode_dds_rgba(dds: bytes) -> np.ndarray:
    """Decode a DDS texture (`DXT1`, `DXT5`, or 32-bit BGRA) to an `(h, w, 4)` uint8 RGBA array."""
    h, w = struct.unpack_from("<2I", dds, 12)
    fourcc = dds[84:88]
    raw = np.frombuffer(dds, dtype=np.uint8, offset=128)

    if fourcc not in (b"DXT1", b"DXT5"):
        bgra = raw[: h * w * 4].reshape(h, w, 4)
        rgba = np.empty_like(bgra)
        rgba[:, :, 0] = bgra[:, :, 2]
        rgba[:, :, 1] = bgra[:, :, 1]
        rgba[:, :, 2] = bgra[:, :, 0]
        rgba[:, :, 3] = bgra[:, :, 3]
        return rgba

    bw = (w + 3) // 4
    bh = (h + 3) // 4
    n_blocks = bw * bh
    is_dxt5 = fourcc == b"DXT5"
    bsize = 16 if is_dxt5 else 8
    blocks = raw[: n_blocks * bsize].reshape(n_blocks, bsize)

    if is_dxt5:
        a0 = blocks[:, 0].astype(np.int32)
        a1 = blocks[:, 1].astype(np.int32)
        ab = blocks[:, 2:8].astype(np.uint64)
        abits = (
            ab[:, 0]
            | (ab[:, 1] << 8)
            | (ab[:, 2] << 16)
            | (ab[:, 3] << 24)
            | (ab[:, 4] << 32)
            | (ab[:, 5] << 40)
        )
        alut = np.zeros((n_blocks, 8), dtype=np.uint8)
        alut[:, 0] = a0
        alut[:, 1] = a1
        gt = a0 > a1
        for i in range(6):
            val_gt = ((6 - i) * a0 + (1 + i) * a1) // 7
            if i < 4:
                val_le = ((4 - i) * a0 + (1 + i) * a1) // 5
            elif i == 4:
                val_le = np.zeros_like(a0)
            else:
                val_le = np.full_like(a0, 255)
            alut[:, 2 + i] = np.where(gt, val_gt, val_le).astype(np.uint8)
        cblocks = blocks[:, 8:16]
    else:
        cblocks = blocks

    c0 = cblocks[:, 0].astype(np.uint16) | (cblocks[:, 1].astype(np.uint16) << 8)
    c1 = cblocks[:, 2].astype(np.uint16) | (cblocks[:, 3].astype(np.uint16) << 8)
    cbits = (
        cblocks[:, 4].astype(np.uint32)
        | (cblocks[:, 5].astype(np.uint32) << 8)
        | (cblocks[:, 6].astype(np.uint32) << 16)
        | (cblocks[:, 7].astype(np.uint32) << 24)
    )

    r0 = (((c0 >> 11) & 31) * 255 // 31).astype(np.int32)
    g0 = (((c0 >> 5) & 63) * 255 // 63).astype(np.int32)
    b0 = ((c0 & 31) * 255 // 31).astype(np.int32)
    r1 = (((c1 >> 11) & 31) * 255 // 31).astype(np.int32)
    g1 = (((c1 >> 5) & 63) * 255 // 63).astype(np.int32)
    b1 = ((c1 & 31) * 255 // 31).astype(np.int32)

    opaque4 = (c0 > c1) | is_dxt5
    clut = np.zeros((n_blocks, 4, 4), dtype=np.uint8)
    clut[:, 0, 0], clut[:, 0, 1], clut[:, 0, 2], clut[:, 0, 3] = r0, g0, b0, 255
    clut[:, 1, 0], clut[:, 1, 1], clut[:, 1, 2], clut[:, 1, 3] = r1, g1, b1, 255
    clut[:, 2, 0] = np.where(opaque4, (2 * r0 + r1) // 3, (r0 + r1) // 2)
    clut[:, 2, 1] = np.where(opaque4, (2 * g0 + g1) // 3, (g0 + g1) // 2)
    clut[:, 2, 2] = np.where(opaque4, (2 * b0 + b1) // 3, (b0 + b1) // 2)
    clut[:, 2, 3] = 255
    clut[:, 3, 0] = np.where(opaque4, (r0 + 2 * r1) // 3, 0)
    clut[:, 3, 1] = np.where(opaque4, (g0 + 2 * g1) // 3, 0)
    clut[:, 3, 2] = np.where(opaque4, (b0 + 2 * b1) // 3, 0)
    clut[:, 3, 3] = np.where(opaque4, 255, 0)

    shifts2 = np.arange(0, 32, 2, dtype=np.uint32)
    cidx = ((cbits[:, None] >> shifts2[None, :]) & 3).astype(np.intp)
    bidx = np.arange(n_blocks)[:, None]
    pixels = clut[bidx, cidx]  # (n_blocks, 16, 4)

    if is_dxt5:
        shifts3 = np.arange(0, 48, 3, dtype=np.uint64)
        aidx = ((abits[:, None] >> shifts3[None, :]) & 7).astype(np.intp)
        pixels[:, :, 3] = alut[bidx, aidx]

    img = pixels.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return img[:h, :w, :].copy()


class H3Pak:
    """Reader for HoMM3 HD Edition `.pak` sprite/bitmap archives."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._file = self.path.open("rb")
        _magic, dir_off = struct.unpack("<2I", self._file.read(8))
        self._file.seek(dir_off)
        (count,) = struct.unpack("<I", self._file.read(4))
        self.entries: dict[str, PakEntry] = {}
        for _ in range(count):
            raw_name = self._file.read(8)
            name = raw_name.split(b"\0", 1)[0].decode("latin-1")
            _, _u1, _u2, off, tsize, n, total, _unk = struct.unpack("<8I", self._file.read(32))
            sizes = struct.unpack(f"<{n}I", self._file.read(4 * n))
            info = struct.unpack(f"<{n}I", self._file.read(4 * n))
            self.entries[name.upper()] = PakEntry(name, off, tsize, n, total, sizes, info)

    def close(self) -> None:
        self._file.close()

    def names(self) -> list[str]:
        return [e.name for e in self.entries.values()]

    def text(self, name: str) -> str:
        e = self.entries[name.upper()]
        self._file.seek(e.offset)
        return self._file.read(e.text_size).decode("latin-1")

    def sheets_rgba(self, name: str) -> list[np.ndarray]:
        e = self.entries[name.upper()]
        pos = e.offset + e.text_size
        out: list[np.ndarray] = []
        for sz in e.sheet_sizes:
            self._file.seek(pos)
            dds = zlib.decompress(self._file.read(sz))
            out.append(decode_dds_rgba(dds))
            pos += sz
        return out

    def frames(self, entry_name: str) -> list[tuple[str, np.ndarray, np.ndarray | None]]:
        """Decode every frame of `entry_name` into `(frame_name, picture_rgba, shadow_rgba_or_none)`."""
        sheets = self.sheets_rgba(entry_name)

        def _cut(sheet_idx: int, x: int, y: int, w: int, h: int, rot: int) -> np.ndarray:
            part = sheets[sheet_idx][y : y + h, x : x + w, :].copy()
            if not rot:
                return part
            # Stored rotated 90 deg CCW -> rotate 90 deg CW (k=-1 in np.rot90)
            return np.rot90(part, k=-1).copy()

        result: list[tuple[str, np.ndarray, np.ndarray | None]] = []
        for line in self.text(entry_name).splitlines():
            if not line.strip():
                continue
            parts = line.split()
            fname = parts[0]
            t = [int(v) for v in parts[1:]]
            pic = _cut(t[0], t[5], t[6], t[7], t[8], t[9])
            shad = _cut(t[11], t[12], t[13], t[14], t[15], t[16]) if (len(t) > 16 and t[10]) else None
            result.append((fname, pic, shad))
        return result
