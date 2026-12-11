"""Majesty Gold HD `.cam` (`CYLBPC  `) archive reader and writer.

Binary layout (little-endian):
- Header (20 bytes):
  - 0x00: char[8] magic `b"CYLBPC  "`
  - 0x08: u16 major (1), u16 minor (1)
  - 0x0C: u32 type_count
  - 0x10: u32 total_dir_bytes = sum(8 + 28 * count)
- Type table (0x14): type_count x (char[4] tag, u32 dir_offset)
- Directory at dir_offset:
  - u32 count, u32 numbered (1 for u32-indexed TILE/SPLT/CUT, 0 for 4-char IMAG/WAVE/etc.)
  - count x 28-byte entry: (char[4] id, char[16] name, u32 offset, u32 size)
- Payload data follows contiguously after all directories.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

CAM_MAGIC = b"CYLBPC  "


def _pack_id(ident: int | str | bytes) -> bytes:
    if isinstance(ident, int):
        return struct.pack("<I", ident)
    if isinstance(ident, bytes):
        return ident.ljust(4, b"\0")[:4]
    return ident.encode("latin-1").ljust(4, b"\0")[:4]


@dataclass(frozen=True)
class CamEntry:
    id_bytes: bytes
    name: str
    offset: int
    size: int
    numbered: bool

    @property
    def id_str(self) -> str:
        return self.id_bytes.decode("latin-1")

    @property
    def id_int(self) -> int:
        return struct.unpack("<I", self.id_bytes)[0]


class CamArchive:
    """In-memory reader for Majesty `.cam` archives."""

    def __init__(self, source: str | Path | bytes | bytearray) -> None:
        if isinstance(source, (str, Path)):
            self.path: Path | None = Path(source)
            self.data = self.path.read_bytes()
        else:
            self.path = None
            self.data = bytes(source)

        b = self.data
        if len(b) < 20 or b[:8] != CAM_MAGIC:
            raise ValueError(f"Not a Majesty .cam archive: {source!r}")

        self.major, self.minor, type_count, self.total_dir_bytes = struct.unpack_from("<HHII", b, 8)
        self.sections: dict[str, list[CamEntry]] = {}
        self.numbered_flags: dict[str, int] = {}

        for i in range(type_count):
            tag_raw, off = struct.unpack_from("<4sI", b, 20 + 8 * i)
            tag = tag_raw.decode("latin-1")
            count, numbered = struct.unpack_from("<II", b, off)
            self.numbered_flags[tag] = numbered
            entries: list[CamEntry] = []
            for j in range(count):
                e = off + 8 + 28 * j
                id_b = b[e : e + 4]
                name = b[e + 4 : e + 20].split(b"\0", 1)[0].decode("latin-1")
                rec_off, rec_size = struct.unpack_from("<II", b, e + 20)
                entries.append(CamEntry(id_b, name, rec_off, rec_size, bool(numbered)))
            self.sections[tag] = entries

        # Fast lookup caches by tag
        self._by_id: dict[str, dict[bytes, CamEntry]] = {
            tag: {e.id_bytes: e for e in ents} for tag, ents in self.sections.items()
        }

    def has_tag(self, tag: str) -> bool:
        return tag in self.sections

    def entries(self, tag: str) -> list[CamEntry]:
        return self.sections.get(tag, [])

    def find(self, tag: str, ident: int | str | bytes) -> bytes:
        want = _pack_id(ident)
        entry = self._by_id.get(tag, {}).get(want)
        if entry is None:
            raise KeyError(f"{tag} {ident!r} not found in {self.path or '<bytes>'}")
        return self.data[entry.offset : entry.offset + entry.size]

    def find_entry(self, tag: str, ident: int | str | bytes) -> CamEntry | None:
        return self._by_id.get(tag, {}).get(_pack_id(ident))

    def get_by_index(self, tag: str, index: int) -> bytes:
        entry = self.sections[tag][index]
        return self.data[entry.offset : entry.offset + entry.size]


def build_cam_bytes(
    sections: Iterable[tuple[str, list[tuple[int | str | bytes, str, bytes]]]],
) -> bytes:
    """Serialize `(tag, [(id, name, blob), ...])` sections into a `.cam` byte buffer."""
    sec_list = list(sections)
    dir_sizes = [8 + 28 * len(ents) for _, ents in sec_list]
    pos = 20 + 8 * len(sec_list)
    dir_offs: list[int] = []
    for sz in dir_sizes:
        dir_offs.append(pos)
        pos += sz

    out = bytearray(CAM_MAGIC + struct.pack("<HHII", 1, 1, len(sec_list), sum(dir_sizes)))
    for (tag, _), off in zip(sec_list, dir_offs):
        out += tag.encode("latin-1").ljust(4, b" ")[:4] + struct.pack("<I", off)

    data_pos = pos
    blobs: list[bytes] = []
    for tag, ents in sec_list:
        numbered = 1 if (ents and isinstance(ents[0][0], int)) else 0
        out += struct.pack("<II", len(ents), numbered)
        for ident, name, blob in ents:
            name_b = name.encode("latin-1", errors="replace")[:15].ljust(16, b"\0")
            out += _pack_id(ident) + name_b + struct.pack("<II", data_pos, len(blob))
            blobs.append(blob)
            data_pos += len(blob)

    for blob in blobs:
        out += blob
    return bytes(out)


def write_cam(
    path: str | Path,
    sections: Iterable[tuple[str, list[tuple[int | str | bytes, str, bytes]]]],
) -> Path:
    """Write a `.cam` archive to disk."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(build_cam_bytes(sections))
    return target
