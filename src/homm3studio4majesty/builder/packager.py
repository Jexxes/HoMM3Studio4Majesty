"""Public-release packager with strict art-leak verification."""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Callable

from ..config import STUDIO_ROOT
from ..model.project import QuestProject

FORBIDDEN_EXTENSIONS = frozenset({".cam", ".lod", ".def", ".pak", ".bcd", ".q", ".snd", ".vid"})
IMAGE_EXTENSIONS = frozenset({".png", ".psd", ".bmp", ".tga", ".pcx", ".dds", ".jpg", ".jpeg"})
AUDIO_EXTENSIONS = frozenset({".wav", ".mp3", ".ogg"})
FORBIDDEN_FILENAMES = frozenset({"settings.local.json"})
EXCLUDED_DIRS = frozenset({".venv", "__pycache__", ".pytest_cache", "local_builds", "exports", "cache", ".git"})


class ArtLeakError(RuntimeError):
    """Raised when forbidden game archives, local settings, or unapproved images are found in staging."""


def scan_for_art_leaks(
    root: str | Path,
    *,
    allowed_original_relpaths: set[str] | None = None,
) -> list[str]:
    """Scan a staging directory for forbidden game files, local settings, or unapproved art."""
    base = Path(root)
    allowed = allowed_original_relpaths or set()
    violations: list[str] = []

    for p in base.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(base).as_posix()
        name_lower = p.name.lower()
        ext_lower = p.suffix.lower()

        if name_lower in FORBIDDEN_FILENAMES:
            violations.append(f"{rel} (forbidden local config file)")
        elif ext_lower in FORBIDDEN_EXTENSIONS:
            violations.append(f"{rel} (forbidden game archive/binary extension '{ext_lower}')")
        elif ext_lower in IMAGE_EXTENSIONS and rel not in allowed:
            violations.append(f"{rel} (unapproved image/PSD asset '{ext_lower}')")
        elif ext_lower in AUDIO_EXTENSIONS and rel not in allowed:
            violations.append(f"{rel} (unapproved audio asset '{ext_lower}')")

    return sorted(violations)


def verify_staging_tree(
    root: str | Path,
    *,
    allowed_original_relpaths: set[str] | None = None,
) -> None:
    """Raise `ArtLeakError` if any leaked art or forbidden file exists under `root`."""
    violations = scan_for_art_leaks(root, allowed_original_relpaths=allowed_original_relpaths)
    if violations:
        raise ArtLeakError(
            "Refusing to package — detected forbidden/art files:\n  - " + "\n  - ".join(violations)
        )


def generate_install_bat(project: QuestProject) -> str:
    """Generate a one-click Windows installer script for end users with local Majesty/HoMM3 installs."""
    proj_rel = f"projects\\{project.file_prefix}.project.json"
    return "\r\n".join(
        [
            "@echo off",
            "setlocal",
            'cd /d "%~dp0"',
            "",
            'if not exist ".venv\\Scripts\\python.exe" (',
            "  echo Creating Python 3.13 virtual environment...",
            "  where py >nul 2>nul",
            "  if %errorlevel%==0 (",
            "    py -3.13 -m venv .venv",
            "  ) else (",
            "    python -m venv .venv",
            "  )",
            "  if errorlevel 1 (",
            "    echo Failed to create .venv. Please install Python 3.13.",
            "    exit /b 1",
            "  )",
            '  ".venv\\Scripts\\python.exe" -m pip install --upgrade pip',
            '  ".venv\\Scripts\\python.exe" -m pip install -e .',
            ")",
            "",
            f'echo Building and installing quest pack from {proj_rel}...',
            f'".venv\\Scripts\\python.exe" -m homm3studio4majesty build "{proj_rel}" --install',
            "if errorlevel 1 (",
            "  echo Build/install failed.",
            "  exit /b 1",
            ")",
            "echo Done! Launch Majesty Gold HD and select the quest under Northern Expansion -> Single Player -> Downloadable Quests.",
            "pause",
            "",
        ]
    )


def _copy_src_tree(src_root: Path, dst_root: Path) -> None:
    for p in src_root.rglob("*"):
        rel_parts = p.relative_to(src_root).parts
        if any(part in EXCLUDED_DIRS for part in rel_parts):
            continue
        if p.is_dir():
            continue
        if p.suffix.lower() in (".pyc", ".pyo"):
            continue
        target = dst_root / p.relative_to(src_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)


def package_public_release(
    project: QuestProject,
    out_zip: str | Path,
    *,
    studio_root: str | Path = STUDIO_ROOT,
    original_assets: list[str | Path] | None = None,
    extra_staging_dir: str | Path | None = None,
    log_cb: Callable[[str], None] | None = None,
) -> Path:
    """Create a clean, art-free public release `.zip` (refusing to package on any art leak)."""
    def emit(msg: str) -> None:
        if log_cb is not None:
            log_cb(msg)

    root = Path(studio_root)
    zip_target = Path(out_zip)
    zip_target.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="homm3studio4majesty_pkg_") as tmp:
        stage = Path(tmp) / "stage"
        stage.mkdir(parents=True, exist_ok=True)

        # 1. Copy studio metadata & launcher scripts
        for fname in ("pyproject.toml", "LaunchStudio.bat", ".gitignore", "README.md"):
            src_f = root / fname
            if src_f.is_file():
                shutil.copy2(src_f, stage / fname)

        # 2. Copy src/ cleanly
        src_dir = root / "src"
        if src_dir.is_dir():
            _copy_src_tree(src_dir, stage / "src")
        emit("Staged studio source tree (excluding local/venv/cache directories).")

        # 3. Save art-free project JSON
        proj_path = stage / "projects" / f"{project.file_prefix}.project.json"
        project.save(proj_path)
        emit(f"Staged art-free project JSON: projects/{proj_path.name}")

        # 4. Write Install.bat
        (stage / "Install.bat").write_text(generate_install_bat(project), encoding="utf-8")

        # 5. Copy explicitly approved user-original assets
        allowed_originals: set[str] = set()
        for asset in original_assets or []:
            ap = Path(asset)
            if not ap.is_file():
                raise FileNotFoundError(f"Original asset not found: {ap}")
            if ap.suffix.lower() in FORBIDDEN_EXTENSIONS:
                raise ArtLeakError(
                    f"Original asset '{ap.name}' uses forbidden game extension '{ap.suffix}'."
                )
            dst_asset = stage / "original_assets" / ap.name
            dst_asset.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ap, dst_asset)
            allowed_originals.add(f"original_assets/{ap.name}")
            emit(f"Staged approved original asset: original_assets/{ap.name}")

        # 6. Optional extra staging directory (never added to allowed_originals)
        if extra_staging_dir is not None:
            extra_src = Path(extra_staging_dir)
            if extra_src.is_dir():
                for p in extra_src.rglob("*"):
                    if p.is_file():
                        dst = stage / p.relative_to(extra_src)
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(p, dst)

        # Strict art-leak verification BEFORE writing zip
        verify_staging_tree(stage, allowed_original_relpaths=allowed_originals)
        emit("Art-leak verification passed (0 forbidden files).")

        with zipfile.ZipFile(zip_target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(stage.rglob("*")):
                if p.is_file():
                    zf.write(p, arcname=p.relative_to(stage).as_posix())

    emit(f"Packaged public release zip: {zip_target} ({zip_target.stat().st_size:,} bytes)")
    return zip_target
