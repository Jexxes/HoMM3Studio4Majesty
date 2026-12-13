"""Convert HoMM3 `.def`/`.pak` or custom PS/AE imported sprites into Majesty `.cam` bundles
for Buildings, Lairs, Enemies, Bosses, and Heroes.
"""

from __future__ import annotations

import copy
import csv
import io
from pathlib import Path

import numpy as np
from PIL import Image

from ..config import StudioConfig
from ..formats.cam import CamArchive
from ..formats.h3_def import H3Def
from ..formats.h3_lod import H3Lod
from ..formats.h3_pak import H3Pak
from ..formats.imag import (
    ImagBlock,
    ImagFrameRef,
    ImagSet,
    ImagSprite,
    make_default_block_prefix,
    make_default_imag_header,
    make_default_set_head,
    read_imag,
)
from ..formats.setnames import SetNameTable
from ..formats.tile import (
    MAX_PALETTE_COLORS,
    decode_splt,
    encode_raw_tile,
    encode_rle_tile,
    encode_splt,
    parse_tile_header,
    tile_set_palette,
)
from ..model.assets import ArtSourceSpec, BuildingSpec, EffectSpec, ItemSpec, UnitSpec
from .importers import import_layered_psd, import_png_sequence, import_sprite_sheet
from .quantize import compile_unified_sprite_to_bundle, quantize_sprite_frames
from .sprite_model import (
    AnimationDir,
    AnimationSet,
    SpriteFrame,
    UnifiedSprite,
    composite_frame_rgba,
    load_from_cam,
    load_from_def,
    load_from_pak,
)


class ArchivePool:
    """Caches opened `.cam`, `.lod`, and `.pak` archives across multiple conversions."""

    def __init__(self, config: StudioConfig) -> None:
        self.config = config
        self._cams: dict[Path, CamArchive] = {}
        self._lods: dict[Path, H3Lod] = {}
        self._paks: dict[Path, H3Pak] = {}

    def get_cam(self, path: Path) -> CamArchive:
        if path not in self._cams:
            self._cams[path] = CamArchive(path)
        return self._cams[path]

    def find_majesty_imag(self, imag_id: str) -> tuple[CamArchive, bytes]:
        for folder in (self.config.data_mx_dir, self.config.data_dir):
            for name in ("mx_maindata.cam", "maindata.cam"):
                p = folder / name
                if p.exists():
                    cam = self.get_cam(p)
                    if cam.find_entry("IMAG", imag_id) is not None:
                        return cam, cam.find("IMAG", imag_id)
        raise KeyError(f"Template IMAG '{imag_id}' not found in Majesty Data/DataMX")

    def get_lod(self, archive_name: str) -> H3Lod:
        p = Path(archive_name)
        if not p.is_absolute():
            p = Path(self.config.homm3_data_dir) / archive_name
        if p not in self._lods:
            self._lods[p] = H3Lod(p)
        return self._lods[p]

    def get_pak(self, archive_name: str) -> H3Pak:
        p = Path(archive_name)
        if not p.is_absolute():
            p = Path(self.config.homm3_hd_data_dir) / archive_name
        if p not in self._paks:
            self._paks[p] = H3Pak(p)
        return self._paks[p]

    def close(self) -> None:
        for pak in self._paks.values():
            pak.close()
        self._paks.clear()


def load_art_source(
    art: ArtSourceSpec,
    pool: ArchivePool,
    *,
    expand_map_hero_8dir: bool = False,
) -> UnifiedSprite:
    """Load an `ArtSourceSpec` into a `UnifiedSprite`."""
    if art.kind == "homm3_def":
        lod = pool.get_lod(art.archive)
        def_obj = H3Def(lod.read(art.entry))
        return load_from_def(
            def_obj,
            Path(art.entry).stem,
            fill_selection_holes=art.fill_selection_holes,
            expand_map_hero_8dir=expand_map_hero_8dir,
        )
    if art.kind == "homm3_pak":
        pak = pool.get_pak(art.archive)
        return load_from_pak(pak, art.entry)
    if art.kind == "majesty_cam":
        cam, _ = pool.find_majesty_imag(art.entry)
        return load_from_cam(cam, art.entry, SetNameTable())
    if art.kind == "imported_png_seq":
        return import_png_sequence(art.archive)
    if art.kind == "imported_sheet":
        return import_sprite_sheet(art.archive)
    if art.kind == "imported_psd":
        return import_layered_psd(art.archive)
    raise ValueError(f"Unknown art source kind: {art.kind}")


def _scale_frame(fr: SpriteFrame, scale: float, *, smooth: bool = False) -> SpriteFrame:
    if abs(scale - 1.0) < 1e-4:
        return fr
    nw = max(1, int(round(fr.width * scale)))
    nh = max(1, int(round(fr.height * scale)))
    # Use Lanczos when downscaling HD art or when smooth scaling is requested (e.g. buildings), Nearest for crisp pixel art
    resample = Image.Resampling.LANCZOS if (smooth or scale < 1.0) else Image.Resampling.NEAREST
    pic = np.asarray(Image.fromarray(fr.picture, mode="RGBA").resize((nw, nh), resample), dtype=np.uint8)
    shad = np.asarray(
        Image.fromarray(fr.shadow, mode="L").resize((nw, nh), Image.Resampling.NEAREST), dtype=np.uint8
    )
    ov = None
    if fr.overlay is not None:
        ov = np.asarray(Image.fromarray(fr.overlay, mode="RGBA").resize((nw, nh), resample), dtype=np.uint8)
    return SpriteFrame(
        picture=pic,
        shadow=shad,
        hx=int(round(fr.hx * scale)),
        hy=int(round(fr.hy * scale)),
        overlay=ov,
        name=fr.name,
    )


