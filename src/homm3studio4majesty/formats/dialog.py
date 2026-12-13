"""Majesty `SMNU` and `STRT` dialog resource helpers for custom guild recruitment previews."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import TYPE_CHECKING

from .cam import CamArchive

if TYPE_CHECKING:
    from ..model.project import QuestProject


def read_strt(blob: bytes) -> tuple[int, list[tuple[int, str]]]:
    """Parse a Majesty `STRT` string-table blob into `(flags, [(entry_id, text), ...])`."""
    if len(blob) < 4:
        raise ValueError(f"STRT blob too short: {len(blob)} bytes")
    count, flags = struct.unpack_from("<HH", blob, 0)
    if len(blob) < 4 + 4 * count:
        raise ValueError(f"STRT offset table truncated: {len(blob)} bytes for count={count}")
    offsets = struct.unpack_from(f"<{count}I", blob, 4) if count else ()
    entries: list[tuple[int, str]] = []
    for off in offsets:
        if off == 0 or off + 4 > len(blob):
            entries.append((0, ""))
            continue
        entry_id = struct.unpack_from("<I", blob, off)[0]
        nul = blob.find(b"\0", off + 4)
        end = nul if nul != -1 else len(blob)
        text = blob[off + 4 : end].decode("latin-1", errors="replace")
        entries.append((entry_id, text))
    return flags, entries


def write_strt(flags: int, entries: list[tuple[int, str]]) -> bytes:
    """Serialize `(flags, [(entry_id, text), ...])` back into a Majesty `STRT` blob."""
    count = len(entries)
    data_pos = 4 + 4 * count
    offsets: list[int] = []
    payload = bytearray()
    for entry_id, text in entries:
        offsets.append(data_pos)
        chunk = struct.pack("<I", entry_id) + text.encode("latin-1", errors="replace") + b"\0"
        payload.extend(chunk)
        data_pos += len(chunk)
    header = struct.pack("<HH", count, flags)
    off_table = struct.pack(f"<{count}I", *offsets) if count else b""
    return header + off_table + bytes(payload)


def patch_guild_smnu(
    smnu_bytes: bytes,
    hero_image_id: str,
    template_hero_id: str = "AVH1",
) -> bytes:
    """Replace the hero `IMAG` ID (`AVH1`, set `1002`) inside a cloned `AP47` `SMNU` dialog."""
    tpl_b = template_hero_id.encode("latin-1")[:4].ljust(4, b"\0")
    hero_b = hero_image_id.encode("latin-1", errors="replace")[:4].ljust(4, b"\0")
    needle = b"\x0c\x00\x00\x00" + tpl_b + b"\x0d\x00\x00\x00\xea\x03\x00\x00"
    idx = smnu_bytes.find(needle)
    if idx < 0:
        raise ValueError(
            f"Template hero IMAG reference {template_hero_id!r} (set 1002) not found in SMNU blob"
        )
    replacement = b"\x0c\x00\x00\x00" + hero_b + b"\x0d\x00\x00\x00\xea\x03\x00\x00"
    return smnu_bytes[:idx] + replacement + smnu_bytes[idx + len(needle) :]


def patch_guild_strt(
    strt_bytes: bytes,
    guild_display_name: str,
    hero_display_name: str,
) -> bytes:
    """Update guild/hero title and recruit strings in a cloned `AP47` `STRT` table."""
    flags, entries = read_strt(strt_bytes)
    overrides = {
        0: guild_display_name.upper(),
        1: f"RECRUIT {hero_display_name} ",
        2: f"Recruit a {hero_display_name} ",
        6: f"Destroy this {guild_display_name}.",
    }
    updated = [
        (eid, overrides.get(eid, text))
        for eid, text in entries
    ]
    return write_strt(flags, updated)


def resolve_guild_dialog_ids(project: "QuestProject") -> dict[str, str]:
    """Assign unique 4-char `DialogID`s (`HD01`...) for custom guilds that produce a custom unit."""
    units_by_name = {u.name: u for u in project.units}
    out: dict[str, str] = {}
    idx = 1
    for b in project.buildings:
        if b.kind == "guild" and not b.dialog_id and b.produces and b.produces[0] in units_by_name:
            out[b.name] = f"HD{idx:02d}"
            idx += 1
    return out


def build_guild_textdata_sections(
    project: "QuestProject",
    guild_dialog_ids: dict[str, str],
    textdata_cam_path: str | Path,
) -> list[tuple[str, list[tuple[str, str, bytes]]]]:
    """Build `SMNU` and `STRT` CAM sections for all guilds in `guild_dialog_ids` from `AP47`."""
    cam = CamArchive(textdata_cam_path)
    smnu_tpl = cam.find("SMNU", "AP47")
    strt_tpl = cam.find("STRT", "AP47")
    units_by_name = {u.name: u for u in project.units}

    smnu_entries: list[tuple[str, str, bytes]] = []
    strt_entries: list[tuple[str, str, bytes]] = []
    for b in project.buildings:
        did = guild_dialog_ids.get(b.name)
        if not did or not b.produces:
            continue
        hero = units_by_name.get(b.produces[0])
        if hero is None:
            continue
        smnu_entries.append((did, "", patch_guild_smnu(smnu_tpl, hero.image_id)))
        strt_entries.append((did, "", patch_guild_strt(strt_tpl, b.display_name, hero.display_name)))

    return [("SMNU", smnu_entries), ("STRT", strt_entries)]
