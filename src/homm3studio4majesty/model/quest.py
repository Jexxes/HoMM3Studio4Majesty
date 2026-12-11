"""Art-free JSON-serializable Quest Logic specifications (restrictions, waves, objectives, raw GPL)."""

from __future__ import annotations

from dataclasses import dataclass, field

RESTRICTION_MODES = ("disable", "enable", "limit")
OBJECTIVE_KINDS = ("destroy_lairs", "defeat_units", "survive_days", "gold_threshold")
MS_PER_DAY = 60000

COMMON_MX_BUILDINGS = (
    "Warriors_Guild",
    "Wizards_Guild",
    "Rangers_Guild",
    "Rogues_Guild",
    "Marketplace1",
    "Marketplace2",
    "Marketplace3",
    "Blacksmith",
    "Guardhouse",
    "Inn",
    "Fairgrounds",
    "Royal_Gardens",
    "Trading_Post",
    "Embassy",
    "Library",
    "Wizards_Tower",
    "Elven_Bungalow",
    "Dwarven_Settlement",
    "Gnome_Hovel",
    "Temple_Agrela",
    "Temple_Dauros",
    "Temple_Fervus",
    "Temple_Helia",
    "Temple_Krolm",
    "Temple_Krypta",
    "Temple_Lunord",
    "Hall_Of_Lords",
    "Mausoleum",
    "Outpost",
    "Sorcerers_Abode",
)


@dataclass
class BuildingRestrictionSpec:
    """Building/unit availability rule applied at quest start."""

    unit_name: str = "Fairgrounds"
    mode: str = "disable"  # "disable" | "enable" | "limit"
    limit: int = 1


@dataclass
class WaveEventSpec:
    """Timed or repeating enemy wave and/or chat announcement."""

    name: str = "Wave_1"
    delay_ms: int = 60000
    repeat_interval_ms: int = 0
    unit_name: str = "Minotaur"
    count: int = 2
    min_dist: int = 900
    max_dist: int = 1600
    minimap_beacon: bool = True
    chat_message: str = ""


@dataclass
class QuestObjectiveSpec:
    """Quest victory trigger checked periodically or after N days."""

    kind: str = "destroy_lairs"  # "destroy_lairs" | "defeat_units" | "survive_days" | "gold_threshold"
    target_names: list[str] = field(default_factory=list)
    days: int = 10
    gold_amount: int = 10000
    check_interval_ms: int = 5000
    victory_chat_message: str = ""


@dataclass
class QuestLogicSpec:
    """Complete quest-level rules, events, objectives, and raw GPL escape hatches."""

    restrictions: list[BuildingRestrictionSpec] = field(default_factory=list)
    waves: list[WaveEventSpec] = field(default_factory=list)
    objectives: list[QuestObjectiveSpec] = field(default_factory=list)
    intro_chat_message: str = ""
    raw_gpl_init: str = ""
    raw_gpl_extra: str = ""
