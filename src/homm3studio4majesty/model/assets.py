"""Pure-JSON asset specification dataclasses (no copyrighted art bytes stored)."""

from __future__ import annotations

from dataclasses import dataclass, field

HERO_PRIMARY_STATS: dict[str, int] = {
    "Intelligence": 1,
    "WillPower": 2,
    "Strength": 3,
    "Vitality": 4,
    "Artifice": 5,
}
HERO_PRIMARY_ATTRIB: dict[str, str] = {
    "Intelligence": "ATTRIB_Intelligence",
    "WillPower": "ATTRIB_WillPower",
    "Strength": "ATTRIB_Strength",
    "Vitality": "ATTRIB_Vitality",
    "Artifice": "ATTRIB_Artifice",
}
HERO_DECISION_TREES: tuple[str, ...] = (
    "warrior_tree",
    "ranger_tree",
    "wizard_tree",
    "rogue_tree",
    "healer_tree",
    "monk_tree",
    "paladin_tree",
    "barbarian_tree",
    "adept_tree",
    "solarus_tree",
    "cultist_tree",
    "priestess_tree",
    "dwarf_tree",
    "elf_tree",
    "gnome_tree",
)
HERO_WEAPONS: tuple[str, ...] = ("", "Longsword", "Axeclub", "Dagger", "Longbow", "Crossbow", "Mace", "Staff")
HERO_ARMORS: tuple[str, ...] = ("", "Plate", "Chain", "Leather")

ITEM_BONUSES: dict[str, tuple[str, str | None, int]] = {
    "Melee (HtoH)": ("ATTRIB_HtoH", None, 1),
    "Ranged": ("ATTRIB_Ranged", None, 1),
    "Parry": ("ATTRIB_Parry", None, 1),
    "Dodge": ("ATTRIB_Dodge", None, 1),
    "Max HP": ("ATTRIB_MaxHP", "ATTRIB_HP", 1),
    "Strength": ("ATTRIB_Strength", None, 1),
    "Intelligence": ("ATTRIB_Intelligence", None, 1),
    "Magic Resistance": ("ATTRIB_MagicResistance", None, 1),
    "Healing Potions": ("ATTRIB_NumHealingPotions", None, 1),
    "Gold": ("ATTRIB_Gold", None, 1),
    "Speed": ("ATTRIB_MovementRateModifier", None, -1),
}

EFFECT_KINDS: tuple[str, ...] = ("overlay", "projectile")
EFFECT_ANCHOR_MODES: tuple[str, ...] = ("center", "foot", "bolt")
SPELL_KINDS: tuple[str, ...] = ("action", "sovereign_override")
SPELL_TYPES: tuple[str, ...] = ("Attack", "CombatUtility", "Defense", "4")
SPELL_EFFECT_MODES: tuple[str, ...] = (
    "direct_damage",
    "aoe_damage",
    "heal",
    "buff",
    "summon",
    "raw_gpl",
)
SPELL_BUFF_STATS: dict[str, str] = {
    "Dodge": "ATTRIB_dodge",
    "Parry": "ATTRIB_parry",
    "Magic Resistance": "ATTRIB_magicresistance",
    "Melee (HtoH)": "ATTRIB_HtoH",
    "Strength": "ATTRIB_Strength",
    "Armor": "ATTRIB_armor_basic_damage",
}
SOVEREIGN_SPELL_SLOTS: tuple[str, ...] = (
    "Lightning_Bolt",
    "Fire_Ball",
    "Fire_Strike",
    "Earthquake",
    "Meteor_Storm",
    "Wind_Storm",
    "ChainLightning",
    "Vortex",
)


@dataclass
class ArtSourceSpec:
    """Reference to an art source (HoMM3 .lod/.def, HD .pak, Majesty .cam, or local PS/AE import)."""

    kind: str = "homm3_def"  # "homm3_def" | "homm3_pak" | "imported_png_seq" | "imported_sheet" | "imported_psd" | "majesty_cam"
    archive: str = "H3sprite.lod"  # Archive filename (for lod/pak/cam) or path (for imported_*)
    entry: str = "AVCDUNG0.def"  # .def name, HD entry name, or IMAG 4-char ID
    scale: float = 0.0  # 0.0 = auto-fit to Majesty template footprint/size
    offset_x: int = 0
    offset_y: int = 0
    fill_selection_holes: bool = True
    max_colors: int = 247