def _make_sized_icon(
    fr: SpriteFrame,
    w: int,
    h: int,
    bg_rgb: tuple[int, int, int] = (24, 22, 20),
    margin: int = 4,
) -> SpriteFrame:
    """Create a centered `w x h` opaque Interface/Portrait icon from a sprite frame."""
    comp = composite_frame_rgba(fr, show_shadow=False, show_overlay=True)
    ys, xs = np.nonzero(comp[:, :, 3] >= 128)
    if len(xs) > 0:
        crop = comp[int(ys.min()) : int(ys.max()) + 1, int(xs.min()) : int(xs.max()) + 1]
    else:
        crop = comp
    ch, cw = crop.shape[:2]
    avail_w = max(1, w - 2 * margin)
    avail_h = max(1, h - 2 * margin)
    scale = min(avail_w / max(1, cw), avail_h / max(1, ch))
    nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
    resized = np.asarray(
        Image.fromarray(crop, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS), dtype=np.uint8
    )
    canvas = np.zeros((h, w, 4), dtype=np.uint8)
    canvas[:, :, 0] = bg_rgb[0]
    canvas[:, :, 1] = bg_rgb[1]
    canvas[:, :, 2] = bg_rgb[2]
    canvas[:, :, 3] = 255
    ox = (w - nw) // 2
    oy = (h - nh) // 2
    alpha = resized[:, :, 3:4].astype(np.float32) / 255.0
    dst = canvas[oy : oy + nh, ox : ox + nw, :3].astype(np.float32)
    src = resized[:, :, :3].astype(np.float32)
    canvas[oy : oy + nh, ox : ox + nw, :3] = np.clip(src * alpha + dst * (1.0 - alpha), 0, 255).astype(
        np.uint8
    )
    return SpriteFrame(picture=canvas, shadow=np.zeros((h, w), dtype=np.uint8), hx=0, hy=0, name=f"icon_{w}x{h}")


def _make_icon_100x100(fr: SpriteFrame, bg_rgb: tuple[int, int, int] = (24, 22, 20)) -> SpriteFrame:
    """Create a centered 100x100 opaque Interface icon (set 1000) from a sprite frame."""
    return _make_sized_icon(fr, 100, 100, bg_rgb=bg_rgb, margin=4)


def _copy_template_set(
    tpl_set: ImagSet,
    tpl_cam: CamArchive,
    out_tiles: list[bytes],
    out_pals: list[bytes],
    tile_map: dict[int, int],
    pal_map: dict[int, int],
) -> ImagSet:
    """Deep-copy an `ImagSet` from a Majesty template `.cam`, remapping its TILE and SPLT indices."""
    cloned = copy.deepcopy(tpl_set)
    for blk in cloned.blocks:
        for ref in blk.frames:
            if ref.is_position_only:
                continue
            if ref.tile_id not in tile_map:
                t_blob = tpl_cam.get_by_index("TILE", ref.tile_id)
                th = parse_tile_header(t_blob)
                if th.pal not in pal_map:
                    pal_map[th.pal] = len(out_pals)
                    out_pals.append(tpl_cam.get_by_index("SPLT", th.pal))
                new_pal = pal_map[th.pal]
                tile_map[ref.tile_id] = len(out_tiles)
                out_tiles.append(tile_set_palette(t_blob, new_pal))
            ref.tile_id = tile_map[ref.tile_id]
    return cloned


