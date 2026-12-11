"""Loader for Majesty Gold HD official animation set IDs (`Data\\ImageSetIDXRef.xml` & `setnames.txt`)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

# Built-in fallback table (official SDK values) if game Data folder is unavailable
DEFAULT_SET_NAMES: dict[int, str] = {
    1: "Walk",
    2: "Walk-2",
    3: "Walk-3",
    4: "Walk-4",
    8: "Stand",
    16: "Attack",
    17: "Attack-2",
    18: "Attack-3",
    19: "Attack-4",
    64: "Special",
    65: "Special-2",
    66: "Special-3",
    67: "Special-4",
    80: "Build",
    81: "Build-2",
    82: "Build-3",
    83: "Build-4",
    96: "Die",
    97: "Die-2",
    98: "Die-3",
    99: "Die-4",
    100: "Die-5",
    101: "Die-6",
    102: "Die-7",
    103: "Die-8",
    128: "Cast",
    129: "Cast-2",
    130: "Cast-3",
    131: "Cast-4",
    144: "Carry",
    160: "Recoil",
    176: "Stand-to-Walk",
    177: "Walk-to-Stand",
    178: "Turn-Right",
    179: "Turn-Left",
    192: "Active",
    193: "Active-2",
    208: "Inactive",
    209: "Inactive-2",
    224: "Dead",
    240: "Crumble",
    300: "Minimap",
    316: "Damage",
    400: "Hotspot-1",
    500: "Selection-Underlay",
    550: "Selection-Overlay",
    1000: "Interface",
    1001: "Portrait",
    1002: "SmallIcon",
}


@dataclass
class SetNameTable:
    id_to_name: dict[int, str] = field(default_factory=lambda: dict(DEFAULT_SET_NAMES))

    def label(self, set_id: int) -> str:
        if set_id >= 0x01000000:
            variant = set_id >> 24
            base = set_id & 0xFFFFFF
            base_name = self.id_to_name.get(base, str(base))
            return f"Overlay#{variant} ({base_name} / {base})"
        name = self.id_to_name.get(set_id)
        return f"{name} ({set_id})" if name else f"Set {set_id}"

    def short_name(self, set_id: int) -> str:
        if set_id >= 0x01000000:
            variant = set_id >> 24
            base = set_id & 0xFFFFFF
            base_name = self.id_to_name.get(base, f"set{base}")
            return f"overlay{variant}_{base_name}"
        return self.id_to_name.get(set_id, f"set{set_id}")


def load_set_names(majesty_data_dir: str | Path | None = None) -> SetNameTable:
    """Load official set names from `Data\\ImageSetIDXRef.xml` and `Data\\setnames.txt`."""
    mapping = dict(DEFAULT_SET_NAMES)
    if majesty_data_dir is not None:
        data_dir = Path(majesty_data_dir)
        xml_path = data_dir / "ImageSetIDXRef.xml"
        if xml_path.exists():
            try:
                root = ET.fromstring(xml_path.read_text(encoding="latin-1"))
                for entry in root.findall(".//Entry"):
                    name = entry.attrib.get("name", "").strip()
                    raw_id = entry.attrib.get("ID", "").strip()
                    if name and raw_id.isdigit():
                        sid = int(raw_id)
                        # Keep the primary canonical name (first occurrence per ID)
                        mapping.setdefault(sid, name)
            except Exception:
                pass
        txt_path = data_dir / "setnames.txt"
        if txt_path.exists():
            try:
                for line in txt_path.read_text(encoding="latin-1").splitlines():
                    line = line.strip()
                    if not line or line.startswith("//") or line.startswith("#"):
                        continue
                    parts = line.split()
                    if len(parts) >= 2 and parts[0].isdigit():
                        mapping.setdefault(int(parts[0]), parts[1])
            except Exception:
                pass
    return SetNameTable(mapping)
