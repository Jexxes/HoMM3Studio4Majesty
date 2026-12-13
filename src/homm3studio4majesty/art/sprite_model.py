"""Unified multi-set, multi-direction sprite model spanning Majesty `.cam`, HoMM3 `.def`/`.pak`, and PS/AE imports."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..formats.cam import CamArchive
from ..formats.h3_def import H3Def
from ..formats.h3_pak import H3Pak
from ..formats.imag import DIRECTION_NAMES, ImagSet, read_imag
from ..formats.setnames import SetNameTable
from ..formats.tile import TileHeader, decode_inline_palette, decode_splt, decode_tile_rgba, parse_tile_header


@dataclass
class SpriteFrame:
    """One animation frame with separated picture, shadow, and optional overlay layers."""

    picture: np.ndarray  # (h, w, 4) uint8 RGBA
    shadow: np.ndarray  # (h, w) uint8 alpha (0..255)
    hx: int = 0  # anchor X relative to frame top-left
    hy: int = 0  # anchor Y relative to frame top-left
    overlay: np.ndarray | None = None  # optional (h, w, 4) uint8 RGBA
    name: str = ""

    @property
    def width(self) -> int:
        return int(self.picture.shape[1])

    @property
    def height(self) -> int:
        return int(self.picture.shape[0])


@dataclass
class AnimationDir:
    direction_index: int
    name: str
    frames: list[SpriteFrame] = field(default_factory=list)
    footprint: tuple[int, int, int, int] | None = None  # (x0, y0, x1, y1) relative to anchor


@dataclass
class AnimationSet:
    set_id: int
    name: str
    delay_ms: int = 100
    directions: list[AnimationDir] = field(default_factory=list)


@dataclass
class UnifiedSprite:
    name: str
    source_kind: str  # "majesty_cam" | "homm3_def" | "homm3_pak" | "imported"
    sets: list[AnimationSet] = field(default_factory=list)
    palette_rgb: np.ndarray | None = None  # optional (256, 3) uint8 for Palette Inspector
    imag_id: str = ""

    def first_frame(self) -> SpriteFrame | None:
        for s in self.sets:
            for d in s.directions:
                if d.frames:
                    return d.frames[0]
        return None


def composite_frame_rgba(
    frame: SpriteFrame,
    *,
    show_shadow: bool = True,
    show_overlay: bool = True,
    shadow_opacity: float = 1.0,
) -> np.ndarray:
    """Alpha-composite `shadow` -> `picture` -> `overlay` into a single `(h, w, 4)` uint8 RGBA array."""
    h, w = frame.height, frame.width
    out = np.zeros((h, w, 4), dtype=np.float32)

    if show_shadow and frame.shadow is not None and np.any(frame.shadow):
        sa = (frame.shadow.astype(np.float32) / 255.0) * shadow_opacity
        out[:, :, 3] = sa

    # Over: picture
    pic = frame.picture.astype(np.float32)
    pa = pic[:, :, 3:4] / 255.0
    da = out[:, :, 3:4]
    out_a = pa + da * (1.0 - pa)
    safe_a = np.where(out_a > 1e-6, out_a, 1.0)
    out[:, :, :3] = (pic[:, :, :3] * pa + out[:, :, :3] * da * (1.0 - pa)) / safe_a
    out[:, :, 3:4] = out_a

    # Over: overlay
    if show_overlay and frame.overlay is not None and np.any(frame.overlay[:, :, 3]):
        ov = frame.overlay.astype(np.float32)
        oa = ov[:, :, 3:4] / 255.0
        da = out[:, :, 3:4]
        out_a = oa + da * (1.0 - oa)
        safe_a = np.where(out_a > 1e-6, out_a, 1.0)
        out[:, :, :3] = (ov[:, :, :3] * oa + out[:, :, :3] * da * (1.0 - oa)) / safe_a
        out[:, :, 3:4] = out_a

    res = np.empty((h, w, 4), dtype=np.uint8)
    res[:, :, :3] = np.clip(out[:, :, :3], 0, 255).astype(np.uint8)
    res[:, :, 3] = np.clip(out[:, :, 3] * 255.0, 0, 255).astype(np.uint8)
    return res


def _alpha_over_inplace(dst: np.ndarray, src: np.ndarray, dx: int, dy: int) -> None:
    """Composite `src` (h,w,4) over `dst` (H,W,4) at `(dx, dy)`."""
    sh, sw = src.shape[:2]
    dh, dw = dst.shape[:2]
    sx0, sy0 = max(0, -dx), max(0, -dy)
    dx0, dy0 = max(0, dx), max(0, dy)
    cw, ch = min(sw - sx0, dw - dx0), min(sh - sy0, dh - dy0)
    if cw <= 0 or ch <= 0:
        return
    s_patch = src[sy0 : sy0 + ch, sx0 : sx0 + cw].astype(np.float32)
    d_patch = dst[dy0 : dy0 + ch, dx0 : dx0 + cw].astype(np.float32)
    sa = s_patch[:, :, 3:4] / 255.0
    da = d_patch[:, :, 3:4] / 255.0
    out_a = sa + da * (1.0 - sa)
    safe_a = np.where(out_a > 1e-6, out_a, 1.0)
    rgb = (s_patch[:, :, :3] * sa + d_patch[:, :, :3] * da * (1.0 - sa)) / safe_a
    dst[dy0 : dy0 + ch, dx0 : dx0 + cw, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    dst[dy0 : dy0 + ch, dx0 : dx0 + cw, 3] = np.clip(out_a[:, :, 0] * 255.0, 0, 255).astype(np.uint8)


def _resolve_tile_palette(
    cam: CamArchive,
    tile_blob: bytes,
    th: TileHeader,
    pal_cache: dict[int, np.ndarray],
) -> np.ndarray:
    """Resolve an 8-bit tile's `(256, 3)` palette from inline data, `SPLT`, `PALT`, or grayscale fallback."""
    if th.inline == 1:
        inline_pal = decode_inline_palette(tile_blob, th)
        if inline_pal is not None:
            pal_cache.setdefault(-1, inline_pal)
            return inline_pal

    cached = pal_cache.get(th.pal)
    if cached is not None:
        return cached

    splt_entries = cam.entries("SPLT")
    if 0 <= th.pal < len(splt_entries):
        pal = decode_splt(cam.get_by_index("SPLT", th.pal))
        pal_cache[th.pal] = pal
        return pal

    palt_entries = cam.entries("PALT")
    if 0 <= th.pal < len(palt_entries):
        palt_blob = cam.get_by_index("PALT", th.pal)
        if len(palt_blob) >= 8 + 256 * 4:
            pal = decode_splt(palt_blob)
            pal_cache[th.pal] = pal
            return pal

    fallback = np.repeat(np.arange(256, dtype=np.uint8)[:, None], 3, axis=1)
    pal_cache[th.pal] = fallback
    return fallback