def _anchor_building_frame(
    fr: SpriteFrame,
    footprint: tuple[int, int, int, int],
    offset_x: int,
    offset_y: int,
) -> tuple[int, int]:
    """Compute `(hx, hy)` placing bottom-center of opaque pixels on the footprint front edge."""
    ys, xs = np.nonzero(fr.picture[:, :, 3] >= 128)
    if len(xs) > 0:
        cx = int((xs.min() + xs.max()) // 2)
        bottom_y = int(ys.max())
    else:
        cx, bottom_y = fr.width // 2, fr.height - 1
    fp_cx = (footprint[0] + footprint[2]) // 2
    fp_bottom = footprint[3]
    hx = cx - fp_cx - offset_x
    hy = bottom_y - fp_bottom - offset_y
    fr.hx = hx
    fr.hy = hy
    return hx, hy


def convert_building_to_bundle(spec: BuildingSpec, pool: ArchivePool) -> dict:
    """Convert a `BuildingSpec` into a Majesty `.cam` bundle inheriting footprint, rubble, dust & fire."""
    tpl_cam, tpl_imag_bytes = pool.find_majesty_imag(spec.template_building_id)
    tpl_imag = read_imag(tpl_imag_bytes)

    # Find template footprint from set 208 or 192
    footprint: tuple[int, int, int, int] = (-64, -32, 64, 32)
    for sid in (208, 192, 96):
        s = tpl_imag.get_set(sid)
        if s and s.blocks:
            fp = s.blocks[0].get_footprint(tpl_imag.version)
            if fp is not None:
                footprint = fp
                break

    src_sprite = load_art_source(spec.art, pool, expand_map_hero_8dir=False)
    fr0 = src_sprite.first_frame()
    if fr0 is None:
        raise ValueError(f"Art source for building '{spec.name}' has no frames")

    # Determine scale: auto-fit opaque width to template footprint width if scale <= 0
    if spec.art.scale > 0.0:
        scale = spec.art.scale
    else:
        ys, xs = np.nonzero(fr0.picture[:, :, 3] >= 128)
        opaque_w = int(xs.max() - xs.min() + 1) if len(xs) > 0 else fr0.width
        fp_w = max(32, footprint[2] - footprint[0])
        scale = fp_w / max(1, opaque_w)

    scaled = _scale_frame(fr0, scale, smooth=True)
    hx, hy = _anchor_building_frame(scaled, footprint, spec.art.offset_x, spec.art.offset_y)

    # Optional custom construction stages (sets 80..83)
    stage_frames: list[SpriteFrame] = []
    for stage_art in spec.build_stage_arts[:4]:
        st_sprite = load_art_source(stage_art, pool, expand_map_hero_8dir=False)
        st_fr = st_sprite.first_frame()
        if st_fr is None:
            raise ValueError(f"Construction stage art for building '{spec.name}' has no frames")
        st_scale = stage_art.scale if stage_art.scale > 0.0 else scale
        st_scaled = _scale_frame(st_fr, st_scale, smooth=True)
        _anchor_building_frame(st_scaled, footprint, stage_art.offset_x, stage_art.offset_y)
        stage_frames.append(st_scaled)

    # Quantize main building + 100x100 icon + optional construction stages
    icon_fr = _make_icon_100x100(scaled)
    pal_rgb, encoded_list = quantize_sprite_frames(
        [scaled, icon_fr, *stage_frames], max_colors=min(MAX_PALETTE_COLORS, spec.art.max_colors)
    )
    bldg_idx, bldg_mask = encoded_list[0]
    icon_idx, _ = encoded_list[1]

    # Build 3 brightness palettes (100% intact, 72% damaged, 45% heavily damaged)
    def _darken(colors: list[tuple[int, int, int]], factor: float) -> list[tuple[int, int, int]]:
        return [(int(r * factor), int(g * factor), int(b * factor)) for r, g, b in colors]

    pals: list[bytes] = [
        encode_splt(pal_rgb),
        encode_splt(_darken(pal_rgb, 0.72)),
        encode_splt(_darken(pal_rgb, 0.45)),
    ]
    tiles: list[bytes] = [
        encode_rle_tile(scaled.width, scaled.height, bldg_idx, bldg_mask, hx, hy, pal=0),
        encode_rle_tile(scaled.width, scaled.height, bldg_idx, bldg_mask, hx, hy, pal=1),
        encode_rle_tile(scaled.width, scaled.height, bldg_idx, bldg_mask, hx, hy, pal=2),
        encode_raw_tile(100, 100, icon_idx, pal=0),
    ]
    stage_tile_ids: list[int] = []
    for st_fr, (st_idx, st_mask) in zip(stage_frames, encoded_list[2:]):
        stage_tile_ids.append(len(tiles))
        tiles.append(encode_rle_tile(st_fr.width, st_fr.height, st_idx, st_mask, st_fr.hx, st_fr.hy, pal=0))

    # Replace intact/damage/icon sets with our new tiles; keep rubble (224), crumble (240), fire overlays,
    # and replace build (80..83) when custom build_stage_arts are provided
    intact_sets = {192, 208, 209, 400, 96, 97}
    mid_dmg_sets = {98, 99}
    heavy_dmg_sets = {100, 101, 102, 103}
    build_sets = {80, 81, 82, 83}

    out_sets: list[ImagSet] = []
    tpl_tile_map: dict[int, int] = {}
    tpl_pal_map: dict[int, int] = {}

    for tpl_s in tpl_imag.sets:
        sid = tpl_s.set_id
        if sid in intact_sets or sid in mid_dmg_sets or sid in heavy_dmg_sets:
            tid = 0 if sid in intact_sets else (1 if sid in mid_dmg_sets else 2)
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                blk.layers = 1
                blk.frames = [ImagFrameRef(0, 0, tid, 0)]
            out_sets.append(cloned)
        elif sid == 1000:
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                blk.layers = 1
                blk.frames = [ImagFrameRef(0, 0, 3, 0)]
            out_sets.append(cloned)
        elif stage_tile_ids and sid in build_sets:
            tid = stage_tile_ids[min(sid - 80, len(stage_tile_ids) - 1)]
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                blk.layers = 1
                blk.frames = [ImagFrameRef(0, 0, tid, 0)]
            out_sets.append(cloned)
        else:
            # Keep rubble (224), crumble (240), build stages (80..83 if no override), and fire overlays (0x01000000+n)
            out_sets.append(_copy_template_set(tpl_s, tpl_cam, tiles, pals, tpl_tile_map, tpl_pal_map))

    new_imag = ImagSprite(tpl_imag.version, tpl_imag.header_raw, out_sets)
    return {
        "imags": [(spec.image_id, spec.name[:15], new_imag)],
        "tiles": tiles,
        "pals": pals,
    }


def convert_unit_to_bundle(spec: UnitSpec, pool: ArchivePool) -> dict:
    """Convert a `UnitSpec` into a Majesty 8-dir `.cam` bundle inheriting all template unit sets (`BVP1` / `AVL1`)."""
    tpl_id = spec.template_unit_id or ("AVL1" if spec.kind == "hero" else "BVP1")
    tpl_cam, tpl_imag_bytes = pool.find_majesty_imag(tpl_id)
    tpl_imag = read_imag(tpl_imag_bytes)

    src_sprite = load_art_source(spec.art, pool, expand_map_hero_8dir=True)
    scale = spec.art.scale if spec.art.scale > 0.0 else 1.10

    # Scale all frames and ensure 8 directions
    scaled_sets: dict[int, AnimationSet] = {}
    for s in src_sprite.sets:
        new_dirs: list[AnimationDir] = []
        for d in s.directions:
            new_frames = []
            for fr in d.frames:
                sf = _scale_frame(fr, scale)
                sf.hx -= spec.art.offset_x
                sf.hy -= spec.art.offset_y
                new_frames.append(sf)
            new_dirs.append(AnimationDir(d.direction_index, d.name, new_frames, footprint=d.footprint))
        if len(new_dirs) == 1:
            base_d = new_dirs[0]
            new_dirs = [
                AnimationDir(i, f"Dir{i}", copy.deepcopy(base_d.frames), footprint=base_d.footprint)
                for i in range(8)
            ]
        scaled_sets[s.set_id] = AnimationSet(s.set_id, s.name, s.delay_ms, new_dirs)

    first_any = next(iter(scaled_sets.values()))
    stand_set = scaled_sets.get(8, first_any)
    walk_set = scaled_sets.get(1, stand_set)
    anim_sources: dict[int, AnimationSet] = {
        1: walk_set,
        8: stand_set,
        16: scaled_sets.get(16, walk_set),
        64: scaled_sets.get(64, stand_set),
        96: scaled_sets.get(96, stand_set),
        128: scaled_sets.get(128, stand_set),
    }

    south_stand = stand_set.directions[4].frames[0] if len(stand_set.directions) > 4 else stand_set.directions[0].frames[0]
    die_src = anim_sources[96]
    south_dead = (
        die_src.directions[4].frames[-1]
        if len(die_src.directions) > 4
        else die_src.directions[0].frames[-1]
    )
    hotspot_fr = SpriteFrame(
        picture=south_stand.picture,
        shadow=np.zeros((south_stand.height, south_stand.width), dtype=np.uint8),
        hx=south_stand.hx,
        hy=south_stand.hy,
        overlay=south_stand.overlay,
        name="hotspot",
    )

    # Collect all frames that need quantization into one shared SPLT (pal=0)
    frames_to_encode: list[SpriteFrame] = []
    frame_is_raw: list[bool] = []
    anim_tile_refs: dict[tuple[int, int, int], int] = {}

    for sid, anim in anim_sources.items():
        if not tpl_imag.get_set(sid):
            continue
        for bi, d in enumerate(anim.directions):
            for fi, fr in enumerate(d.frames):
                key = (sid, bi, fi)
                anim_tile_refs[key] = len(frames_to_encode)
                frames_to_encode.append(fr)
                frame_is_raw.append(False)

    dead_mode = spec.dead_art_mode or "gravestone"
    dead_tid: int | None = None
    if tpl_imag.get_set(224):
        if dead_mode == "custom" and spec.dead_art is not None:
            d_sprite = load_art_source(spec.dead_art, pool, expand_map_hero_8dir=False)
            d_fr = d_sprite.first_frame()
            if d_fr is None:
                raise ValueError(f"Custom dead art for unit '{spec.name}' has no frames")
            d_scale = spec.dead_art.scale if spec.dead_art.scale > 0.0 else 1.0
            d_scaled = _scale_frame(d_fr, d_scale)
            ys, xs = np.nonzero(d_scaled.picture[:, :, 3] >= 128)
            if len(xs) > 0:
                d_scaled.hx = int((xs.min() + xs.max()) // 2) - spec.dead_art.offset_x
                d_scaled.hy = int(ys.max()) - spec.dead_art.offset_y
            else:
                d_scaled.hx = d_scaled.width // 2 - spec.dead_art.offset_x
                d_scaled.hy = d_scaled.height - 1 - spec.dead_art.offset_y
            dead_tid = len(frames_to_encode)
            frames_to_encode.append(d_scaled)
            frame_is_raw.append(False)
        elif dead_mode == "last_frame":
            dead_tid = len(frames_to_encode)
            frames_to_encode.append(south_dead)
            frame_is_raw.append(False)

    hotspot_tid: int | None = None
    if tpl_imag.get_set(400):
        hotspot_tid = len(frames_to_encode)
        frames_to_encode.append(hotspot_fr)
        frame_is_raw.append(False)

    icon_specs = {1000: (100, 100, 4), 1001: (200, 245, 4), 1002: (25, 25, 1)}
    icon_tids: dict[int, int] = {}
    for icon_sid, (iw, ih, margin) in icon_specs.items():
        if tpl_imag.get_set(icon_sid):
            icon_tids[icon_sid] = len(frames_to_encode)
            frames_to_encode.append(_make_sized_icon(south_stand, iw, ih, margin=margin))
            frame_is_raw.append(True)

    pal_rgb, encoded_list = quantize_sprite_frames(
        frames_to_encode,
        max_colors=min(MAX_PALETTE_COLORS, spec.art.max_colors),
    )
    pals: list[bytes] = [encode_splt(pal_rgb)]
    tiles: list[bytes] = []
    for fr, is_raw, (idx, mask) in zip(frames_to_encode, frame_is_raw, encoded_list):
        if is_raw:
            tiles.append(encode_raw_tile(fr.width, fr.height, idx, pal=0))
        else:
            tiles.append(encode_rle_tile(fr.width, fr.height, idx, mask, fr.hx, fr.hy, pal=0))

    out_sets: list[ImagSet] = []
    tpl_tile_map: dict[int, int] = {}
    tpl_pal_map: dict[int, int] = {}

    for tpl_s in tpl_imag.sets:
        sid = tpl_s.set_id
        if sid in anim_sources:
            anim = anim_sources[sid]
            cloned = copy.deepcopy(tpl_s)
            for bi, blk in enumerate(cloned.blocks):
                d_idx = bi % len(anim.directions)
                n_src = max(1, len(anim.directions[d_idx].frames))
                n_tpl = max(1, len(blk.frames) // max(1, blk.layers))
                blk.layers = 1
                blk.frames = [
                    ImagFrameRef(0, 0, anim_tile_refs[(sid, d_idx, k % n_src)], 0)
                    for k in range(n_tpl)
                ]
            out_sets.append(cloned)
        elif sid == 224:
            if dead_tid is not None:
                cloned = copy.deepcopy(tpl_s)
                for blk in cloned.blocks:
                    blk.layers = 1
                    blk.frames = [ImagFrameRef(0, 0, dead_tid, 0)]
                out_sets.append(cloned)
            elif dead_mode == "gravestone":
                avl_cam, avl_raw = pool.find_majesty_imag("AVL1")
                avl_set = read_imag(avl_raw).get_set(224)
                if avl_set is not None:
                    grave_tile_map: dict[int, int] = {}
                    grave_pal_map: dict[int, int] = {}
                    grave_set = _copy_template_set(
                        avl_set, avl_cam, tiles, pals, grave_tile_map, grave_pal_map
                    )
                    if spec.kind != "hero":
                        for new_pidx in grave_pal_map.values():
                            arr = decode_splt(pals[new_pidx])
                            buf = bytearray(pals[new_pidx])
                            for ci in range(1, MAX_PALETTE_COLORS):
                                off = 8 + 4 * ci
                                buf[off] = int(arr[ci, 0] * 0.72)
                                buf[off + 1] = int(arr[ci, 1] * 0.52)
                                buf[off + 2] = int(arr[ci, 2] * 0.58)
                            pals[new_pidx] = bytes(buf)
                    out_sets.append(grave_set)
                else:
                    out_sets.append(_copy_template_set(tpl_s, tpl_cam, tiles, pals, tpl_tile_map, tpl_pal_map))
            else:
                out_sets.append(_copy_template_set(tpl_s, tpl_cam, tiles, pals, tpl_tile_map, tpl_pal_map))
        elif sid == 400 and hotspot_tid is not None:
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                blk.layers = 1
                blk.frames = [ImagFrameRef(0, 0, hotspot_tid, 0)]
            out_sets.append(cloned)
        elif sid in icon_tids:
            tid = icon_tids[sid]
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                blk.layers = 1
                blk.frames = [ImagFrameRef(0, 0, tid, 0)]
            out_sets.append(cloned)
        else:
            # Preserve Minimap dot (300) and any other template sets verbatim
            out_sets.append(_copy_template_set(tpl_s, tpl_cam, tiles, pals, tpl_tile_map, tpl_pal_map))

    # Monster templates (e.g. BVP1 Minotaur) lack set 128 (Cast); clone Attack (16) or Stand (8)
    # so custom monsters/bosses can execute Actions using <ImageSet value="Cast"/>.
    if not any(s.set_id == 128 for s in out_sets):
        src_cast = next((s for s in out_sets if s.set_id == 16), None) or next(
            (s for s in out_sets if s.set_id == 8), None
        )
        if src_cast is not None:
            cast_set = copy.deepcopy(src_cast)
            cast_set.set_id = 128
            out_sets.append(cast_set)

    new_imag = ImagSprite(tpl_imag.version, tpl_imag.header_raw, out_sets)
    return {
        "imags": [(spec.image_id, spec.name[:15], new_imag)],
        "tiles": tiles,
        "pals": pals,
    }


HOMM3_NOTABLE_ARTIFACTS: list[tuple[int, str]] = [
    (7, "Centaur's Axe"),
    (10, "Ogre's Club of Havoc"),
    (11, "Sword of Hellfire"),
    (12, "Titan's Gladius"),
    (13, "Shield of the Dwarven Lords"),
    (17, "Sentinel's Shield"),
    (19, "Helm of the Alabaster Unicorn"),
    (24, "Thunder Helmet"),
    (25, "Breastplate of Petrified Wood"),
    (30, "Titan's Cuirass"),
    (60, "Bow of Elven Cherrywood"),
    (94, "Ring of Vitality"),
    (98, "Boots of Speed"),
    (128, "Armageddon's Blade"),
    (129, "Angelic Alliance"),
]


def homm3_artifact_map_def(artifact_index: int) -> str:
    """Return the HoMM3 adventure-map `.def` filename for `artifact_index` (skips `AVA0128.def`, Pandora's Box)."""
    ava_num = artifact_index + 1 if artifact_index >= 128 else artifact_index
    return f"AVA{ava_num:04d}.def"


def load_homm3_artifact_names(pool: ArchivePool) -> list[tuple[int, str]]:
    """Parse `artraits.txt` from `H3bitmap.lod` into `(index, name)` pairs, with static fallback."""
    try:
        raw = pool.get_lod("H3bitmap.lod").read("artraits.txt").decode("latin-1", errors="replace")
        rows = list(csv.reader(io.StringIO(raw), delimiter="\t"))
        parsed: list[tuple[int, str]] = []
        for idx, row in enumerate(rows[2:]):
            if row and row[0].strip():
                parsed.append((idx, row[0].strip()))
        if parsed:
            return parsed
    except Exception:
        pass
    return list(HOMM3_NOTABLE_ARTIFACTS)


def _make_artifact_icon_100x100(pic: np.ndarray) -> SpriteFrame:
    """Scale a 44x44 HoMM3 `Artifact.def` frame 2x and center on a 100x100 darkest-color canvas."""
    h, w = pic.shape[:2]
    ys, xs = np.nonzero(pic[:, :, 3] >= 128)
    if len(xs) > 0:
        rgb_vals = pic[ys, xs, :3]
        lum = rgb_vals.astype(np.int32).sum(axis=1)
        darkest = rgb_vals[int(np.argmin(lum))]
        bg_rgb = (int(darkest[0]), int(darkest[1]), int(darkest[2]))
    else:
        bg_rgb = (24, 22, 20)

    scale = 2 if max(w, h) <= 48 else min(92.0 / max(1, w), 92.0 / max(1, h))
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    resample = Image.Resampling.NEAREST if scale >= 1.5 else Image.Resampling.LANCZOS
    resized = np.asarray(Image.fromarray(pic, mode="RGBA").resize((nw, nh), resample), dtype=np.uint8)

    canvas = np.zeros((100, 100, 4), dtype=np.uint8)
    canvas[:, :, 0] = bg_rgb[0]
    canvas[:, :, 1] = bg_rgb[1]
    canvas[:, :, 2] = bg_rgb[2]
    canvas[:, :, 3] = 255
    ox = (100 - nw) // 2
    oy = (100 - nh) // 2
    alpha = resized[:, :, 3:4].astype(np.float32) / 255.0
    dst = canvas[oy : oy + nh, ox : ox + nw, :3].astype(np.float32)
    src = resized[:, :, :3].astype(np.float32)
    canvas[oy : oy + nh, ox : ox + nw, :3] = np.clip(src * alpha + dst * (1.0 - alpha), 0, 255).astype(np.uint8)
    return SpriteFrame(picture=canvas, shadow=np.zeros((100, 100), dtype=np.uint8), hx=0, hy=0, name="icon")


def convert_item_to_bundle(spec: ItemSpec, pool: ArchivePool) -> dict:
    """Convert an `ItemSpec` into a Majesty `.cam` bundle on `AVk4`'s layout (set 208 map, 300 sparkle, 1000 icon)."""
    tpl_cam, tpl_imag_bytes = pool.find_majesty_imag("AVk4")
    tpl_imag = read_imag(tpl_imag_bytes)

    if spec.art_mode == "homm3_artifact":
        lod = pool.get_lod(spec.art.archive or "H3sprite.lod")
        ava_name = homm3_artifact_map_def(spec.artifact_index)
        ava_def = H3Def(lod.read(ava_name))
        src_sprite = load_from_def(ava_def, Path(ava_name).stem, fill_selection_holes=False, expand_map_hero_8dir=False)
        raw_frames = src_sprite.sets[0].directions[0].frames if (src_sprite.sets and src_sprite.sets[0].directions) else []
        icon_fr: SpriteFrame | None = None
        try:
            art_def = H3Def(lod.read("Artifact.def"))
            g0 = art_def.groups.get(min(art_def.groups), [])
            if 0 <= spec.artifact_index < len(g0):
                art_pic, _ = art_def.frame_layers(g0[spec.artifact_index].offset, fill_selection_holes=False)
                icon_fr = _make_artifact_icon_100x100(art_pic)
        except Exception:
            icon_fr = None
    else:
        src_sprite = load_art_source(spec.art, pool, expand_map_hero_8dir=False)
        raw_frames = []
        for s in src_sprite.sets:
            if s.directions and s.directions[0].frames:
                raw_frames = s.directions[0].frames
                break
        icon_fr = None

    if not raw_frames:
        raise ValueError(f"Art source for item '{spec.name}' has no frames")

    scale = spec.art.scale if spec.art.scale > 0.0 else 1.0
    frames = [_scale_frame(fr, scale) for fr in raw_frames]

    # Center anchor on frame 0 opaque bounding box
    fr0 = frames[0]
    ys, xs = np.nonzero(fr0.picture[:, :, 3] >= 128)
    if len(xs) > 0:
        hx = int((xs.min() + xs.max() + 1) // 2) - spec.art.offset_x
        hy = int((ys.min() + ys.max() + 1) // 2) - spec.art.offset_y
    else:
        hx = fr0.width // 2 - spec.art.offset_x
        hy = fr0.height // 2 - spec.art.offset_y
    for fr in frames:
        fr.hx = hx
        fr.hy = hy

    if icon_fr is None:
        icon_fr = _make_icon_100x100(frames[0])

    max_colors = min(MAX_PALETTE_COLORS, spec.art.max_colors)
    pal_rgb, encoded_list = quantize_sprite_frames(frames + [icon_fr], max_colors=max_colors)
    pals: list[bytes] = [encode_splt(pal_rgb)]
    tiles: list[bytes] = []
    map_tile_ids: list[int] = []
    for i, fr in enumerate(frames):
        idx, mask = encoded_list[i]
        tiles.append(encode_rle_tile(fr.width, fr.height, idx, mask, hx, hy, pal=0))
        map_tile_ids.append(len(tiles) - 1)
    icon_idx, _ = encoded_list[-1]
    tiles.append(encode_raw_tile(100, 100, icon_idx, pal=0))
    icon_tile_id = len(tiles) - 1

    out_sets: list[ImagSet] = []
    tpl_tile_map: dict[int, int] = {}
    tpl_pal_map: dict[int, int] = {}
    for tpl_s in tpl_imag.sets:
        sid = tpl_s.set_id
        if sid == 208:
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                n = max(1, len(blk.frames))
                blk.layers = 1
                blk.frames = [
                    ImagFrameRef(0, 0, map_tile_ids[k * len(map_tile_ids) // n], 0)
                    for k in range(n)
                ]
            out_sets.append(cloned)
        elif sid == 1000:
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                blk.layers = 1
                blk.frames = [ImagFrameRef(0, 0, icon_tile_id, 0)]
            out_sets.append(cloned)
        else:
            # Keep sparkle (300) and any auxiliary template sets
            out_sets.append(_copy_template_set(tpl_s, tpl_cam, tiles, pals, tpl_tile_map, tpl_pal_map))

    new_imag = ImagSprite(tpl_imag.version, tpl_imag.header_raw, out_sets)
    return {
        "imags": [(spec.image_id, spec.name[:15], new_imag)],
        "tiles": tiles,
        "pals": pals,
    }


HOMM3_NOTABLE_EFFECTS: list[tuple[str, str, str, float]] = [
    ("C04SPE0.def", "Death Ripple (Dark Skull Burst)", "center", 0.6),
    ("C01SPW.DEF", "Bless / Chalice", "foot", 0.8),
    ("C03SPA0.def", "Lightning Bolt", "bolt", 1.0),
    ("C03SPA1.def", "Lightning Hit Sparks", "center", 1.0),
    ("C07SPF0.def", "Fireball Explosion", "center", 0.75),
    ("C06SPW0.def", "Frost Ring", "center", 0.7),
    ("C09SPF0.def", "Inferno", "center", 0.7),
    ("C10SPA0.def", "Chain Lightning", "center", 0.75),
    ("C05SPE0.def", "Implosion", "center", 0.7),
    ("C03SPW0.def", "Cure", "center", 0.75),
    ("C13SPW0.def", "Prayer", "foot", 0.75),
    ("C14SPE0.def", "Animate Dead", "foot", 0.75),
]


def _clean_stray_marker_rows(fr: SpriteFrame) -> SpriteFrame:
    """Clear stray full-width top-row marker lines present in some HoMM3 spell .defs (e.g. C03SPA1)."""
    alpha = fr.picture[:, :, 3] >= 128
    total_opaque = int(np.count_nonzero(alpha))
    if fr.height > 0 and fr.width > 0 and total_opaque > 0 and total_opaque < 2 * fr.width:
        row0_opaque = int(np.count_nonzero(alpha[0]))
        if row0_opaque > fr.width // 2:
            pic = fr.picture.copy()
            pic[0, :, :] = 0
            shad = fr.shadow.copy()
            shad[0, :] = 0
            return SpriteFrame(
                picture=pic,
                shadow=shad,
                hx=fr.hx,
                hy=fr.hy,
                overlay=fr.overlay,
                name=fr.name,
            )
    return fr


def convert_effect_to_bundle(spec: EffectSpec, pool: ArchivePool) -> dict:
    """Convert an `EffectSpec` (Overlay or Projectile) into a Majesty `.cam` bundle."""
    if spec.kind == "projectile":
        default_tpl = "WPa2"
    elif spec.anchor_mode == "bolt":
        default_tpl = "WRC1"
    else:
        default_tpl = "HRB1"
    tpl_id = (spec.template_effect_id or default_tpl).strip()
    try:
        _, tpl_imag_bytes = pool.find_majesty_imag(tpl_id)
        tpl_imag = read_imag(tpl_imag_bytes)
    except (KeyError, ValueError):
        _, tpl_imag_bytes = pool.find_majesty_imag(default_tpl)
        tpl_imag = read_imag(tpl_imag_bytes)

    src_sprite = load_art_source(spec.art, pool, expand_map_hero_8dir=False)
    raw_frames: list[SpriteFrame] = []
    for s in src_sprite.sets:
        if s.directions and s.directions[0].frames:
            raw_frames = s.directions[0].frames
            break
    if not raw_frames:
        raise ValueError(f"Art source for effect '{spec.name}' has no frames")

    scale = spec.art.scale if spec.art.scale > 0.0 else 1.0
    frames = [_clean_stray_marker_rows(_scale_frame(fr, scale)) for fr in raw_frames]

    # Union opaque bounding box across all non-empty frames
    boxes: list[tuple[int, int, int, int]] = []
    for fr in frames:
        ys, xs = np.nonzero(fr.picture[:, :, 3] >= 128)
        if len(xs) > 0:
            boxes.append((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    if boxes:
        ux0 = min(b[0] for b in boxes)
        uy0 = min(b[1] for b in boxes)
        ux1 = max(b[2] for b in boxes)
        uy1 = max(b[3] for b in boxes)
    else:
        ux0, uy0, ux1, uy1 = 0, 0, frames[0].width, frames[0].height

    max_colors = min(MAX_PALETTE_COLORS, spec.art.max_colors)
    pal_rgb, encoded_list = quantize_sprite_frames(frames, max_colors=max_colors)

    pals: list[bytes] = [encode_splt(pal_rgb)]
    tiles: list[bytes] = []

    if spec.anchor_mode == "bolt":
        flash_rgb = [
            (min(255, int(r + (255 - r) * 0.4)), min(255, int(g + (255 - g) * 0.4)), min(255, int(b + (255 - b) * 0.4)))
            for r, g, b in pal_rgb
        ]
        dim_rgb = [(int(r * 0.6), int(g * 0.6), int(b * 0.6)) for r, g, b in pal_rgb]
        pals.extend([encode_splt(flash_rgb), encode_splt(dim_rgb)])

        fr0 = frames[0]
        idx0, mask0 = encoded_list[0]
        hx = (ux0 + ux1) // 2 - spec.art.offset_x
        hy = max(uy0 + 1, uy1 - 3) - spec.art.offset_y
        span = max(2, uy1 - uy0)
        bolt_cache: dict[tuple[int, int, int], int] = {}

        def _bolt_tile(y_start: int, y_end: int, pal_idx: int) -> int:
            key = (y_start, y_end, pal_idx)
            if key not in bolt_cache:
                rows = max(1, y_end - y_start)
                slice_idx = idx0[y_start:y_end, :]
                slice_mask = mask0[y_start:y_end, :]
                bolt_cache[key] = len(tiles)
                tiles.append(encode_rle_tile(fr0.width, rows, slice_idx, slice_mask, hx, hy - y_start, pal=pal_idx))
            return bolt_cache[key]

        def _bolt_seq(n: int) -> list[int]:
            if n == 7:
                plan = [
                    (uy0, uy0 + max(1, span * 3 // 10), 0),
                    (uy0, uy0 + max(2, span * 65 // 100), 0),
                    (uy0, uy1, 1),
                    (uy0, uy1, 0),
                    (uy0, uy1, 1),
                    (uy0, uy1, 2),
                    (uy0, uy0 + max(1, span // 2), 2),
                ]
            else:
                plan = []
                for k in range(max(1, n)):
                    frac = (k + 1) / max(1, n)
                    if frac < 0.4:
                        ye = uy0 + max(1, int(round(span * (frac / 0.4))))
                        p = 0
                    elif frac < 0.75:
                        ye = uy1
                        p = 1 if (k % 2 == 0) else 0
                    else:
                        ye = uy0 + max(1, int(round(span * (1.0 - (frac - 0.75) * 2.0))))
                        p = 2
                    plan.append((uy0, max(uy0 + 1, min(uy1, ye)), p))
            return [_bolt_tile(a, b, p) for a, b, p in plan]

        out_sets: list[ImagSet] = []
        for tpl_s in tpl_imag.sets:
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                n = max(1, len(blk.frames))
                tids = _bolt_seq(n)
                blk.layers = 1
                blk.frames = [ImagFrameRef(0, 0, tid, 0) for tid in tids]
            out_sets.append(cloned)
    else:
        hx = (ux0 + ux1) // 2 - spec.art.offset_x
        if spec.anchor_mode == "foot":
            hy = uy1 - spec.art.offset_y
        else:
            hy = (uy0 + uy1) // 2 - spec.art.offset_y

        base_tile_ids: list[int] = []
        for fr, (idx, mask) in zip(frames, encoded_list):
            tiles.append(encode_rle_tile(fr.width, fr.height, idx, mask, hx, hy, pal=0))
            base_tile_ids.append(len(tiles) - 1)

        out_sets = []
        for tpl_s in tpl_imag.sets:
            cloned = copy.deepcopy(tpl_s)
            for blk in cloned.blocks:
                n = max(1, len(blk.frames))
                blk.layers = 1
                blk.frames = [
                    ImagFrameRef(0, 0, base_tile_ids[k * len(base_tile_ids) // n], 0)
                    for k in range(n)
                ]
            out_sets.append(cloned)

    new_imag = ImagSprite(tpl_imag.version, tpl_imag.header_raw, out_sets)
    return {
        "imags": [(spec.image_id, spec.name[:15], new_imag)],
        "tiles": tiles,
        "pals": pals,
    }