@dataclass
class BuildingSpec:
    """Custom buildable player building, guild, or monster lair (MX SDK schema)."""

    id: str = "BH01"  # 4-char XML Description ID
    name: str = "HoMM3_Dungeon"  # GPL/XML internal name
    display_name: str = "Dungeon"
    kind: str = "lair"  # "lair" | "player_building" | "guild"
    delivery_mode: str = "additive"  # "additive" | "slot_override"
    template_building_id: str = "BBB3"  # Majesty template (BBB3=Ancient Castle, ABG1=Library, ABV1=Warriors Guild)
    image_id: str = "HC00"  # 4-char IMAG ID in quest .cam
    art: ArtSourceSpec = field(default_factory=ArtSourceSpec)
    build_stage_arts: list[ArtSourceSpec] = field(default_factory=list)  # Optional custom art for Build-1..4 (sets 80..83)

    # Core stats
    cost: int = 800
    max_hp: int = 800
    gold_bounty: int = 1500
    income_amount: int = 40
    sight_range: int = 175
    dialog_id: str = ""  # Empty = inherit from template_building_id
    default_sound: str = ""  # Empty = inherit from template_building_id
    help_text: str = "A custom Heroes III structure."

    # Lair fields
    spawn_types: list[str] = field(default_factory=lambda: ["Minotaur"])
    special_spawn_type: str = "Minotaur"
    base_spawn_rate: int = 35000  # ms
    difficulty: int = 5

    # Guild / Player building fields (used in M2/M3)
    max_guild_members: int = 4
    produces: list[str] = field(default_factory=list)
    upgrade_to: str = ""
    guild_recruit_mode: str = "slot_override"  # "slot_override" | "embassy_auto"
    auto_recruit_interval_ms: int = 30000

    # Quest scripted placement
    place_count: int = 1
    min_dist: int = 900
    max_dist: int = 2000
    minimap_beacon: bool = True


@dataclass
class UnitSpec:
    """Custom enemy monster, boss, or recruitable hero (MX SDK schema)."""

    id: str = "BK00"  # 4-char XML Description ID
    name: str = "HoMM3_Overlord"
    display_name: str = "Overlord"
    kind: str = "monster"  # "monster" | "boss" | "hero"
    template_unit_id: str = "BVP1"  # Majesty template (BVP1=Minotaur, AVL1=Warrior)
    image_id: str = "HC10"
    art: ArtSourceSpec = field(
        default_factory=lambda: ArtSourceSpec(
            kind="homm3_def",
            archive="H3sprite.lod",
            entry="AH10_.def",
            scale=1.10,
            fill_selection_holes=False,
        )
    )
    dead_art_mode: str = "gravestone"  # "gravestone" | "custom" | "last_frame"
    dead_art: ArtSourceSpec | None = None

    # Combat & movement stats
    max_hp: int = 120
    speed: int = 2
    attack: int = 75
    parry: int = 60
    dodge: int = 55
    strength: int = 16
    intelligence: int = 12
    magic_resistance: int = 20
    armor_damage: int = 4
    weapon_damage: int = 10
    attack_min_range: int = 1
    attack_max_range: int = 1
    sight_range: int = 200
    gold_drop: int = 250
    experience: int = 600
    movement_class: str = "Class 1"
    default_sound: str = ""  # Empty = inherit from template
    dialog_id: str = ""  # Empty = AP97 for monsters/bosses, AP20 for heroes
    help_text: str = "A champion from Heroes of Might and Magic III."

    # AI & Boss options
    ai_script: str = "Raider"  # "Wandering" | "Raider"
    resist_critical: bool = False
    reveal_on_birth: bool = False
    minimap_beacon: bool = False
    victory_on_death: bool = False
    allowed_spells: list[str] = field(default_factory=list)

    # Quest scripted placement
    place_count: int = 0
    min_dist: int = 1000
    max_dist: int = 2200

    # Recruitable Hero fields (used when kind == "hero")
    cost: int = 450
    vitality: int = 18
    artifice: int = 10
    willpower: int = 14
    primary_stat: str = "Strength"
    name_gen_type: str = "NM15"
    recruit_delay: int = 10000
    allowed_weapon: str = "Longsword"
    allowed_armor: str = "Plate"
    hero_decision_tree: str = "warrior_tree"
    greed: int = 5
    loyalty: int = 75
    luck: int = 15
    hp_retreat_pct: int = 35
    upgrade_weapon_chance: int = 100
    upgrade_armor_chance: int = 100