def _decode_imag_block_layers(
    cam: CamArchive,
    imag_set: ImagSet,
    dir_idx: int,
    pal_cache: dict[int, np.ndarray],
) -> list[list[tuple[int, int, np.ndarray, np.ndarray]]]:
    """Decode all frames of one direction block as lists of `(x_rel_anchor, y_rel_anchor, pic, shad)`."""
    blk = imag_set.blocks[dir_idx]
    ox, oy = blk.origin
    nf = blk.num_frames
    nl = max(1, blk.layers)
    per_frame: list[list[tuple[int, int, np.ndarray, np.ndarray]]] = []
    for f_idx in range(nf):
        parts: list[tuple[int, int, np.ndarray, np.ndarray]] = []
        for layer in range(nl):
            ref = blk.frames[layer * nf + f_idx]
            if ref.is_position_only:
                continue
            try:
                tile_blob = cam.get_by_index("TILE", ref.tile_id)
            except (KeyError, IndexError):
                continue
            th = parse_tile_header(tile_blob)
            pal = _resolve_tile_palette(cam, tile_blob, th, pal_cache)
            _, pic, shad = decode_tile_rgba(tile_blob, pal, as_shadow_layer=ref.is_shadow)
            px = ox + ref.dx - th.hx
            py = oy + ref.dy - th.hy
            parts.append((px, py, pic, shad))
        per_frame.append(parts)
    return per_frame


