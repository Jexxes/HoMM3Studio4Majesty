"""Round-trip animation importers for Photoshop, After Effects, and AI-generated sprite sheets:
1. PNG Frame Sequences (from `manifest.json` OR a raw folder of numbered PNGs)
2. Sprite Sheet Image (`.png`/`.jpg`/`.webp`) paired with a Layout `.json` OR sliced by custom `cols x rows` grid,
   with automatic resolution matching and border flood-fill solid-background removal for RGB/AI sheets!
3. Layered PSD (single `.psd` or multi-frame `manifest.json` via `psd-tools`)
"""

from __future__ import annotations

from collections import deque
import json
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage

from ..formats.imag import DIRECTION_NAMES
from .sprite_model import AnimationDir, AnimationSet, SpriteFrame, UnifiedSprite


def _load_rgba(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"), dtype=np.uint8)


def has_opaque_corners(rgba: np.ndarray) -> bool:
    """Return True if all 4 corners of `rgba` are opaque (`alpha >= 250`), typical of AI/RGB images."""
    h, w = rgba.shape[:2]
    if h == 0 or w == 0:
        return False
    corners = (rgba[0, 0, 3], rgba[0, w - 1, 3], rgba[h - 1, 0, 3], rgba[h - 1, w - 1, 3])
    return all(int(a) >= 250 for a in corners)


def detect_border_bg_color(rgba: np.ndarray) -> tuple[int, int, int]:
    """Estimate background RGB color from the outer 1-pixel perimeter of an image."""
    top = rgba[0, :, :3]
    bot = rgba[-1, :, :3]
    left = rgba[:, 0, :3]
    right = rgba[:, -1, :3]
    border = np.concatenate([top, bot, left, right], axis=0)
    med = np.median(border, axis=0)
    return int(round(med[0])), int(round(med[1])), int(round(med[2]))


def remove_solid_background(
    cell_rgba: np.ndarray,
    bg_rgb: tuple[int, int, int],
    *,
    tolerance: int = 32,
    flood_from_borders: bool = True,
) -> np.ndarray:
    """Remove a solid background color from a sprite cell.

    When `flood_from_borders=True` (recommended for AI-generated sprite sheets), only background-colored
    pixels connected to the cell's outer border are cleared—preserving dark outlines/armor *inside* the sprite!
    """
    out = cell_rgba.copy()
    h, w = out.shape[:2]
    if h == 0 or w == 0 or tolerance <= 0:
        return out

    diff = out[:, :, :3].astype(np.int32) - np.array(bg_rgb, dtype=np.int32)[None, None, :]
    dist_sq = np.sum(diff * diff, axis=2)
    # Match threshold in Euclidean RGB space
    thresh_sq = int(tolerance) * int(tolerance) * 3
    matches = dist_sq <= thresh_sq

    if not flood_from_borders:
        out[matches, 3] = 0
        return out

    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    # Seed from all 4 borders of the cell
    for x in range(w):
        if matches[0, x] and not visited[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if matches[h - 1, x] and not visited[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if matches[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if matches[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        if cy > 0 and not visited[cy - 1, cx] and matches[cy - 1, cx]:
            visited[cy - 1, cx] = True
            q.append((cy - 1, cx))
        if cy + 1 < h and not visited[cy + 1, cx] and matches[cy + 1, cx]:
            visited[cy + 1, cx] = True
            q.append((cy + 1, cx))
        if cx > 0 and not visited[cy, cx - 1] and matches[cy, cx - 1]:
            visited[cy, cx - 1] = True
            q.append((cy, cx - 1))
        if cx + 1 < w and not visited[cy, cx + 1] and matches[cy, cx + 1]:
            visited[cy, cx + 1] = True
            q.append((cy, cx + 1))

    out[visited, 3] = 0
    return out


def _split_picture_and_shadow(
    rgba: np.ndarray,
    *,
    shadow_alpha_max: int = 190,
    shadow_luma_max: int = 40,
) -> tuple[np.ndarray, np.ndarray]:
    """Separate a flat composited RGBA frame into `(picture_rgba, shadow_mask)`."""
    h, w = rgba.shape[:2]
    a = rgba[:, :, 3]
    luma = (
        0.299 * rgba[:, :, 0].astype(np.float32)
        + 0.587 * rgba[:, :, 1].astype(np.float32)
        + 0.114 * rgba[:, :, 2].astype(np.float32)
    )
    is_shad = (a > 16) & (a <= shadow_alpha_max) & (luma <= shadow_luma_max)
    pic = rgba.copy()
    pic[is_shad, 3] = 0
    shad = np.zeros((h, w), dtype=np.uint8)
    shad[is_shad] = a[is_shad]
    return pic, shad


def _extract_psd_layers(psd_path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """Read a layered `.psd` via `psd-tools` into `(picture_rgba, shadow_mask, overlay_rgba_or_none)`."""
    psd = PSDImage.open(psd_path)
    w, h = psd.width, psd.height

    pic_layer: np.ndarray | None = None
    shad_layer: np.ndarray | None = None
    ov_layer: np.ndarray | None = None
    other_layers: list[np.ndarray] = []

    def _layer_to_full_rgba(layer) -> np.ndarray:
        canvas = np.zeros((h, w, 4), dtype=np.uint8)
        pil_img = layer.topil()
        if pil_img is None:
            return canvas
        arr = np.asarray(pil_img.convert("RGBA"), dtype=np.uint8)
        lh, lw = arr.shape[:2]
        x0, y0 = int(layer.left), int(layer.top)
        sx0, sy0 = max(0, -x0), max(0, -y0)
        dx0, dy0 = max(0, x0), max(0, y0)
        cw, ch = min(lw - sx0, w - dx0), min(lh - sy0, h - dy0)
        if cw > 0 and ch > 0:
            canvas[dy0 : dy0 + ch, dx0 : dx0 + cw] = arr[sy0 : sy0 + ch, sx0 : sx0 + cw]
        return canvas

    for layer in psd:
        lname = (layer.name or "").strip().lower()
        if lname in ("guides", "guide", "reference"):
            continue
        if not layer.visible:
            continue
        rgba = _layer_to_full_rgba(layer)
        if lname == "shadow":
            shad_layer = rgba[:, :, 3]
        elif lname in ("picture", "base", "sprite"):
            pic_layer = rgba
        elif lname in ("overlay", "fire", "effect"):
            ov_layer = rgba
        else:
            other_layers.append(rgba)

    if pic_layer is None and other_layers:
        comp = np.zeros((h, w, 4), dtype=np.uint8)
        for arr in other_layers:
            mask = arr[:, :, 3] > 0
            comp[mask] = arr[mask]
        if shad_layer is None:
            pic_layer, shad_layer = _split_picture_and_shadow(comp)
        else:
            pic_layer = comp

    if pic_layer is None:
        flat = np.asarray(psd.composite().convert("RGBA"), dtype=np.uint8)
        pic_layer, auto_shad = _split_picture_and_shadow(flat)
        if shad_layer is None:
            shad_layer = auto_shad

    if shad_layer is None:
        shad_layer = np.zeros((h, w), dtype=np.uint8)

    if ov_layer is not None and not np.any(ov_layer[:, :, 3]):
        ov_layer = None

    return pic_layer, shad_layer, ov_layer


# ---------------------------------------------------------------------------
# Public Importers
# ---------------------------------------------------------------------------

def import_png_sequence(
    path: str | Path,
    *,
    set_id: int = 208,
    delay_ms: int = 100,
) -> UnifiedSprite:
    """Import a PNG frame sequence from either a Studio `manifest.json` or a plain folder of PNGs."""
    target = Path(path)
    if target.is_dir() and (target / "manifest.json").exists():
        target = target / "manifest.json"

    if target.is_file() and target.suffix.lower() == ".json":
        root = target.parent
        data = json.loads(target.read_text(encoding="utf-8"))
        sep = bool(data.get("separate_passes", True))
        sets: list[AnimationSet] = []
        for s_data in data.get("sets", []):
            dirs: list[AnimationDir] = []
            for d_data in s_data.get("directions", []):
                fp_raw = d_data.get("footprint")
                fp = tuple(int(v) for v in fp_raw) if fp_raw and len(fp_raw) == 4 else None
                frames: list[SpriteFrame] = []
                for f_data in d_data.get("frames", []):
                    raw_pic = _load_rgba(root / f_data["picture"])
                    if sep:
                        pic = raw_pic
                        if f_data.get("shadow") and (root / f_data["shadow"]).exists():
                            shad = _load_rgba(root / f_data["shadow"])[:, :, 3]
                        else:
                            shad = np.zeros(pic.shape[:2], dtype=np.uint8)
                    else:
                        pic, shad = _split_picture_and_shadow(raw_pic)

                    ov = None
                    if f_data.get("overlay") and (root / f_data["overlay"]).exists():
                        ov_arr = _load_rgba(root / f_data["overlay"])
                        if np.any(ov_arr[:, :, 3]):
                            ov = ov_arr

                    frames.append(
                        SpriteFrame(
                            picture=pic,
                            shadow=shad,
                            hx=int(f_data.get("hx", pic.shape[1] // 2)),
                            hy=int(f_data.get("hy", int(pic.shape[0] * 0.85))),
                            overlay=ov,
                            name=Path(f_data["picture"]).stem,
                        )
                    )
                dirs.append(
                    AnimationDir(
                        direction_index=int(d_data.get("direction_index", 0)),
                        name=str(d_data.get("name", "Dir0")),
                        frames=frames,
                        footprint=fp,
                    )
                )
            sets.append(
                AnimationSet(
                    set_id=int(s_data.get("set_id", set_id)),
                    name=str(s_data.get("name", f"Set {set_id}")),
                    delay_ms=int(s_data.get("delay_ms", delay_ms)),
                    directions=dirs,
                )
            )
        return UnifiedSprite(
            name=str(data.get("name", root.name)),
            source_kind="imported",
            sets=sets,
            imag_id=str(data.get("imag_id", "")),
        )

    folder = target if target.is_dir() else target.parent
    pngs = sorted(p for p in folder.glob("*.png"))
    if not pngs:
        raise ValueError(f"No PNG files found in {folder}")
    frames = []
    for p in pngs:
        rgba = _load_rgba(p)
        if has_opaque_corners(rgba):
            rgba = remove_solid_background(rgba, detect_border_bg_color(rgba))
        pic, shad = _split_picture_and_shadow(rgba)
        h, w = pic.shape[:2]
        frames.append(SpriteFrame(picture=pic, shadow=shad, hx=w // 2, hy=int(h * 0.85), name=p.stem))
    return UnifiedSprite(
        name=folder.name,
        source_kind="imported",
        sets=[
            AnimationSet(
                set_id=set_id,
                name=f"Imported ({set_id})",
                delay_ms=delay_ms,
                directions=[AnimationDir(0, "Dir0", frames)],
            )
        ],
    )


def find_sibling_sheet_json(image_path: Path) -> Path | None:
    """Find a matching or single `*_sheet.json` in the same directory as `image_path`."""
    exact = image_path.with_suffix(".json")
    if exact.exists():
        return exact
    candidates = sorted(image_path.parent.glob("*_sheet.json"))
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        return candidates[0]
    any_json = [
        p for p in sorted(image_path.parent.glob("*.json")) if not p.name.endswith(".project.json")
    ]
    return any_json[0] if len(any_json) == 1 else None


def import_sprite_sheet(
    path: str | Path,
    *,
    override_image_path: str | Path | None = None,
    remove_bg: str = "auto",  # "auto" | "always" | "never"
    bg_tolerance: int = 32,
    flood_from_borders: bool = True,
    keep_json_shadow: bool = True,
) -> UnifiedSprite:
    """Import a Sprite Sheet from a `.json` OR directly from an image (`.png`/`.jpg`/`.webp`).

    - If `path` is an image (e.g. `Gemini_Generated_Image_...png`), pairs with `override_image_path`
      or auto-discovers a sibling `*_sheet.json` (like `AH17_sheet.json`), or falls back to a 9x8 / auto grid!
    - If `override_image_path` has a different resolution than the JSON's `meta.size` (e.g. Gemini 2K output),
      it automatically rescales `override_image_path` to match the JSON layout grid cleanly.
    - If `remove_bg` is `"auto"` (and corners are opaque) or `"always"`, removes the solid background color
      per frame cell via border flood-fill so dark interior pixels aren't lost.
    """
    target = Path(path)
    if target.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        img_override = target
        sibling_json = find_sibling_sheet_json(target)
        if sibling_json is None:
            # No JSON in folder: slice as a 9x8 HoMM3 8-dir hero grid if landscape/square-ish, else 1x1
            return import_sprite_sheet_grid(
                img_override,
                cols=9,
                rows=8,
                layout="8dir_hero",
                remove_bg=remove_bg,
                bg_tolerance=bg_tolerance,
                flood_from_borders=flood_from_borders,
            )
        jp = sibling_json
    else:
        jp = target
        img_override = Path(override_image_path) if override_image_path else None

    root = jp.parent
    data = json.loads(jp.read_text(encoding="utf-8"))
    meta = data.get("meta", {})
    sep = bool(meta.get("separate_passes", True))

    img_file = img_override if img_override is not None else (root / meta["image"])
    raw_sheet = _load_rgba(img_file)

    # Check background removal BEFORE resizing so border colors are clean
    do_bg = (remove_bg == "always") or (remove_bg == "auto" and has_opaque_corners(raw_sheet))
    bg_color = detect_border_bg_color(raw_sheet) if do_bg else (0, 0, 0)

    # Match JSON expected sheet dimensions if the replacement image was resized/upscaled (e.g. by Gemini)
    expected_size = meta.get("size", {})
    exp_w = int(expected_size.get("w", raw_sheet.shape[1]))
    exp_h = int(expected_size.get("h", raw_sheet.shape[0]))
    if (raw_sheet.shape[1], raw_sheet.shape[0]) != (exp_w, exp_h) and exp_w > 0 and exp_h > 0:
        if do_bg:
            # Remove solid background at full resolution first for cleaner downsampled edges!
            # Scale cell coordinates proportionally from full-res sheet instead of blurring background into alpha
            sx = raw_sheet.shape[1] / exp_w
            sy = raw_sheet.shape[0] / exp_h
            pic_sheet = raw_sheet
        else:
            pic_sheet = np.asarray(
                Image.fromarray(raw_sheet, mode="RGBA").resize((exp_w, exp_h), Image.Resampling.LANCZOS),
                dtype=np.uint8,
            )
            sx, sy = 1.0, 1.0
    else:
        pic_sheet = raw_sheet
        sx, sy = 1.0, 1.0

    shad_sheet = (
        _load_rgba(root / meta["shadow_image"])
        if keep_json_shadow and meta.get("shadow_image") and (root / meta["shadow_image"]).exists()
        else None
    )
    ov_sheet = (
        _load_rgba(root / meta["overlay_image"])
        if meta.get("overlay_image") and (root / meta["overlay_image"]).exists()
        else None
    )

    grouped: dict[
        int,
        dict[int, list[tuple[int, SpriteFrame, tuple[int, int, int, int] | None, str, str, int]]],
    ] = {}

    for key, f_data in data.get("frames", {}).items():
        rect = f_data["frame"]
        x, y, w, h = int(rect["x"]), int(rect["y"]), int(rect["w"]), int(rect["h"])

        if sx != 1.0 or sy != 1.0:
            rx0 = max(0, int(round(x * sx)))
            ry0 = max(0, int(round(y * sy)))
            rx1 = min(pic_sheet.shape[1], max(rx0 + 1, int(round((x + w) * sx))))
            ry1 = min(pic_sheet.shape[0], max(ry0 + 1, int(round((y + h) * sy))))
            hi_crop = pic_sheet[ry0:ry1, rx0:rx1].copy()
            if do_bg:
                hi_crop = remove_solid_background(
                    hi_crop, bg_color, tolerance=bg_tolerance, flood_from_borders=flood_from_borders
                )
            crop = np.asarray(
                Image.fromarray(hi_crop, mode="RGBA").resize((w, h), Image.Resampling.LANCZOS),
                dtype=np.uint8,
            )
        else:
            crop = pic_sheet[y : y + h, x : x + w].copy()
            if do_bg:
                crop = remove_solid_background(
                    crop, bg_color, tolerance=bg_tolerance, flood_from_borders=flood_from_borders
                )

        if sep:
            pic = crop
            shad = (
                shad_sheet[y : y + h, x : x + w, 3].copy()
                if shad_sheet is not None
                else np.zeros((h, w), dtype=np.uint8)
            )
        else:
            pic, shad = _split_picture_and_shadow(crop)

        ov = None
        if ov_sheet is not None and img_override is None:
            ov_crop = ov_sheet[y : y + h, x : x + w].copy()
            if np.any(ov_crop[:, :, 3]):
                ov = ov_crop

        anchor = f_data.get("anchor", {})
        hx = int(anchor.get("hx", w // 2))
        hy = int(anchor.get("hy", int(h * 0.85)))
        sid = int(f_data.get("set_id", 208))
        sname = str(f_data.get("set_name", f"Set {sid}"))
        didx = int(f_data.get("direction_index", 0))
        dname = str(f_data.get("direction_name", f"Dir{didx}"))
        fidx = int(f_data.get("frame_index", 0))
        dur = int(f_data.get("duration", 100))
        fp_raw = f_data.get("footprint")
        fp = tuple(int(v) for v in fp_raw) if fp_raw and len(fp_raw) == 4 else None

        fr = SpriteFrame(picture=pic, shadow=shad, hx=hx, hy=hy, overlay=ov, name=key)
        grouped.setdefault(sid, {}).setdefault(didx, []).append((fidx, fr, fp, sname, dname, dur))

    sets: list[AnimationSet] = []
    for sid in sorted(grouped.keys()):
        dirs: list[AnimationDir] = []
        set_name = f"Set {sid}"
        delay_ms = 100
        for didx in sorted(grouped[sid].keys()):
            items = sorted(grouped[sid][didx], key=lambda t: t[0])
            set_name = items[0][3]
            dname = items[0][4]
            delay_ms = items[0][5]
            fp = items[0][2]
            dirs.append(AnimationDir(didx, dname, [t[1] for t in items], footprint=fp))
        sets.append(AnimationSet(sid, set_name, delay_ms, dirs))

    sprite_name = img_override.stem if img_override is not None else str(meta.get("name", jp.stem))
    return UnifiedSprite(
        name=sprite_name,
        source_kind="imported",
        sets=sets,
        imag_id=str(meta.get("imag_id", "")),
    )


def import_sprite_sheet_grid(
    image_path: str | Path,
    *,
    cols: int = 9,
    rows: int = 8,
    padding: int = 0,
    layout: str = "8dir_hero",  # "8dir_hero" (72 cells: 8 Stand + 64 Walk) | "8dir_rows" (1 row per dir) | "single_anim"
    target_cell_w: int = 0,
    target_cell_h: int = 0,
    remove_bg: str = "auto",
    bg_tolerance: int = 32,
    flood_from_borders: bool = True,
    delay_ms: int = 90,
) -> UnifiedSprite:
    """Slice any raw sprite sheet image (`.png`/`.jpg`) by `cols x rows` without needing a JSON file."""
    p = Path(image_path)
    sheet = _load_rgba(p)
    sh, sw = sheet.shape[:2]
    cols = max(1, cols)
    rows = max(1, rows)

    do_bg = (remove_bg == "always") or (remove_bg == "auto" and has_opaque_corners(sheet))
    bg_color = detect_border_bg_color(sheet) if do_bg else (0, 0, 0)

    cell_w = max(1, (sw - padding * (cols + 1)) // cols)
    cell_h = max(1, (sh - padding * (rows + 1)) // rows)
    out_w = target_cell_w if target_cell_w > 0 else cell_w
    out_h = target_cell_h if target_cell_h > 0 else cell_h

    cells: list[SpriteFrame] = []
    for r in range(rows):
        for c in range(cols):
            x = padding + c * (cell_w + padding)
            y = padding + r * (cell_h + padding)
            crop = sheet[y : min(sh, y + cell_h), x : min(sw, x + cell_w)].copy()
            if do_bg:
                crop = remove_solid_background(
                    crop, bg_color, tolerance=bg_tolerance, flood_from_borders=flood_from_borders
                )
            if (crop.shape[1], crop.shape[0]) != (out_w, out_h):
                crop = np.asarray(
                    Image.fromarray(crop, mode="RGBA").resize((out_w, out_h), Image.Resampling.LANCZOS),
                    dtype=np.uint8,
                )
            pic, shad = _split_picture_and_shadow(crop)
            cells.append(
                SpriteFrame(
                    picture=pic,
                    shadow=shad,
                    hx=out_w // 2,
                    hy=int(out_h * 0.85),
                    name=f"r{r}_c{c}",
                )
            )

    if layout == "8dir_hero" and len(cells) >= 72:
        # Matches Studio export of 8-dir HoMM3 map hero: first 8 frames = Stand (8 dirs), next 64 = Walk (8 dirs x 8)
        stand_dirs = [AnimationDir(d, DIRECTION_NAMES[d], [cells[d]]) for d in range(8)]
        walk_dirs = [
            AnimationDir(d, DIRECTION_NAMES[d], cells[8 + d * 8 : 8 + (d + 1) * 8]) for d in range(8)
        ]
        sets = [
            AnimationSet(8, "Stand (8)", delay_ms, stand_dirs),
            AnimationSet(1, "Walk (1)", delay_ms, walk_dirs),
        ]
    elif layout == "8dir_rows" and rows == 8:
        dirs = [
            AnimationDir(d, DIRECTION_NAMES[d], cells[d * cols : (d + 1) * cols]) for d in range(8)
        ]
        sets = [AnimationSet(1, "Walk (1)", delay_ms, dirs)]
    else:
        sets = [
            AnimationSet(
                208,
                "Imported Sheet (208)",
                delay_ms,
                [AnimationDir(0, "Dir0", cells)],
            )
        ]

    return UnifiedSprite(name=p.stem, source_kind="imported", sets=sets)


def import_layered_psd(
    path: str | Path,
    *,
    set_id: int = 208,
    delay_ms: int = 100,
) -> UnifiedSprite:
    """Import either a single `.psd` file (with optional `<name>.psd.json` sidecar) or a multi-frame PSD `manifest.json`."""
    target = Path(path)
    if target.is_dir() and (target / "manifest.json").exists():
        target = target / "manifest.json"

    if target.suffix.lower() == ".psd":
        sidecar = target.with_name(target.name + ".json")
        if sidecar.exists():
            target = sidecar

    if target.suffix.lower() == ".json":
        root = target.parent
        data = json.loads(target.read_text(encoding="utf-8"))
        sets: list[AnimationSet] = []
        for s_data in data.get("sets", []):
            dirs: list[AnimationDir] = []
            for d_data in s_data.get("directions", []):
                fp_raw = d_data.get("footprint")
                fp = tuple(int(v) for v in fp_raw) if fp_raw and len(fp_raw) == 4 else None
                frames: list[SpriteFrame] = []
                for f_data in d_data.get("frames", []):
                    pic, shad, ov = _extract_psd_layers(root / f_data["psd"])
                    frames.append(
                        SpriteFrame(
                            picture=pic,
                            shadow=shad,
                            hx=int(f_data.get("hx", pic.shape[1] // 2)),
                            hy=int(f_data.get("hy", int(pic.shape[0] * 0.85))),
                            overlay=ov,
                            name=Path(f_data["psd"]).stem,
                        )
                    )
                dirs.append(
                    AnimationDir(
                        direction_index=int(d_data.get("direction_index", 0)),
                        name=str(d_data.get("name", "Dir0")),
                        frames=frames,
                        footprint=fp,
                    )
                )
            sets.append(
                AnimationSet(
                    set_id=int(s_data.get("set_id", set_id)),
                    name=str(s_data.get("name", f"Set {set_id}")),
                    delay_ms=int(s_data.get("delay_ms", delay_ms)),
                    directions=dirs,
                )
            )
        return UnifiedSprite(
            name=str(data.get("name", target.stem)),
            source_kind="imported",
            sets=sets,
            imag_id=str(data.get("imag_id", "")),
        )

    pic, shad, ov = _extract_psd_layers(target)
    h, w = pic.shape[:2]
    fr = SpriteFrame(picture=pic, shadow=shad, hx=w // 2, hy=int(h * 0.85), overlay=ov, name=target.stem)
    return UnifiedSprite(
        name=target.stem,
        source_kind="imported",
        sets=[
            AnimationSet(
                set_id=set_id,
                name=f"Imported ({set_id})",
                delay_ms=delay_ms,
                directions=[AnimationDir(0, "Dir0", [fr])],
            )
        ],
    )
