"""Animation exporters for Photoshop & After Effects:
1. PNG Frame Sequences (After Effects image-sequence ready + manifest.json)
2. Sprite Sheet PNG + JSON metadata (Aseprite / TexturePacker compatible)
3. Layered PSD (Shadow, Picture, Overlay, and hidden Guides layers)
"""

from __future__ import annotations

import json
import math
import re
import struct
from pathlib import Path

import numpy as np
from PIL import Image

from .sprite_model import AnimationDir, AnimationSet, SpriteFrame, UnifiedSprite, composite_frame_rgba


def _safe_name(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_\-]+", "_", text.strip())
    return cleaned.strip("_") or "asset"


def _save_rgba(path: Path, rgba: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(path, format="PNG")


def _shadow_to_rgba(shadow: np.ndarray) -> np.ndarray:
    h, w = shadow.shape
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[:, :, 3] = shadow
    return out


# ---------------------------------------------------------------------------
# 1. PNG Frame Sequences (After Effects ready)
# ---------------------------------------------------------------------------

def export_png_sequence(
    sprite: UnifiedSprite,
    out_dir: str | Path,
    *,
    separate_passes: bool = True,
    set_ids: list[int] | None = None,
) -> Path:
    """Export every set & direction as numbered PNG frame sequences + `manifest.json`.

    Layout:
      <out_dir>/<safe_name>/
        manifest.json
        <set_name>/<dir_name>/
          <name>_<set>_<dir>_0001.png      (picture pass, or composited if separate_passes=False)
          shadow/<name>_<set>_<dir>_0001.png   (if separate_passes=True and any shadow present)
          overlay/<name>_<set>_<dir>_0001.png  (if separate_passes=True and any overlay present)
    """
    base_name = _safe_name(sprite.name)
    root = Path(out_dir) / base_name
    root.mkdir(parents=True, exist_ok=True)

    manifest: dict = {
        "format": "homm3studio_png_sequence",
        "version": 1,
        "name": sprite.name,
        "imag_id": sprite.imag_id,
        "separate_passes": separate_passes,
        "sets": [],
    }

    for s in sprite.sets:
        if set_ids is not None and s.set_id not in set_ids:
            continue
        s_folder = _safe_name(s.name)
        set_entry: dict = {
            "set_id": s.set_id,
            "name": s.name,
            "delay_ms": s.delay_ms,
            "directions": [],
        }
        for d in s.directions:
            d_folder = _safe_name(d.name)
            dir_path = root / s_folder / d_folder
            dir_path.mkdir(parents=True, exist_ok=True)

            has_shadow = separate_passes and any(np.any(fr.shadow) for fr in d.frames)
            has_overlay = separate_passes and any(
                fr.overlay is not None and np.any(fr.overlay[:, :, 3]) for fr in d.frames
            )

            dir_entry: dict = {
                "direction_index": d.direction_index,
                "name": d.name,
                "footprint": list(d.footprint) if d.footprint is not None else None,
                "frames": [],
            }

            for idx, fr in enumerate(d.frames, start=1):
                fname = f"{base_name}_{s_folder}_{d_folder}_{idx:04d}.png"
                pic_rel = f"{s_folder}/{d_folder}/{fname}"
                if separate_passes:
                    _save_rgba(root / pic_rel, fr.picture)
                else:
                    _save_rgba(root / pic_rel, composite_frame_rgba(fr))

                shad_rel = None
                if has_shadow:
                    shad_rel = f"{s_folder}/{d_folder}/shadow/{fname}"
                    _save_rgba(root / shad_rel, _shadow_to_rgba(fr.shadow))

                ov_rel = None
                if has_overlay:
                    ov_rel = f"{s_folder}/{d_folder}/overlay/{fname}"
                    ov_img = fr.overlay if fr.overlay is not None else np.zeros_like(fr.picture)
                    _save_rgba(root / ov_rel, ov_img)

                dir_entry["frames"].append(
                    {
                        "index": idx - 1,
                        "picture": pic_rel,
                        "shadow": shad_rel,
                        "overlay": ov_rel,
                        "w": fr.width,
                        "h": fr.height,
                        "hx": fr.hx,
                        "hy": fr.hy,
                    }
                )
            set_entry["directions"].append(dir_entry)
        manifest["sets"].append(set_entry)

    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


# ---------------------------------------------------------------------------
# 2. Sprite Sheet PNG + JSON (Aseprite / TexturePacker style)
# ---------------------------------------------------------------------------

def export_sprite_sheet(
    sprite: UnifiedSprite,
    out_dir: str | Path,
    *,
    separate_passes: bool = True,
    padding: int = 2,
    set_ids: list[int] | None = None,
) -> Path:
    """Export a grid-packed sprite sheet PNG (plus optional shadow/overlay sheets) and JSON metadata."""
    base_name = _safe_name(sprite.name)
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)

    # Flatten frames while keeping set/dir indices
    items: list[tuple[AnimationSet, AnimationDir, int, SpriteFrame]] = []
    for s in sprite.sets:
        if set_ids is not None and s.set_id not in set_ids:
            continue
        for d in s.directions:
            for f_i, fr in enumerate(d.frames):
                items.append((s, d, f_i, fr))

    if not items:
        raise ValueError("Sprite has no frames to export")

    cell_w = max(fr.width for _, _, _, fr in items)
    cell_h = max(fr.height for _, _, _, fr in items)
    cols = max(1, int(math.ceil(math.sqrt(len(items)))))
    rows = int(math.ceil(len(items) / cols))

    sheet_w = cols * (cell_w + padding) + padding
    sheet_h = rows * (cell_h + padding) + padding

    pic_sheet = np.zeros((sheet_h, sheet_w, 4), dtype=np.uint8)
    has_shadow = separate_passes and any(np.any(fr.shadow) for _, _, _, fr in items)
    has_overlay = separate_passes and any(
        fr.overlay is not None and np.any(fr.overlay[:, :, 3]) for _, _, _, fr in items
    )
    shad_sheet = np.zeros((sheet_h, sheet_w, 4), dtype=np.uint8) if has_shadow else None
    ov_sheet = np.zeros((sheet_h, sheet_w, 4), dtype=np.uint8) if has_overlay else None

    frames_meta: dict[str, dict] = {}
    sets_meta: list[dict] = []
    seen_sets: dict[int, dict] = {}

    for flat_idx, (s, d, f_i, fr) in enumerate(items):
        col = flat_idx % cols
        row = flat_idx // cols
        x = padding + col * (cell_w + padding)
        y = padding + row * (cell_h + padding)
        w, h = fr.width, fr.height

        if separate_passes:
            pic_sheet[y : y + h, x : x + w] = fr.picture
            if shad_sheet is not None:
                shad_sheet[y : y + h, x : x + w] = _shadow_to_rgba(fr.shadow)
            if ov_sheet is not None and fr.overlay is not None:
                ov_sheet[y : y + h, x : x + w] = fr.overlay
        else:
            pic_sheet[y : y + h, x : x + w] = composite_frame_rgba(fr)

        key = f"{_safe_name(s.name)}_{_safe_name(d.name)}_{f_i:04d}"
        frames_meta[key] = {
            "frame": {"x": x, "y": y, "w": w, "h": h},
            "sourceSize": {"w": w, "h": h},
            "pivot": {"x": fr.hx / max(1, w), "y": fr.hy / max(1, h)},
            "anchor": {"hx": fr.hx, "hy": fr.hy},
            "duration": s.delay_ms,
            "set_id": s.set_id,
            "set_name": s.name,
            "direction_index": d.direction_index,
            "direction_name": d.name,
            "frame_index": f_i,
            "footprint": list(d.footprint) if d.footprint is not None else None,
        }
        if s.set_id not in seen_sets:
            s_info = {"set_id": s.set_id, "name": s.name, "delay_ms": s.delay_ms}
            seen_sets[s.set_id] = s_info
            sets_meta.append(s_info)

    pic_name = f"{base_name}_sheet.png"
    _save_rgba(root / pic_name, pic_sheet)
    shad_name = None
    if shad_sheet is not None:
        shad_name = f"{base_name}_sheet_shadow.png"
        _save_rgba(root / shad_name, shad_sheet)
    ov_name = None
    if ov_sheet is not None:
        ov_name = f"{base_name}_sheet_overlay.png"
        _save_rgba(root / ov_name, ov_sheet)

    meta = {
        "format": "homm3studio_sprite_sheet",
        "version": 1,
        "frames": frames_meta,
        "meta": {
            "app": "HoMM3Studio4Majesty",
            "name": sprite.name,
            "imag_id": sprite.imag_id,
            "image": pic_name,
            "shadow_image": shad_name,
            "overlay_image": ov_name,
            "separate_passes": separate_passes,
            "size": {"w": sheet_w, "h": sheet_h},
            "sets": sets_meta,
        },
    }
    json_path = root / f"{base_name}_sheet.json"
    json_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return json_path