def load_from_cam(
    cam: CamArchive,
    imag_id: str,
    set_names: SetNameTable | None = None,
) -> UnifiedSprite:
    """Decode a Majesty `IMAG` sprite from a `.cam` archive into a `UnifiedSprite`.

    Overlay sets (`0x01000000 + base_id`, etc.) are automatically aligned and attached to
    `frame.overlay` on their corresponding base set, while also remaining accessible if standalone.
    """
    sn = set_names or SetNameTable()
    entry = cam.find_entry("IMAG", imag_id)
    if entry is None:
        raise KeyError(f"IMAG {imag_id!r} not found")
    imag = read_imag(cam.find("IMAG", imag_id))
    pal_cache: dict[int, np.ndarray] = {}
    first_palette: np.ndarray | None = None

    base_sets = [s for s in imag.sets if not s.is_overlay]
    anim_sets: list[AnimationSet] = []

    for s in base_sets:
        overlays = imag.overlay_sets_for(s.set_id)
        dirs: list[AnimationDir] = []
        n_dirs = len(s.blocks)
        for d_idx in range(n_dirs):
            blk = s.blocks[d_idx]
            fp = blk.get_footprint(imag.version)
            base_frames = _decode_imag_block_layers(cam, s, d_idx, pal_cache)

            # Decode matching overlay frames (if overlay has this direction)
            ov_frame_lists = []
            for ov in overlays:
                if d_idx < len(ov.blocks):
                    ov_frame_lists.append(_decode_imag_block_layers(cam, ov, d_idx, pal_cache))

            if first_palette is None and pal_cache:
                first_palette = next(iter(pal_cache.values()))

            total_frames = max(
                [len(base_frames)] + [len(ovf) for ovf in ov_frame_lists] + [1]
            )
            # Compute unified bounding box across all frames of this direction so anchor stays stable
            min_x, min_y = 0, 0
            max_x, max_y = 1, 1
            have_bounds = False
            for f_i in range(total_frames):
                b_parts = base_frames[f_i % len(base_frames)] if base_frames else []
                o_parts = [
                    p
                    for ovf in ov_frame_lists
                    if ovf
                    for p in ovf[f_i % len(ovf)]
                ]
                for px, py, pic, _ in b_parts + o_parts:
                    h, w = pic.shape[:2]
                    if not have_bounds:
                        min_x, min_y, max_x, max_y = px, py, px + w, py + h
                        have_bounds = True
                    else:
                        min_x = min(min_x, px)
                        min_y = min(min_y, py)
                        max_x = max(max_x, px + w)
                        max_y = max(max_y, py + h)

            cw = max(1, max_x - min_x)
            ch = max(1, max_y - min_y)
            hx, hy = -min_x, -min_y

            built_frames: list[SpriteFrame] = []
            for f_i in range(total_frames):
                pic_canvas = np.zeros((ch, cw, 4), dtype=np.uint8)
                shad_canvas = np.zeros((ch, cw), dtype=np.uint8)
                b_parts = base_frames[f_i % len(base_frames)] if base_frames else []
                for px, py, pic, shad in b_parts:
                    dx, dy = px - min_x, py - min_y
                    _alpha_over_inplace(pic_canvas, pic, dx, dy)
                    sh, sw = shad.shape
                    shad_canvas[dy : dy + sh, dx : dx + sw] = np.maximum(
                        shad_canvas[dy : dy + sh, dx : dx + sw], shad
                    )

                ov_canvas: np.ndarray | None = None
                if ov_frame_lists:
                    ov_canvas = np.zeros((ch, cw, 4), dtype=np.uint8)
                    for ovf in ov_frame_lists:
                        if not ovf:
                            continue
                        for px, py, pic, _ in ovf[f_i % len(ovf)]:
                            _alpha_over_inplace(ov_canvas, pic, px - min_x, py - min_y)

                built_frames.append(
                    SpriteFrame(
                        picture=pic_canvas,
                        shadow=shad_canvas,
                        hx=hx,
                        hy=hy,
                        overlay=ov_canvas,
                        name=f"{imag_id}_{s.set_id}_d{d_idx}_f{f_i:02d}",
                    )
                )

            dir_name = DIRECTION_NAMES[d_idx] if n_dirs == 8 else f"Dir{d_idx}"
            dirs.append(AnimationDir(d_idx, dir_name, built_frames, footprint=fp))

        anim_sets.append(
            AnimationSet(
                set_id=s.set_id,
                name=sn.label(s.set_id),
                delay_ms=max(20, s.delay_ms) if s.delay_ms > 0 else 100,
                directions=dirs,
            )
        )

    return UnifiedSprite(
        name=entry.name or imag_id,
        source_kind="majesty_cam",
        sets=anim_sets,
        palette_rgb=first_palette,
        imag_id=imag_id,
    )


