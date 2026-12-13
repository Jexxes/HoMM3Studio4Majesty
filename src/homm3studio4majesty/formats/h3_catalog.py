"""Catalog and categorization helpers for Heroes III (`.def`/`.pak`) and Majesty (`.cam`) sprites."""

from __future__ import annotations

import re
from pathlib import Path

H3_CATEGORIES: tuple[str, ...] = (
    "Map Heroes (AH)",
    "Combat Heroes (CH)",
    "Towns & Castles (AVC)",
    "Map Buildings & Dwellings",
    "Map Monsters (AVW)",
    "Combat Creatures",
    "Artifacts (AVA)",
    "Spells & Effects",
    "Landscape & Resources",
    "Other / UI",
)

MAJESTY_CATEGORIES: tuple[str, ...] = (
    "Buildings & Lairs",
    "Heroes & Monsters",
    "Spells & Effects",
    "UI & Other",
)

H3_HERO_CLASSES: dict[int, tuple[str, str]] = {
    0: ("Castle", "Knight"),
    1: ("Castle", "Cleric"),
    2: ("Rampart", "Ranger"),
    3: ("Rampart", "Druid"),
    4: ("Tower", "Alchemist"),
    5: ("Tower", "Wizard"),
    6: ("Inferno", "Demoniac"),
    7: ("Inferno", "Heretic"),
    8: ("Necropolis", "Death Knight"),
    9: ("Necropolis", "Necromancer"),
    10: ("Dungeon", "Overlord"),
    11: ("Dungeon", "Warlock"),
    12: ("Stronghold", "Barbarian"),
    13: ("Stronghold", "Battle Mage"),
    14: ("Fortress", "Beastmaster"),
    15: ("Fortress", "Witch"),
    16: ("Conflux", "Planeswalker"),
    17: ("Conflux", "Elementalist"),
}

H3_TOWN_PREFIXES: tuple[tuple[str, str], ...] = (
    ("avchfor", "Conflux"),
    ("avccas", "Castle"),
    ("avcram", "Rampart"),
    ("avctow", "Tower"),
    ("avcinf", "Inferno"),
    ("avcnec", "Necropolis"),
    ("avcdun", "Dungeon"),
    ("avcstr", "Stronghold"),
    ("avcfor", "Fortress"),
    ("avcgar", "Garrison"),
)

H3_NOTABLE_ARTIFACTS: dict[int, str] = {
    7: "Centaur's Axe",
    10: "Ogre's Club of Havoc",
    11: "Sword of Hellfire",
    12: "Titan's Gladius",
    13: "Shield of the Dwarven Lords",
    17: "Sentinel's Shield",
    19: "Helm of the Alabaster Unicorn",
    24: "Thunder Helmet",
    25: "Breastplate of Petrified Wood",
    30: "Titan's Cuirass",
    60: "Bow of Elven Cherrywood",
    94: "Ring of Vitality",
    98: "Boots of Speed",
    128: "Pandora's Box",
    129: "Armageddon's Blade",
    130: "Angelic Alliance",
}

H3_NOTABLE_EFFECTS: dict[str, str] = {
    "c04spe0": "Death Ripple",
    "c01spw": "Bless / Chalice",
    "c03spa0": "Lightning Bolt",
    "c03spa1": "Lightning Hit Sparks",
    "c07spf0": "Fireball Explosion",
    "c06spw0": "Frost Ring",
    "c09spf0": "Inferno",
    "c10spa0": "Chain Lightning",
    "c05spe0": "Implosion",
    "c03spw0": "Cure",
    "c13spw0": "Prayer",
    "c14spe0": "Animate Dead",
}

_AH_RE = re.compile(r"^ah(\d{2})(?:_|$)")
_CH_RE = re.compile(r"^ch(\d{2})(?:_|$)")
_AVA_RE = re.compile(r"^ava(\d{4})$")
_SPELL_RE = re.compile(r"^(?:c\d{2}sp|sp\d{2})")
_CREATURE_RE = re.compile(r"^c[a-z][a-z0-9]{2,6}$")
_UI_C_PREFIXES = ("cpr", "cbtn", "csel", "cadv", "crport", "crstk")


def classify_h3_sprite(name: str) -> tuple[str, str]:
    """Return `(category, human_label)` for a HoMM3 `.def` or HD `.pak` sprite name."""
    stem = Path(name).stem.lower()

    m = _AH_RE.match(stem)
    if m:
        cls_info = H3_HERO_CLASSES.get(int(m.group(1)))
        label = f"{cls_info[0]} {cls_info[1]}" if cls_info else ""
        return "Map Heroes (AH)", label

    m = _CH_RE.match(stem)
    if m:
        cls_info = H3_HERO_CLASSES.get(int(m.group(1)))
        label = f"{cls_info[0]} {cls_info[1]} (Combat)" if cls_info else ""
        return "Combat Heroes (CH)", label

    if stem.startswith("avc"):
        label = ""
        for prefix, town_name in H3_TOWN_PREFIXES:
            if stem.startswith(prefix):
                label = town_name
                break
        return "Towns & Castles (AVC)", label

    m = _AVA_RE.match(stem)
    if m:
        return "Artifacts (AVA)", H3_NOTABLE_ARTIFACTS.get(int(m.group(1)), "")
    if stem == "artifact":
        return "Artifacts (AVA)", ""

    if _SPELL_RE.match(stem) or stem in H3_NOTABLE_EFFECTS:
        return "Spells & Effects", H3_NOTABLE_EFFECTS.get(stem, "")

    if stem.startswith(("avg", "avs", "avm", "avx")):
        return "Map Buildings & Dwellings", ""

    if stem.startswith("avw"):
        return "Map Monsters (AVW)", ""

    if stem.startswith(("avl", "avt", "avr")):
        return "Landscape & Resources", ""

    if _CREATURE_RE.match(stem) and not stem.startswith(_UI_C_PREFIXES):
        return "Combat Creatures", ""

    return "Other / UI", ""


def format_h3_display_label(name: str) -> str:
    """Format a HoMM3 sprite name with its human-readable label when available."""
    _, label = classify_h3_sprite(name)
    return f"{name}  —  {label}" if label else name


def classify_majesty_imag(imag_id: str) -> str:
    """Classify a 4-char Majesty `IMAG` ID into a high-level category."""
    pfx = imag_id[:2].upper()
    if pfx in {"AB", "BB"}:
        return "Buildings & Lairs"
    if pfx in {"AV", "BV"}:
        return "Heroes & Monsters"
    if pfx in {"HR", "WR", "NR", "WP"}:
        return "Spells & Effects"
    return "UI & Other"
