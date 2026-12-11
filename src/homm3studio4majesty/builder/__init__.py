"""Official Majesty Gold HD (MX) SDK Quest Pack builder, compiler, and safe installer."""

from .gpl_gen import generate_dat, generate_gpl, generate_gplproj
from .quest_builder import BuildResult, build_quest_pack, install_quest_pack
from .xml_gen import (
    generate_buildings_xml,
    generate_characters_xml,
    generate_mqxml,
    generate_text_xml,
)

__all__ = [
    "generate_buildings_xml",
    "generate_characters_xml",
    "generate_text_xml",
    "generate_mqxml",
    "generate_dat",
    "generate_gpl",
    "generate_gplproj",
    "BuildResult",
    "build_quest_pack",
    "install_quest_pack",
]