@dataclass
class ItemBonus:
    """Attribute modifier applied when a hero acquires a Special Item."""

    stat: str = "Melee (HtoH)"
    amount: int = 10


@dataclass
class ItemSpec:
    """Custom Special / Inventory Item (SDK SpecialItemsExample schema)."""

    id: str = "BI00"  # 4-char XML Description ID
    name: str = "HoMM3_Centaurs_Axe"
    display_name: str = "Centaur's Axe"
    image_id: str = "HC40"
    art_mode: str = "homm3_artifact"  # "homm3_artifact" | "custom"
    artifact_index: int = 7
    art: ArtSourceSpec = field(
        default_factory=lambda: ArtSourceSpec(
            kind="homm3_def",
            archive="H3sprite.lod",
            entry="AVA0007.def",
            scale=1.0,
            fill_selection_holes=False,
        )
    )
    can_drop_item: int = 2  # 0=delete on death, 1=drop on gravestone, 2=drop immediately
    help_text: str = "Centaur's Axe[newline]A Heroes III artifact. Melee attack +10."
    bonuses: list[ItemBonus] = field(default_factory=lambda: [ItemBonus("Melee (HtoH)", 10)])
    grant_spells: list[str] = field(default_factory=list)
    placement_mode: str = "palace"  # "palace" | "building" | "unit"
    placement_target: str = ""


@dataclass
class EffectSpec:
    """Custom Overlay (Menu=11) or Projectile (Menu=10/11) sprite asset (MX SDK schema)."""

    id: str = "HE00"  # 4-char XML Description ID (or target ID e.g. HRB1/WRC1 for slot_override)
    name: str = "HoMM3_Death_Ripple_Effector"
    display_name: str = "Death Ripple"
    kind: str = "overlay"  # "overlay" | "projectile"
    delivery_mode: str = "additive"  # "additive" | "slot_override"
    template_effect_id: str = "HRB1"  # Majesty template IMAG (HRB1=Blessing, WPa2=Energy Blast missile, WRC1=Lightning)
    image_id: str = "HC50"  # 4-char IMAG ID in quest .cam
    art: ArtSourceSpec = field(
        default_factory=lambda: ArtSourceSpec(
            kind="homm3_def",
            archive="H3sprite.lod",
            entry="C04SPE0.def",
            scale=0.6,
            fill_selection_holes=False,
        )
    )
    anchor_mode: str = "center"  # "center" | "foot" | "bolt"
    attachment_point_id: int = 0
    stack_priority: int = 0
    movement_class: str = "fast missile"
    default_sound: str = "0"
    end_script: str = ""


@dataclass
class SpellSpec:
    """Custom Hero/Monster Action spell or Sovereign/Temple spell override (MX SDK schema)."""

    id: str = "HS00"  # 4-char Action Description ID
    name: str = "HoMM3_Death_Ripple"
    display_name: str = "Death Ripple"
    kind: str = "action"  # "action" | "sovereign_override"
    sovereign_slot: str = "Lightning_Bolt"
    spell_type: str = "Attack"  # "Attack" | "CombatUtility" | "Defense" | "4"
    effect_mode: str = "aoe_damage"  # "direct_damage" | "aoe_damage" | "heal" | "buff" | "summon" | "raw_gpl"
    power: int = 25
    aoe_radius: int = 160
    buff_stat: str = "Dodge"
    summon_unit: str = "Minotaur"
    summon_count: int = 2
    effector_duration_ms: int = 0
    timeout_duration_ms: int = 12000
    character_level: int = 0
    spell_rank: int = 1
    sound: str = "Energy_Blast"
    projectile_name: str = ""
    overlay_name: str = "HoMM3_Death_Ripple_Effector"
    raw_gpl_body: str = ""