# ---------------------------------------------------------------------------
# 3. Layered PSD Writer (Photoshop / After Effects / GIMP / Krita)
# ---------------------------------------------------------------------------

def _make_guides_layer(
    w: int,
    h: int,
    hx: int,
    hy: int,
    footprint: tuple[int, int, int, int] | None,
) -> np.ndarray:
    """Draw a cyan/yellow anchor crosshair + footprint outline onto a transparent Guides layer."""
    guides = np.zeros((h, w, 4), dtype=np.uint8)
    # Anchor crosshair (red)
    if 0 <= hy < h:
        x0, x1 = max(0, hx - 8), min(w, hx + 9)
        guides[hy, x0:x1] = (255, 64, 64, 220)
    if 0 <= hx < w:
        y0, y1 = max(0, hy - 8), min(h, hy + 9)
        guides[y0:y1, hx] = (255, 64, 64, 220)

    # Footprint rectangle (yellow)
    if footprint is not None:
        fx0, fy0, fx1, fy1 = footprint
        x0 = max(0, min(w - 1, hx + fx0))
        x1 = max(0, min(w - 1, hx + fx1))
        y0 = max(0, min(h - 1, hy + fy0))
        y1 = max(0, min(h - 1, hy + fy1))
        if x1 > x0 and y1 > y0:
            guides[y0, x0 : x1 + 1] = (255, 220, 40, 200)
            guides[y1, x0 : x1 + 1] = (255, 220, 40, 200)
            guides[y0 : y1 + 1, x0] = (255, 220, 40, 200)
            guides[y0 : y1 + 1, x1] = (255, 220, 40, 200)
    return guides