def load_from_def(
    def_obj: H3Def,
    name: str,
    *,
    fill_selection_holes: bool = False,
    expand_map_hero_8dir: bool = False,
) -> UnifiedSprite:
    """Decode a HoMM3 `.def` sprite into a `UnifiedSprite`.

    If `expand_map_hero_8dir=True` and the sprite has the HoMM3 map-hero layout
    (groups 0..4 standing, 5..9 riding for N, NE, E, SE, S), mirrors SE/E/NE into SW/W/NW
    to produce Majesty-ready 8-direction `Stand (8)` and `Walk (1)` sets.
    """
    sets: list[AnimationSet] = []

    def _decode_group(gid: int) -> list[SpriteFrame]:
        out: list[SpriteFrame] = []
        for fi in def_obj.groups.get(gid, []):
            pic, shad = def_obj.frame_layers(fi.offset, fill_selection_holes=fill_selection_holes)
            h, w = pic.shape[:2]
            out.append(SpriteFrame(picture=pic, shadow=shad, hx=w // 2, hy=int(h * 0.85), name=fi.name))
        return out

    if expand_map_hero_8dir and all(g in def_obj.groups for g in range(10)):
        # Map-hero layout: 0..4 = Stand (N, NE, E, SE, S), 5..9 = Walk (N, NE, E, SE, S)
        # Mirror SE(3)->SW(5), E(2)->W(6), NE(1)->NW(7)
        for set_id, set_name, base_g in ((8, "Stand (8)", 0), (1, "Walk (1)", 5)):
            g_frames = [_decode_group(base_g + i) for i in range(5)]
            dirs: list[AnimationDir] = []
            # N, NE, E, SE, S
            for d in range(5):
                dirs.append(AnimationDir(d, DIRECTION_NAMES[d], g_frames[d]))
            # SW <- mirror(SE), W <- mirror(E), NW <- mirror(NE)
            for d, src_d in ((5, 3), (6, 2), (7, 1)):
                mirrored: list[SpriteFrame] = []
                for fr in g_frames[src_d]:
                    mirrored.append(
                        SpriteFrame(
                            picture=np.ascontiguousarray(fr.picture[:, ::-1, :]),
                            shadow=np.ascontiguousarray(fr.shadow[:, ::-1]),
                            hx=fr.width - fr.hx,
                            hy=fr.hy,
                            name=f"{fr.name}_mir",
                        )
                    )
                dirs.append(AnimationDir(d, DIRECTION_NAMES[d], mirrored))
            sets.append(AnimationSet(set_id=set_id, name=set_name, delay_ms=90, directions=dirs))
    else:
        for gid in sorted(def_obj.groups.keys()):
            frames = _decode_group(gid)
            sets.append(
                AnimationSet(
                    set_id=gid,
                    name=f"Group {gid}",
                    delay_ms=100,
                    directions=[AnimationDir(0, "Dir0", frames)],
                )
            )

    return UnifiedSprite(
        name=name,
        source_kind="homm3_def",
        sets=sets,
        palette_rgb=def_obj.palette.copy(),
    )


def load_from_pak(pak: H3Pak, entry_name: str) -> UnifiedSprite:
    """Decode a HoMM3 HD Edition `.pak` entry into a `UnifiedSprite`."""
    raw_frames = pak.frames(entry_name)
    built: list[SpriteFrame] = []
    for fname, pic, shad_rgba in raw_frames:
        h, w = pic.shape[:2]
        if shad_rgba is not None:
            sh, sw = shad_rgba.shape[:2]
            shad = np.zeros((h, w), dtype=np.uint8)
            ch, cw = min(h, sh), min(w, sw)
            shad[:ch, :cw] = (shad_rgba[:ch, :cw, 3].astype(np.float32) * 0.5).astype(np.uint8)
        else:
            shad = np.zeros((h, w), dtype=np.uint8)
        built.append(SpriteFrame(picture=pic, shadow=shad, hx=w // 2, hy=int(h * 0.85), name=fname))

    return UnifiedSprite(
        name=entry_name,
        source_kind="homm3_pak",
        sets=[
            AnimationSet(
                set_id=0,
                name="HD Frames",
                delay_ms=100,
                directions=[AnimationDir(0, "Dir0", built)],
            )
        ],
    )
