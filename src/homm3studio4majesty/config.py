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


def _writable_app_dir() -> Path:
    """Use `STUDIO_ROOT` when writable, otherwise `%LOCALAPPDATA%\\HoMM3Studio4Majesty`."""
    probe = STUDIO_ROOT / ".write_probe"
    try:
        STUDIO_ROOT.mkdir(parents=True, exist_ok=True)
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return STUDIO_ROOT
    except OSError:
        fallback = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HoMM3Studio4Majesty"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


APP_DATA_ROOT = _writable_app_dir()
LOCAL_SETTINGS_PATH = APP_DATA_ROOT / "settings.local.json"


def _first_existing(candidates: list[Path]) -> str:
    for p in candidates:
        if p.exists():
            return str(p)
    return ""


def normalize_homm3_data_dir(path: str | Path) -> Path:
    """Resolve a user-chosen HoMM3 folder (either root or `Data`) to the directory holding `H3sprite.lod`."""
    p = Path(path)
    if (p / "H3sprite.lod").exists():
        return p
    if (p / "Data" / "H3sprite.lod").exists():
        return p / "Data"
    return p


def _drive_candidates(rel_paths: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    for drive in ("C:", "D:", "E:", "F:"):
        for rel in rel_paths:
            out.append(Path(f"{drive}\\{rel}"))
    return out


def _default_majesty_dir() -> str:
    candidates = [STUDIO_ROOT.parent] + _drive_candidates(
        (
            r"GOG Games\Majesty Gold HD",
            r"Program Files (x86)\Steam\steamapps\common\Majesty HD",
            r"Program Files (x86)\Steam\steamapps\common\Majesty Gold HD",
            r"SteamLibrary\steamapps\common\Majesty HD",
            r"SteamLibrary\steamapps\common\Majesty Gold HD",
            r"Program Files (x86)\GOG Galaxy\Games\Majesty Gold HD",
            r"Games\Majesty Gold HD",
        )
    )
    for p in candidates:
        if (p / "Data" / "maindata.cam").exists() or (p / "MajestyHD.exe").exists():
            return str(p)
    return str(STUDIO_ROOT.parent)


def _default_homm3_data_dir() -> str:
    candidates = _drive_candidates(
        (
            r"GOG Games\HoMM 3 Complete\Data",
            r"GOG Games\Heroes of Might and Magic 3 Complete\Data",
            r"Games\HoMM 3 Complete\Data",
            r"Games\Heroes of Might and Magic 3 Complete\Data",
            r"Games\Heroes_3\HoMM 3 Complete\Data",
            r"Program Files (x86)\GOG Galaxy\Games\HoMM 3 Complete\Data",
            r"Program Files (x86)\GOG Galaxy\Games\Heroes of Might and Magic 3 Complete\Data",
            r"Program Files (x86)\3DO\Heroes 3\Data",
            r"Program Files (x86)\Ubisoft\Heroes of Might and Magic III\Data",
            r"HoMM 3 Complete\Data",
            r"Heroes 3\Data",
        )
    )
    for p in candidates:
        if (p / "H3sprite.lod").exists():
            return str(p)
    return ""


def _default_homm3_hd_data_dir() -> str:
    candidates = [
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Heroes of Might & Magic III - HD Edition\data"),
        Path(r"D:\SteamLibrary\steamapps\common\Heroes of Might & Magic III - HD Edition\data"),
    ]
    return _first_existing(candidates)


def _windows_documents_dir() -> Path:
    """Resolve the real Windows Documents folder (including OneDrive folder redirection)."""
    if sys.platform == "win32":
        try:
            import ctypes

            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(0, 5, 0, 0, buf) == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


def _default_user_quests_dir() -> str:
    return str(_windows_documents_dir() / "My Games" / "MajestyHD" / "Quests")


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
            self.exports_dir = str(APP_DATA_ROOT / "exports")
        if not self.builds_dir:
            self.builds_dir = str(APP_DATA_ROOT / "local_builds")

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
        target.parent.mkdir(parents=True, exist_ok=True)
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