def write_psd_bytes(
    layers: list[tuple[str, np.ndarray, bool]],
    merged_rgba: np.ndarray,
) -> bytes:
    """Write a standards-compliant 8-bit RGBA Photoshop `.psd` v1 file.

    `layers`: list of `(name, rgba[h,w,4], visible)` in bottom-to-top Photoshop stacking order.
    """
    h, w = merged_rgba.shape[:2]
    chan_len = 2 + w * h  # compression (u16=0) + raw bytes

    # Build Layer Info
    layer_records = bytearray()
    layer_channels = bytearray()

    for name, rgba, visible in layers:
        assert rgba.shape == (h, w, 4)
        # Rect: top, left, bottom, right
        layer_records += struct.pack(">iiii", 0, 0, h, w)
        # 4 channels: Alpha(-1), R(0), G(1), B(2)
        layer_records += struct.pack(">H", 4)
        for cid in (-1, 0, 1, 2):
            layer_records += struct.pack(">hI", cid, chan_len)
        # Blend signature + mode + opacity + clipping + flags + filler
        flags = 0x00 if visible else 0x02
        layer_records += b"8BIM" + b"norm" + struct.pack(">BBBB", 255, 0, flags, 0)

        # Extra data: mask(0) + blending ranges(0) + Pascal name padded to multiple of 4
        name_b = name.encode("latin-1", errors="replace")[:255]
        pascal_len = 1 + len(name_b)
        pad = (4 - (pascal_len % 4)) % 4
        extra = struct.pack(">II", 0, 0) + bytes([len(name_b)]) + name_b + (b"\0" * pad)
        layer_records += struct.pack(">I", len(extra)) + extra

        # Channel pixel data (uncompressed, compression = 0)
        for ch_idx in (3, 0, 1, 2):  # A, R, G, B matching channel IDs -1, 0, 1, 2
            layer_channels += struct.pack(">H", 0) + rgba[:, :, ch_idx].tobytes()

    layer_info = struct.pack(">h", len(layers)) + bytes(layer_records) + bytes(layer_channels)
    if len(layer_info) % 2 == 1:
        layer_info += b"\0"

    # Layer and Mask Information Section = layer_info_len + layer_info + global_mask_len(0)
    layer_and_mask = struct.pack(">I", len(layer_info)) + layer_info + struct.pack(">I", 0)

    # Header (26 bytes)
    out = bytearray()
    out += struct.pack(">4sH6sHIIHH", b"8BPS", 1, b"\0" * 6, 4, h, w, 8, 3)
    out += struct.pack(">I", 0)  # Color Mode Data
    out += struct.pack(">I", 0)  # Image Resources
    out += struct.pack(">I", len(layer_and_mask)) + layer_and_mask

    # Merged Image Data (compression=0, planar R, G, B, A)
    out += struct.pack(">H", 0)
    for ch_idx in (0, 1, 2, 3):
        out += merged_rgba[:, :, ch_idx].tobytes()

    return bytes(out)


