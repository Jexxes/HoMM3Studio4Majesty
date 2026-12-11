"""Quantize RGBA + Shadow frames to Majesty's 247-color SPLT palette and encode `IMAG`/`TILE`/`SPLT`."""

from __future__ import annotations

import numpy as np
from PIL import Image

from ..formats.imag import (
    ImagBlock,
    ImagFrameRef,
    ImagSet,
    ImagSprite,
    make_default_block_prefix,
    make_default_imag_header,
    make_default_set_head,
)
from ..formats.tile import (
    MAX_PALETTE_COLORS,
    SHADOW_INDEX,
    encode_raw_tile,
    encode_rle_tile,
    encode_splt,
)
from .sprite_model import SpriteFrame, UnifiedSprite


def quantize_sprite_frames(
    frames: list[SpriteFrame],
    *,
    max_colors: int = MAX_PALETTE_COLORS,
    alpha_threshold: int = 128,
    shadow_threshold: int = 32,
) -> tuple[list[tuple[int, int, int]], list[tuple[np.ndarray, np.ndarray]]]:
    """Quantize all opaque pixels across `frames` into a single Majesty palette (<= 247 RGB colors).

    Returns:
        `(palette_rgb_list, [(indices[h,w], mask[h,w]), ...])`
        where opaque pixels use indices `0..len(palette)-1`, shadow pixels use `255` (`SHADOW_INDEX`),
        and transparent pixels have `mask == 0`.
    """
    max_colors = max(1, min(MAX_PALETTE_COLORS, max_colors))

    # Collect opaque RGB samples from all frames
    sample_chunks: list[np.ndarray] = []
    for fr in frames:
        opaque = fr.picture[:, :, 3] >= alpha_threshold
        if np.any(opaque):
            sample_chunks.append(fr.picture[opaque, :3])

    if not sample_chunks:
        palette_rgb = [(0, 0, 0)]
        pal_arr = np.array(palette_rgb, dtype=np.uint8)
    else:
        all_rgb = np.concatenate(sample_chunks, axis=0)
        # Subsample if huge so quantization stays instant
        if len(all_rgb) > 200_000:
            step = max(1, len(all_rgb) // 200_000)
            all_rgb = all_rgb[::step]
        # Pack into a 2D strip for Pillow median-cut quantization
        n_pix = len(all_rgb)
        strip_w = min(1024, n_pix)
        strip_h = (n_pix + strip_w - 1) // strip_w
        padded = np.zeros((strip_h * strip_w, 3), dtype=np.uint8)
        padded[:n_pix] = all_rgb
        img = Image.fromarray(padded.reshape(strip_h, strip_w, 3), mode="RGB")
        q_img = img.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        raw_pal = q_img.getpalette() or [0, 0, 0]
        # Count unique colors actually returned
        used_count = min(max_colors, len(raw_pal) // 3)
        palette_rgb = [
            (raw_pal[3 * i], raw_pal[3 * i + 1], raw_pal[3 * i + 2]) for i in range(used_count)
        ]
        pal_arr = np.array(palette_rgb, dtype=np.uint8)

    # Build a Pillow palette image once to map every frame's RGB quickly via C-level nearest-color lookup
    pal_img = Image.new("P", (1, 1))
    flat_pal = [c for rgb in palette_rgb for c in rgb] + [0] * (3 * (256 - len(palette_rgb)))
    pal_img.putpalette(flat_pal)

    encoded: list[tuple[np.ndarray, np.ndarray]] = []
    for fr in frames:
        h, w = fr.height, fr.width
        indices = np.zeros((h, w), dtype=np.uint8)
        mask = np.zeros((h, w), dtype=np.uint8)

        opaque = fr.picture[:, :, 3] >= alpha_threshold
        has_shadow = (
            (~opaque) & (fr.shadow >= shadow_threshold)
            if fr.shadow is not None
            else np.zeros((h, w), dtype=bool)
        )

        if np.any(opaque):
            rgb_img = Image.fromarray(fr.picture[:, :, :3], mode="RGB")
            mapped = np.asarray(rgb_img.quantize(palette=pal_img, dither=Image.Dither.NONE), dtype=np.uint8)
            # Clamp safety to valid non-key range
            mapped = np.minimum(mapped, len(pal_arr) - 1)
            indices[opaque] = mapped[opaque]
            mask[opaque] = 1

        if np.any(has_shadow):
            indices[has_shadow] = SHADOW_INDEX
            mask[has_shadow] = 1

        encoded.append((indices, mask))

    return palette_rgb, encoded


def compile_unified_sprite_to_bundle(
    sprite: UnifiedSprite,
    imag_id: str,
    imag_name: str | None = None,
    *,
    max_colors: int = MAX_PALETTE_COLORS,
    version: int = 4,
) -> dict:
    """Compile a `UnifiedSprite` into a `.cam`-ready bundle (`imags`, `tiles`, `pals`).

    - Base frames are quantized into a single shared `SPLT` palette (`<= 247` colors + shadow `255`).
    - Set `1000` (Interface icon) is encoded as type-1 raw `TILE`; all other sets as type-3 RLE `TILE`.
    - Any non-empty `frame.overlay` layers are emitted as Majesty overlay sets (`0x01000000 + set_id`).
    """
    base_frames: list[SpriteFrame] = []
    overlay_frames: list[SpriteFrame] = []

    for s in sprite.sets:
        for d in s.directions:
            for fr in d.frames:
                base_frames.append(fr)
                if fr.overlay is not None and np.any(fr.overlay[:, :, 3] >= 128):
                    overlay_frames.append(
                        SpriteFrame(
                            picture=fr.overlay,
                            shadow=np.zeros((fr.height, fr.width), dtype=np.uint8),
                            hx=fr.hx,
                            hy=fr.hy,
                        )
                    )

    base_pal_rgb, base_encoded = quantize_sprite_frames(base_frames, max_colors=max_colors)
    pals: list[bytes] = [encode_splt(base_pal_rgb)]
    tiles: list[bytes] = []
    imag_sets: list[ImagSet] = []

    # Optional separate palette for overlays so overlay colors don't steal from base sprite
    ov_pal_idx = 0
    ov_encoded: list[tuple[np.ndarray, np.ndarray]] = []
    if overlay_frames:
        ov_pal_rgb, ov_encoded = quantize_sprite_frames(overlay_frames, max_colors=max_colors)
        ov_pal_idx = len(pals)
        pals.append(encode_splt(ov_pal_rgb))

    base_cursor = 0
    ov_cursor = 0

    for s in sprite.sets:
        is_raw_icon = s.set_id == 1000
        blocks: list[ImagBlock] = []
        ov_blocks: list[ImagBlock] = []
        has_any_overlay_in_set = False

        for d in s.directions:
            frame_refs: list[ImagFrameRef] = []
            ov_refs: list[ImagFrameRef] = []
            for fr in d.frames:
                idx_arr, mask_arr = base_encoded[base_cursor]
                base_cursor += 1
                tile_id = len(tiles)
                if is_raw_icon:
                    tiles.append(encode_raw_tile(fr.width, fr.height, idx_arr, pal=0, hx=fr.hx, hy=fr.hy))
                else:
                    tiles.append(
                        encode_rle_tile(fr.width, fr.height, idx_arr, mask_arr, fr.hx, fr.hy, pal=0)
                    )
                frame_refs.append(ImagFrameRef(dx=0, dy=0, tile_id=tile_id, flags=0))

                if fr.overlay is not None and np.any(fr.overlay[:, :, 3] >= 128):
                    has_any_overlay_in_set = True
                    o_idx, o_mask = ov_encoded[ov_cursor]
                    ov_cursor += 1
                    ov_tid = len(tiles)
                    tiles.append(
                        encode_rle_tile(
                            fr.width, fr.height, o_idx, o_mask, fr.hx, fr.hy, pal=ov_pal_idx
                        )
                    )
                    ov_refs.append(ImagFrameRef(dx=0, dy=0, tile_id=ov_tid, flags=0))
                else:
                    ov_refs.append(ImagFrameRef(dx=0, dy=0, tile_id=0, flags=0x08))

            prefix = make_default_block_prefix(version, footprint=d.footprint)
            blocks.append(ImagBlock(prefix=prefix, layers=1, frames=frame_refs))
            ov_prefix = make_default_block_prefix(version, footprint=None)
            ov_blocks.append(ImagBlock(prefix=ov_prefix, layers=1, frames=ov_refs))

        imag_sets.append(
            ImagSet(
                set_id=s.set_id,
                head=make_default_set_head(len(blocks), s.delay_ms),
                blocks=blocks,
            )
        )
        if has_any_overlay_in_set:
            imag_sets.append(
                ImagSet(
                    set_id=0x01000000 + s.set_id,
                    head=make_default_set_head(len(ov_blocks), s.delay_ms),
                    blocks=ov_blocks,
                )
            )

    imag = ImagSprite(
        version=version,
        header_raw=make_default_imag_header(version),
        sets=imag_sets,
    )
    return {
        "imags": [(imag_id, imag_name or sprite.name, imag)],
        "tiles": tiles,
        "pals": pals,
    }
