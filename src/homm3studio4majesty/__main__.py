"""CLI and GUI entry point for HoMM3Studio4Majesty."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .art.exporters import export_layered_psd, export_png_sequence, export_sprite_sheet
from .art.importers import import_layered_psd, import_png_sequence, import_sprite_sheet
from .art.quantize import compile_unified_sprite_to_bundle
from .art.sprite_model import load_from_cam, load_from_def
from .builder.packager import package_public_release
from .builder.quest_builder import build_quest_pack, install_quest_pack
from .config import StudioConfig
from .model.project import QuestProject
from .formats.cam import CamArchive, write_cam
from .formats.h3_def import H3Def
from .formats.h3_lod import H3Lod
from .formats.imag import merge_bundles
from .formats.setnames import load_set_names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="homm3studio4majesty", description="HoMM3Studio4Majesty")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("gui", help="Launch the PySide6 Studio GUI")
    p_inst = sub.add_parser("install-gui", help="Launch the simple 1-screen Quest Installer Wizard")
    p_inst.add_argument("--project", default=None, help="Optional path to a custom .project.json")

    p_exp = sub.add_parser("export", help="Export a sprite from a .cam or .lod to PNG seq / sheet / PSD")
    p_exp.add_argument("--source", required=True, help="Path to .cam or .lod archive")
    p_exp.add_argument("--id", required=True, help="IMAG 4-char ID (for .cam) or .def filename (for .lod)")
    p_exp.add_argument("--format", choices=("png_seq", "sheet", "psd"), default="psd")
    p_exp.add_argument("--out", required=True, help="Output directory")

    p_imp = sub.add_parser("import-cam", help="Import PNG seq / sheet JSON / PSD and compile to .cam")
    p_imp.add_argument("--input", required=True, help="Path to manifest.json, sheet.json, .psd, or PNG folder")
    p_imp.add_argument("--kind", choices=("png_seq", "sheet", "psd"), required=True)
    p_imp.add_argument("--imag-id", default="HC00")
    p_imp.add_argument("--out-cam", required=True)

    p_bld = sub.add_parser("build", help="Build (and optionally install) a QuestProject JSON")
    p_bld.add_argument("project_json", help="Path to .project.json")
    p_bld.add_argument("--out", default=None, help="Optional output folder")
    p_bld.add_argument("--force", action="store_true", help="Allow overwriting a non-empty --out folder")
    p_bld.add_argument("--install", action="store_true", help="Install into Majesty user Quests folder")

    p_pkg = sub.add_parser("package", help="Package a clean art-free public release .zip")
    p_pkg.add_argument("project_json", help="Path to .project.json")
    p_pkg.add_argument("--out", required=True, help="Output .zip path")
    p_pkg.add_argument(
        "--original-asset",
        action="append",
        default=[],
        help="Optional user-authored original asset file to include under original_assets/",
    )

    args = parser.parse_args(argv)
    if args.cmd in (None, "gui"):
        from .ui.main_window import run_gui

        return run_gui()
    if args.cmd == "install-gui":
        from .ui.installer_wizard import run_installer_gui

        return run_installer_gui(initial_project=args.project)

    cfg = StudioConfig.load()

    if args.cmd == "export":
        src = Path(args.source)
        if src.suffix.lower() == ".cam":
            sprite = load_from_cam(CamArchive(src), args.id, load_set_names(cfg.data_dir))
        elif src.suffix.lower() == ".lod":
            lod = H3Lod(src)
            sprite = load_from_def(H3Def(lod.read(args.id)), Path(args.id).stem, expand_map_hero_8dir=True)
        else:
            raise ValueError(f"Unsupported archive: {src}")

        if args.format == "png_seq":
            res = export_png_sequence(sprite, args.out)
        elif args.format == "sheet":
            res = export_sprite_sheet(sprite, args.out)
        else:
            res = export_layered_psd(sprite, args.out)
        print(f"Exported: {res}")
        return 0

    if args.cmd == "import-cam":
        if args.kind == "png_seq":
            sprite = import_png_sequence(args.input)
        elif args.kind == "sheet":
            sprite = import_sprite_sheet(args.input)
        else:
            sprite = import_layered_psd(args.input)
        bundle = compile_unified_sprite_to_bundle(sprite, imag_id=args.imag_id)
        out = write_cam(args.out_cam, merge_bundles([bundle]))
        print(f"Compiled: {out} ({out.stat().st_size:,} bytes)")
        return 0

    if args.cmd == "build":
        proj = QuestProject.load(args.project_json)
        res = build_quest_pack(proj, cfg, out_dir=args.out, force=args.force, log_cb=print)
        if not res.success:
            return 1
        if args.install:
            install_quest_pack(res.output_dir, cfg, log_cb=print)
        return 0

    if args.cmd == "package":
        proj = QuestProject.load(args.project_json)
        out_zip = package_public_release(
            proj,
            args.out,
            original_assets=args.original_asset,
            log_cb=print,
        )
        print(f"Packaged: {out_zip}")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