def export_layered_psd(
    sprite: UnifiedSprite,
    out_dir: str | Path,
    *,
    include_guides: bool = True,
    set_ids: list[int] | None = None,
) -> Path:
    """Export sprite frames as layered `.psd` files (`Shadow`, `Picture`, `Overlay`, `Guides`) + `manifest.json`.

    - If the sprite has a single frame total (e.g., static building or item), writes `<name>.psd`
      plus `<name>.psd.json` manifest side-by-side inside `out_dir`.
    - If multi-frame/multi-direction, writes a folder `<out_dir>/<name>_psd/` with one `.psd`
      per frame and a `manifest.json` so the whole animation round-trips cleanly.
    """
    base_name = _safe_name(sprite.name)
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    selected_sets = [s for s in sprite.sets if set_ids is None or s.set_id in set_ids]
    total_frames = sum(len(d.frames) for s in selected_sets for d in s.directions)
    if total_frames == 0:
        raise ValueError("Sprite has no frames to export")

    single_mode = total_frames == 1
    work_dir = out_root if single_mode else (out_root / f"{base_name}_psd")
    work_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict = {
        "format": "homm3studio_layered_psd",
        "version": 1,
        "name": sprite.name,
        "imag_id": sprite.imag_id,
        "sets": [],
    }

    last_psd_path = work_dir / f"{base_name}.psd"

    for s in selected_sets:
        s_folder = _safe_name(s.name)
        set_entry: dict = {
            "set_id": s.set_id,
            "name": s.name,
            "delay_ms": s.delay_ms,
            "directions": [],
        }
        for d in s.directions:
            d_folder = _safe_name(d.name)
            dir_entry: dict = {
                "direction_index": d.direction_index,
                "name": d.name,
                "footprint": list(d.footprint) if d.footprint is not None else None,
                "frames": [],
            }
            for idx, fr in enumerate(d.frames, start=1):
                if single_mode:
                    rel_psd = f"{base_name}.psd"
                else:
                    rel_psd = f"{s_folder}/{d_folder}/{base_name}_{s_folder}_{d_folder}_{idx:04d}.psd"
                psd_path = work_dir / rel_psd
                psd_path.parent.mkdir(parents=True, exist_ok=True)

                layers: list[tuple[str, np.ndarray, bool]] = [
                    ("Shadow", _shadow_to_rgba(fr.shadow), True),
                    ("Picture", fr.picture, True),
                ]
                if fr.overlay is not None and np.any(fr.overlay[:, :, 3]):
                    layers.append(("Overlay", fr.overlay, True))
                if include_guides:
                    layers.append(
                        ("Guides", _make_guides_layer(fr.width, fr.height, fr.hx, fr.hy, d.footprint), False)
                    )

                merged = composite_frame_rgba(fr)
                psd_path.write_bytes(write_psd_bytes(layers, merged))
                last_psd_path = psd_path

                dir_entry["frames"].append(
                    {
                        "index": idx - 1,
                        "psd": rel_psd,
                        "w": fr.width,
                        "h": fr.height,
                        "hx": fr.hx,
                        "hy": fr.hy,
                    }
                )
            set_entry["directions"].append(dir_entry)
        manifest["sets"].append(set_entry)

    manifest_path = (
        work_dir / f"{base_name}.psd.json" if single_mode else work_dir / "manifest.json"
    )
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return last_psd_path if single_mode else manifest_path
