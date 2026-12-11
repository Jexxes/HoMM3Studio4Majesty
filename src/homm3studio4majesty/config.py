"""Local configuration for game install paths and workspace directories.

Stored in `settings.local.json` (gitignored and excluded from public releases)
so users supply their own local Majesty Gold HD and HoMM3 installations.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

STUDIO_ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[2]
)
LOCAL_SETTINGS_PATH = STUDIO_ROOT / "settings.local.json"


def _first_existing(candidates: list[Path]) -> str:
    for p in candidates:
        if p.exists():
            return str(p)
    return ""


def _default_majesty_dir() -> str:
    candidates = [
        STUDIO_ROOT.parent,
        Path(r"C:\GOG Games\Majesty Gold HD"),
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Majesty HD"),
        Path(r"C:\Program Files (x86)\GOG Galaxy\Games\Majesty Gold HD"),
    ]
    for p in candidates:
        if (p / "Data" / "maindata.cam").exists() or (p / "MajestyHD.exe").exists():
            return str(p)
    return str(STUDIO_ROOT.parent)


def _default_homm3_data_dir() -> str:
    candidates = [
        Path(r"C:\GOG Games\HoMM 3 Complete\Data"),
        Path(r"C:\Games\HoMM 3 Complete\Data"),
        Path(r"C:\Program Files (x86)\GOG Galaxy\Games\HoMM 3 Complete\Data"),
    ]
    return _first_existing(candidates)


def _default_homm3_hd_data_dir() -> str:
    candidates = [
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Heroes of Might & Magic III - HD Edition\data"),
        Path(r"D:\SteamLibrary\steamapps\common\Heroes of Might & Magic III - HD Edition\data"),
    ]
    return _first_existing(candidates)


def _default_user_quests_dir() -> str:
    docs = Path(os.path.expanduser("~")) / "Documents" / "My Games" / "MajestyHD" / "Quests"
    return str(docs)


@dataclass
class StudioConfig:
    majesty_dir: str = ""
    homm3_data_dir: str = ""
    homm3_hd_data_dir: str = ""
    user_quests_dir: str = ""
    exports_dir: str = ""
    builds_dir: str = ""

    def __post_init__(self) -> None:
        if not self.majesty_dir:
            self.majesty_dir = _default_majesty_dir()
        if not self.homm3_data_dir:
            self.homm3_data_dir = _default_homm3_data_dir()
        if not self.homm3_hd_data_dir:
            self.homm3_hd_data_dir = _default_homm3_hd_data_dir()
        if not self.user_quests_dir:
            self.user_quests_dir = _default_user_quests_dir()
        if not self.exports_dir:
            self.exports_dir = str(STUDIO_ROOT / "exports")
        if not self.builds_dir:
            self.builds_dir = str(STUDIO_ROOT / "local_builds")

    @property
    def sdk_dir(self) -> Path:
        return Path(self.majesty_dir) / "SDK"

    @property
    def gplbcc_path(self) -> Path:
        return self.sdk_dir / "Gplbcc.exe"

    @property
    def rgseditor_path(self) -> Path:
        return self.sdk_dir / "RGSeditor.exe"

    @property
    def data_dir(self) -> Path:
        return Path(self.majesty_dir) / "Data"

    @property
    def data_mx_dir(self) -> Path:
        return Path(self.majesty_dir) / "DataMX"

    @property
    def quests_mx_dir(self) -> Path:
        return Path(self.majesty_dir) / "QuestsMX"

    def save(self, path: Path | None = None) -> None:
        target = path or LOCAL_SETTINGS_PATH
        target.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path | None = None) -> "StudioConfig":
        target = path or LOCAL_SETTINGS_PATH
        if target.exists():
            try:
                raw = json.loads(target.read_text(encoding="utf-8"))
                return cls(**{k: v for k, v in raw.items() if k in cls.__dataclass_fields__})
            except Exception:
                pass
        return cls()
