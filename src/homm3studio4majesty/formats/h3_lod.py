"""Read-only reader for Heroes of Might and Magic III `.lod` archives."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LodEntry:
    name: str
    offset: int
    size: int
    entry_type: int
    compressed_size: int


class H3Lod:
    """In-memory reader for HoMM3 `.lod` archives (read-only)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.data = self.path.read_bytes()
        b = self.data
        if len(b) < 0x5C or b[:4] != b"LOD\0":
            raise ValueError(f"Not a HoMM3 .lod archive: {self.path}")
        count = struct.unpack_from("<I", b, 8)[0]
        self.entries: dict[str, LodEntry] = {}
        for i in range(count):
            o = 0x5C + 32 * i
            name = b[o : o + 16].split(b"\0", 1)[0].decode("latin-1")
            off, size, typ, csize = struct.unpack_from("<4I", b, o + 16)
            self.entries[name.lower()] = LodEntry(name, off, size, typ, csize)

    def names(self, suffix: str | None = None) -> list[str]:
        if suffix is None:
            return [e.name for e in self.entries.values()]
        sfx = suffix.lower()
        return [e.name for e in self.entries.values() if e.name.lower().endswith(sfx)]

    def has(self, name: str) -> bool:
        return name.lower() in self.entries

    def read(self, name: str) -> bytes:
        e = self.entries[name.lower()]
        if e.compressed_size:
            return zlib.decompress(self.data[e.offset : e.offset + e.compressed_size])
        return self.data[e.offset : e.offset + e.size]
