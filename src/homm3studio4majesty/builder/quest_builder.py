"""End-to-end Quest Pack builder, `Gplbcc.exe` compiler runner, and safe Majesty installer."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from ..art.converters import (
    ArchivePool,
    convert_building_to_bundle,
    convert_effect_to_bundle,
    convert_item_to_bundle,
    convert_unit_to_bundle,
)
from ..config import StudioConfig
from ..formats.cam import write_cam
from ..formats.imag import merge_bundles
from ..formats.q_template import patch_q_entry_name
from ..model.project import QuestProject
from ..model.validator import validate_project
from .gpl_gen import generate_dat, generate_gpl, generate_gplproj
from .xml_gen import (
    generate_actions_xml,
    generate_buildings_xml,
    generate_characters_xml,
    generate_items_xml,
    generate_mqxml,
    generate_overlays_xml,
    generate_projectiles_xml,
    generate_text_xml,
)


@dataclass
class BuildResult:
    success: bool
    output_dir: Path
    log: list[str] = field(default_factory=list)
    installed_dir: Path | None = None


def _is_safe_to_overwrite(target_dir: Path) -> bool:
    """Return True if target_dir does not exist, is empty, or only holds a previous build layout."""
    if not target_dir.exists():
        return True
    if not target_dir.is_dir():
        return False
    entries = list(target_dir.iterdir())
    if not entries:
        return True
    return all(
        (e.is_dir() and e.name in {"Data", "GPL", "Quests"}) or (e.is_file() and e.name.endswith(".mqxml"))
        for e in entries
    )


def build_quest_pack(
    project: QuestProject,
    config: StudioConfig,
    out_dir: str | Path | None = None,
    *,
    skip_art: bool = False,
    force: bool = False,
    log_cb: Callable[[str], None] | None = None,
) -> BuildResult:
    """Validate, convert art, generate XML/GPL, patch `.q`, and compile `.bcd` via `Gplbcc.exe`."""
    logs: list[str] = []

    def emit(msg: str) -> None:
        logs.append(msg)
        if log_cb is not None:
            log_cb(msg)

    pfx = project.file_prefix
    target_dir = Path(out_dir) if out_dir is not None else (Path(config.builds_dir) / pfx)

    if out_dir is not None and target_dir.exists() and not force and not _is_safe_to_overwrite(target_dir):
        emit(
            f"[ERROR] Refusing to overwrite non-empty output folder '{target_dir}' because it does not look like "
            f"a previous HoMM3Studio4Majesty build. Pass --force or choose an empty/new folder."
        )
        return BuildResult(False, target_dir, logs)

    issues = validate_project(project, config)
    errors = [i for i in issues if i.severity == "error"]
    for iss in issues:
        emit(f"[{iss.severity.upper()}] {iss.message}")
    if errors:
        emit("Build aborted due to validation errors.")
        return BuildResult(False, target_dir, logs)

    # Prepare clean output directory
    if target_dir.exists():
        shutil.rmtree(target_dir)
    data_dir = target_dir / "Data"
    gpl_dir = target_dir / "GPL"
    quests_dir = target_dir / "Quests"
    for d in (data_dir, gpl_dir, quests_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Patch .q template
    q_src = Path(project.template_q)
    if not q_src.is_absolute():
        q_src = Path(config.majesty_dir) / q_src
    q_dst = quests_dir / f"{pfx}.q"
    patched_q = patch_q_entry_name(q_src.read_bytes(), project.quest_name)
    q_dst.write_bytes(patched_q)
    emit(f"Patched template {q_src.name} -> {q_dst.name} (entry={project.quest_name})")

    # 2. Convert art -> Data/<Prefix>_maindata.cam
    has_cam = False
    if not skip_art and (project.buildings or project.units or project.items or project.effects):
        pool = ArchivePool(config)
        try:
            bundles = []
            for b in project.buildings:
                emit(f"Converting building '{b.name}' ({b.art.kind}: {b.art.entry}) -> IMAG {b.image_id}...")
                bundles.append(convert_building_to_bundle(b, pool))
            for u in project.units:
                emit(f"Converting unit '{u.name}' ({u.art.kind}: {u.art.entry}) -> IMAG {u.image_id}...")
                bundles.append(convert_unit_to_bundle(u, pool))
            for it in project.items:
                emit(f"Converting item '{it.name}' ({it.art_mode}) -> IMAG {it.image_id}...")
                bundles.append(convert_item_to_bundle(it, pool))
            for eff in project.effects:
                emit(f"Converting effect '{eff.name}' ({eff.kind}) -> IMAG {eff.image_id}...")
                bundles.append(convert_effect_to_bundle(eff, pool))
            if bundles:
                cam_path = data_dir / f"{pfx}_maindata.cam"
                write_cam(cam_path, merge_bundles(bundles, tile_name=pfx[:15]))
                has_cam = True
                emit(f"Wrote {cam_path.name} ({cam_path.stat().st_size:,} bytes)")
        except Exception as exc:
            emit(f"[ERROR] Art conversion failed: {exc}")
            return BuildResult(False, target_dir, logs)
        finally:
            pool.close()

    # 3. Generate XML descriptions, Strings, and .mqxml
    has_buildings = bool(project.buildings)
    has_characters = bool(project.units)
    has_items = bool(project.items)
    has_overlays = any(e.kind == "overlay" for e in project.effects)
    has_projectiles = any(e.kind == "projectile" for e in project.effects)
    has_actions = any(s.kind == "action" for s in project.spells)
    if has_buildings:
        (data_dir / f"{pfx}_Buildings.xml").write_text(
            generate_buildings_xml(project),
            encoding="utf-8",
        )
    if has_characters:
        (data_dir / f"{pfx}_Characters.xml").write_text(generate_characters_xml(project), encoding="utf-8")
    if has_items:
        (data_dir / f"{pfx}_Items.xml").write_text(generate_items_xml(project), encoding="utf-8")
    if has_overlays:
        (data_dir / f"{pfx}_Overlays.xml").write_text(generate_overlays_xml(project), encoding="utf-8")
    if has_projectiles:
        (data_dir / f"{pfx}_Projectiles.xml").write_text(generate_projectiles_xml(project), encoding="utf-8")
    if has_actions:
        (data_dir / f"{pfx}_Actions.xml").write_text(generate_actions_xml(project), encoding="utf-8")
    (data_dir / f"{pfx}_Text.xml").write_text(generate_text_xml(project), encoding="utf-8")
    dat_text = generate_dat(project)
    has_dat = bool(dat_text.strip())
    (target_dir / f"{pfx}.mqxml").write_text(
        generate_mqxml(
            project,
            has_buildings=has_buildings,
            has_characters=has_characters,
            has_cam=has_cam,
            has_items=has_items,
            has_overlays=has_overlays,
            has_projectiles=has_projectiles,
            has_actions=has_actions,
            has_dat=has_dat,
        ),
        encoding="utf-8",
    )
    emit("Generated XML descriptions, _Text.xml (<Strings>), and .mqxml.")

    # 4. Generate GPL source & compile with Gplbcc.exe
    if has_dat:
        (gpl_dir / f"{pfx}_Data.dat").write_text(dat_text, encoding="utf-8")
    (gpl_dir / f"{pfx}.gpl").write_text(generate_gpl(project), encoding="utf-8")
    proj_file = gpl_dir / f"{pfx}.gplproj"
    proj_file.write_text(generate_gplproj(project, has_dat=has_dat), encoding="utf-8")

    cmd = [str(config.gplbcc_path), "-in", proj_file.name, "-out", f"{pfx}.bcd", "-stdout"]
    emit(f"Running SDK compiler: {' '.join(cmd)}")
    proc = subprocess.run(
        cmd,
        cwd=str(gpl_dir),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.stdout.strip():
        for line in proc.stdout.strip().splitlines():
            emit(f"  [Gplbcc] {line}")
    if proc.stderr.strip():
        for line in proc.stderr.strip().splitlines():
            emit(f"  [Gplbcc stderr] {line}")

    bcd_src = gpl_dir / f"{pfx}.bcd"
    if proc.returncode != 0 or not bcd_src.exists():
        emit(f"[ERROR] Gplbcc.exe failed with exit code {proc.returncode}")
        return BuildResult(False, target_dir, logs)

    bcd_dst = data_dir / f"{pfx}.bcd"
    shutil.copy2(bcd_src, bcd_dst)
    emit(f"Compiled {bcd_dst.name} ({bcd_dst.stat().st_size:,} bytes). Build SUCCEEDED.")
    return BuildResult(True, target_dir, logs)


def install_quest_pack(
    build_dir: str | Path,
    config: StudioConfig,
    *,
    log_cb: Callable[[str], None] | None = None,
) -> Path:
    """Safely install a built Quest Pack into `Documents\\My Games\\MajestyHD\\Quests\\`.

    Any prior install with the same folder name is moved to `Quests_old\\<timestamp>_<name>`
    rather than deleted.
    """
    src = Path(build_dir)
    quests_root = Path(config.user_quests_dir)
    quests_root.mkdir(parents=True, exist_ok=True)
    dst = quests_root / src.name

    if dst.exists():
        backup_root = quests_root.parent / "Quests_old"
        backup_root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dst = backup_root / f"{stamp}_{src.name}"
        shutil.move(str(dst), str(backup_dst))
        if log_cb:
            log_cb(f"Moved previous install to {backup_dst}")

    shutil.copytree(src, dst)
    if log_cb:
        log_cb(f"Installed quest pack to {dst}")
    return dst
