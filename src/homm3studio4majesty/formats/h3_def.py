"""Read-only reader for Heroes of Might and Magic III `.def` sprites (formats 0..3).

Special palette indices (0..7):
- 0: transparent
- 1: shadow edge (alpha ~64)
- 2, 3: transparent
- 4: shadow (alpha ~128)
- 5: selection outline (also marks player-flag holes on towns)
- 6: selection over shadow (alpha ~128)
- 7: selection over shadow / transparent
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

SPECIAL_SHADOW_ALPHA = {
    1: 64,
    4: 128,
    6: 128,
}


@dataclass(frozen=True)
class DefFrameInfo:
    name: str
    offset: int


class H3Def:
    """Parser and fast NumPy decoder for HoMM3 `.def` sprites."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        b = data
        self.def_type, self.w, self.h, group_count = struct.unpack_from("<4I", b, 0)
        self.palette = np.frombuffer(b, dtype=np.uint8, offset=16, count=256 * 3).reshape(256, 3).copy()
        self.groups: dict[int, list[DefFrameInfo]] = {}
        o = 16 + 768
        for _ in range(group_count):
            gid, nf = struct.unpack_from("<2I", b, o)
            o += 16
            names = [
                b[o + 13 * k : o + 13 * k + 13].split(b"\0", 1)[0].decode("latin-1")
                for k in range(nf)
            ]
            o += 13 * nf
            offs = struct.unpack_from(f"<{nf}I", b, o)
            o += 4 * nf
            self.groups[gid] = [DefFrameInfo(nm, off) for nm, off in zip(names, offs)]

    def frame_indices(self, offset: int) -> tuple[int, int, int, int, int, int, np.ndarray]:
        """Decode one frame to `(full_w, full_h, left, top, w, h, indices[h, w])`."""
        b = self.data
        _size, fmt, fw, fh, w, h, left, top = struct.unpack_from("<6I2i", b, offset)
        p = offset + 32
        out = bytearray(w * h)

        if fmt == 0:
            out[:] = b[p : p + w * h]
        elif fmt == 1:
            rows = struct.unpack_from(f"<{h}I", b, p)
            for y in range(h):
                q, x = p + rows[y], 0
                row_off = y * w
                while x < w:
                    idx, ln = b[q], b[q + 1] + 1
                    q += 2
                    if idx == 0xFF:
                        out[row_off + x : row_off + x + ln] = b[q : q + ln]
                        q += ln
                    else:
                        out[row_off + x : row_off + x + ln] = bytes([idx]) * ln
                    x += ln
        elif fmt == 2:
            rows = struct.unpack_from(f"<{h}H", b, p)
            for y in range(h):
                q, x = p + rows[y], 0
                row_off = y * w
                while x < w:
                    c = b[q]
                    q += 1
                    code, ln = c >> 5, (c & 31) + 1
                    if code == 7:
                        out[row_off + x : row_off + x + ln] = b[q : q + ln]
                        q += ln
                    else:
                        out[row_off + x : row_off + x + ln] = bytes([code]) * ln
                    x += ln
        elif fmt == 3:
            nblk = w // 32
            for y in range(h):
                row_off = y * w
                for k in range(nblk):
                    q = p + struct.unpack_from("<H", b, p + 2 * (y * nblk + k))[0]
                    x, xe = 32 * k, 32 * k + 32
                    while x < xe:
                        c = b[q]
                        q += 1
                        code, ln = c >> 5, (c & 31) + 1
                        if code == 7:
                            out[row_off + x : row_off + x + ln] = b[q : q + ln]
                            q += ln
                        else:
                            out[row_off + x : row_off + x + ln] = bytes([code]) * ln
                        x += ln
        else:
            raise ValueError(f"Unknown HoMM3 DEF frame format: {fmt}")

        arr = np.frombuffer(out, dtype=np.uint8).reshape(h, w)
        return fw, fh, left, top, w, h, arr

    def frame_layers(
        self,
        offset: int,
        *,
        fill_selection_holes: bool = False,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Decode one frame into full-size `(picture_rgba[fh, fw, 4], shadow_mask[fh, fw])`.

        `shadow_mask` holds alpha values (64 or 128) for shadow pixels (indices 1, 4, 6) and 0 elsewhere.
        """
        fw, fh, left, top, w, h, sub_idx = self.frame_indices(offset)
        full_idx = np.zeros((fh, fw), dtype=np.uint8)

        # Clip to full canvas bounds safely
        sx0 = max(0, -left)
        sy0 = max(0, -top)
        dx0 = max(0, left)
        dy0 = max(0, top)
        cw = min(w - sx0, fw - dx0)
        ch = min(h - sy0, fh - dy0)
        if cw > 0 and ch > 0:
            full_idx[dy0 : dy0 + ch, dx0 : dx0 + cw] = sub_idx[sy0 : sy0 + ch, sx0 : sx0 + cw]

        if fill_selection_holes:
            full_idx = _fill_index5_holes(full_idx)

        pic = np.zeros((fh, fw, 4), dtype=np.uint8)
        shad = np.zeros((fh, fw), dtype=np.uint8)

        opaque = full_idx >= 8
        if np.any(opaque):
            pic[opaque, :3] = self.palette[full_idx[opaque]]
            pic[opaque, 3] = 255

        for s_idx, alpha in SPECIAL_SHADOW_ALPHA.items():
            m = full_idx == s_idx
            if np.any(m):
                shad[m] = alpha

        return pic, shad

    def frame_rgba(self, offset: int, *, shadows: bool = True) -> tuple[int, int, np.ndarray]:
        """Return `(full_w, full_h, composited_rgba[fh, fw, 4])`."""
        pic, shad = self.frame_layers(offset)
        if shadows and np.any(shad):
            out = pic.copy()
            sh_only = (out[:, :, 3] == 0) & (shad > 0)
            out[sh_only, 3] = shad[sh_only]
            return out.shape[1], out.shape[0], out
        return pic.shape[1], pic.shape[0], pic


def _fill_index5_holes(idx: np.ndarray) -> np.ndarray:
    """Fill HoMM3 index-5 (selection / town flag) holes inward from neighboring opaque pixels."""
    out = idx.copy()
    h, w = out.shape
    for _ in range(16):
        holes = out == 5
        if not np.any(holes):
            break
        ys, xs = np.nonzero(holes)
        changed = False
        for y, x in zip(ys.tolist(), xs.tolist()):
            nbrs = []
            for dy in (-1, 0, 1):
                ny = y + dy
                if 0 <= ny < h:
                    for dx in (-1, 0, 1):
                        nx = x + dx
                        if 0 <= nx < w and (dy or dx):
                            v = int(out[ny, nx])
                            if v >= 8:
                                nbrs.append(v)
            if nbrs:
                out[y, x] = max(set(nbrs), key=nbrs.count)
                changed = True
        if not changed:
            break
    return out
