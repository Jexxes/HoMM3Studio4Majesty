"""Top-level `QuestProject` dataclass with JSON serialization (strictly art-free)."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .assets import (
    ArtSourceSpec,
    BuildingSpec,
    EffectSpec,
    ItemBonus,
    ItemSpec,
    SpellSpec,
    UnitSpec,
)
from .quest import (
    BuildingRestrictionSpec,
    QuestLogicSpec,
    QuestObjectiveSpec,
    WaveEventSpec,
)


@dataclass
class QuestProject:
    """Complete definition of a Majesty Gold HD (MX) Quest Pack."""

    project_version: int = 1
    quest_guid: str = field(default_factory=lambda: "{" + str(uuid.uuid4()).upper() + "}")
    quest_name: str = "HOMM3_QUEST"  # Must match GPL entry function & fit inside template .q slot
    file_prefix: str = "HoMM3Custom"  # Unique prefix for .cam / .bcd / .xml / .mqxml
    display_name: str = "Heroes of Might & Magic III Quest"
    difficulty: str = "Medium"  # Easy | Medium | Hard | Master
    short_description: str = "Defeat the Heroes III invaders and their Dungeon stronghold."
    long_description: str = (
        "A portal from Erathia has opened in Ardania![newline][newline]"
        "Destroy the Dungeon lair and defeat the Overlord boss to claim victory."
    )
    win_message: str = "Victory! Ardania is safe from the Erathian incursion."
    loss_message: str = "Your Palace has fallen."
    template_q: str = "QuestsMX/Legendary_Heroes.q"  # Relative to Majesty dir (16-char entry slot)

    buildings: list[BuildingSpec] = field(default_factory=list)
    units: list[UnitSpec] = field(default_factory=list)
    items: list[ItemSpec] = field(default_factory=list)
    effects: list[EffectSpec] = field(default_factory=list)
    spells: list[SpellSpec] = field(default_factory=list)
    quest_logic: QuestLogicSpec = field(default_factory=QuestLogicSpec)

    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return target

    @classmethod
    def from_dict(cls, data: dict) -> "QuestProject":
        buildings = []
        b_fields = BuildingSpec.__dataclass_fields__
        a_fields = ArtSourceSpec.__dataclass_fields__
        for b in data.get("buildings", []):
            art_d = {k: v for k, v in b.get("art", {}).items() if k in a_fields}
            b_copy = {k: v for k, v in b.items() if k in b_fields and k != "art"}
            buildings.append(BuildingSpec(**b_copy, art=ArtSourceSpec(**art_d)))

        units = []
        u_fields = UnitSpec.__dataclass_fields__
        for u in data.get("units", []):
            art_d = {k: v for k, v in u.get("art", {}).items() if k in a_fields}
            u_copy = {k: v for k, v in u.items() if k in u_fields and k != "art"}
            units.append(UnitSpec(**u_copy, art=ArtSourceSpec(**art_d)))

        items = []
        i_fields = ItemSpec.__dataclass_fields__
        ib_fields = ItemBonus.__dataclass_fields__
        for it in data.get("items", []):
            art_d = {k: v for k, v in it.get("art", {}).items() if k in a_fields}
            bonuses = [
                ItemBonus(**{k: v for k, v in bd.items() if k in ib_fields})
                for bd in it.get("bonuses", [])
            ]
            it_copy = {k: v for k, v in it.items() if k in i_fields and k not in ("art", "bonuses")}
            items.append(ItemSpec(**it_copy, art=ArtSourceSpec(**art_d), bonuses=bonuses))

        effects = []
        e_fields = EffectSpec.__dataclass_fields__
        for eff in data.get("effects", []):
            art_d = {k: v for k, v in eff.get("art", {}).items() if k in a_fields}
            e_copy = {k: v for k, v in eff.items() if k in e_fields and k != "art"}
            effects.append(EffectSpec(**e_copy, art=ArtSourceSpec(**art_d)))

        spells = []
        s_fields = SpellSpec.__dataclass_fields__
        for sp in data.get("spells", []):
            s_copy = {k: v for k, v in sp.items() if k in s_fields}
            spells.append(SpellSpec(**s_copy))

        ql_raw = data.get("quest_logic") or {}
        br_fields = BuildingRestrictionSpec.__dataclass_fields__
        we_fields = WaveEventSpec.__dataclass_fields__
        qo_fields = QuestObjectiveSpec.__dataclass_fields__
        ql_fields = QuestLogicSpec.__dataclass_fields__
        restrictions = [
            BuildingRestrictionSpec(**{k: v for k, v in r.items() if k in br_fields})
            for r in ql_raw.get("restrictions", [])
        ]
        waves = [
            WaveEventSpec(**{k: v for k, v in w.items() if k in we_fields})
            for w in ql_raw.get("waves", [])
        ]
        objectives = [
            QuestObjectiveSpec(**{k: v for k, v in o.items() if k in qo_fields})
            for o in ql_raw.get("objectives", [])
        ]
        ql_scalars = {
            k: v
            for k, v in ql_raw.items()
            if k in ql_fields and k not in ("restrictions", "waves", "objectives")
        }
        quest_logic = QuestLogicSpec(
            **ql_scalars,
            restrictions=restrictions,
            waves=waves,
            objectives=objectives,
        )

        scalar_fields = {
            k: v
            for k, v in data.items()
            if k in cls.__dataclass_fields__
            and k not in ("buildings", "units", "items", "effects", "spells", "quest_logic")
        }
        return cls(
            **scalar_fields,
            buildings=buildings,
            units=units,
            items=items,
            effects=effects,
            spells=spells,
            quest_logic=quest_logic,
        )

    @classmethod
    def load(cls, path: str | Path) -> "QuestProject":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(raw)

    @classmethod
    def create_starter_sample(cls) -> "QuestProject":
        """Create a ready-to-build sample MX quest with 1 Dungeon lair, 1 enemy Overlord, and 1 Boss."""
        return cls(
            quest_name="HOMM3_SAMPLE_QST",
            file_prefix="HoMM3Sample",
            display_name="HoMM3 Sample: Dungeon Incursion",
            buildings=[
                BuildingSpec(
                    id="BH01",
                    name="HoMM3_Dungeon",
                    display_name="Dungeon",
                    kind="lair",
                    delivery_mode="additive",
                    template_building_id="BBB3",
                    image_id="HC00",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVCDUNG0.def",
                        scale=0.0,
                        fill_selection_holes=True,
                    ),
                    max_hp=800,
                    gold_bounty=1500,
                    spawn_types=["HoMM3_Overlord", "Minotaur"],
                    special_spawn_type="Minotaur",
                    base_spawn_rate=35000,
                    difficulty=5,
                    place_count=1,
                    min_dist=900,
                    max_dist=1800,
                    minimap_beacon=True,
                ),
                BuildingSpec(
                    id="BG01",
                    name="HoMM3_Castle_Embassy",
                    display_name="Erathian Embassy",
                    kind="guild",
                    delivery_mode="additive",
                    guild_recruit_mode="embassy_auto",
                    auto_recruit_interval_ms=30000,
                    template_building_id="ABV1",
                    image_id="HC02",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVCCAST0.def",
                        scale=0.0,
                        fill_selection_holes=True,
                    ),
                    cost=700,
                    max_hp=650,
                    produces=["HoMM3_Crusader"],
                    max_guild_members=3,
                    place_count=1,
                    min_dist=350,
                    max_dist=650,
                    minimap_beacon=False,
                ),
            ],
            units=[
                UnitSpec(
                    id="BK00",
                    name="HoMM3_Overlord",
                    display_name="Dungeon Overlord",
                    kind="monster",
                    template_unit_id="BVP1",
                    image_id="HC10",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AH10_.def",
                        scale=0.65,
                        fill_selection_holes=False,
                    ),
                    max_hp=110,
                    attack=75,
                    parry=60,
                    dodge=55,
                    gold_drop=250,
                    experience=600,
                    ai_script="Raider",
                    place_count=0,
                ),
                UnitSpec(
                    id="BK01",
                    name="HoMM3_Warlock_Boss",
                    display_name="Dread Warlock",
                    kind="boss",
                    template_unit_id="BVP1",
                    image_id="HC11",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AH11_.def",
                        scale=0.80,
                        fill_selection_holes=False,
                    ),
                    max_hp=450,
                    attack=90,
                    parry=75,
                    dodge=65,
                    magic_resistance=45,
                    gold_drop=1500,
                    experience=2500,
                    ai_script="Raider",
                    resist_critical=True,
                    reveal_on_birth=True,
                    minimap_beacon=True,
                    victory_on_death=True,
                    allowed_spells=["HoMM3_Death_Ripple"],
                    place_count=1,
                    min_dist=800,
                    max_dist=1500,
                ),
                UnitSpec(
                    id="BH10",
                    name="HoMM3_Crusader",
                    display_name="Erathian Crusader",
                    kind="hero",
                    template_unit_id="AVL1",
                    image_id="HC12",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AH00_.def",
                        scale=0.65,
                        fill_selection_holes=False,
                    ),
                    cost=450,
                    max_hp=24,
                    attack=75,
                    parry=55,
                    dodge=45,
                    strength=20,
                    vitality=20,
                    artifice=10,
                    willpower=15,
                    primary_stat="Strength",
                    hero_decision_tree="warrior_tree",
                    allowed_weapon="Longsword",
                    allowed_armor="Plate",
                    place_count=0,
                ),
                UnitSpec(
                    id="BK02",
                    name="HoMM3_Death_Knight",
                    display_name="Death Knight",
                    kind="monster",
                    template_unit_id="BVP1",
                    image_id="HC13",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AH08_.def",
                        scale=0.70,
                        fill_selection_holes=False,
                    ),
                    max_hp=175,
                    attack=85,
                    parry=70,
                    dodge=55,
                    strength=20,
                    magic_resistance=35,
                    weapon_damage=14,
                    armor_damage=6,
                    gold_drop=450,
                    experience=900,
                    ai_script="Raider",
                    minimap_beacon=True,
                    place_count=1,
                    min_dist=850,
                    max_dist=1600,
                    help_text="Death Knight[newline]A mounted Necropolis champion from Heroes III.",
                ),
            ],
            items=[
                ItemSpec(
                    id="BI00",
                    name="HoMM3_Centaurs_Axe",
                    display_name="Centaur's Axe",
                    image_id="HC40",
                    art_mode="homm3_artifact",
                    artifact_index=7,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVA0007.def",
                        scale=1.0,
                        fill_selection_holes=False,
                    ),
                    can_drop_item=2,
                    help_text="Centaur's Axe[newline]A Heroes III artifact. Melee attack +10.",
                    bonuses=[ItemBonus("Melee (HtoH)", 10)],
                    placement_mode="building",
                    placement_target="HoMM3_Dungeon",
                ),
                ItemSpec(
                    id="BI01",
                    name="HoMM3_Boots_Of_Speed",
                    display_name="Boots of Speed",
                    image_id="HC41",
                    art_mode="homm3_artifact",
                    artifact_index=98,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVA0098.def",
                        scale=1.0,
                        fill_selection_holes=False,
                    ),
                    can_drop_item=2,
                    help_text="Boots of Speed[newline]A Heroes III artifact. Movement speed +150, Dodge +10.",
                    bonuses=[ItemBonus("Speed", 150), ItemBonus("Dodge", 10)],
                    placement_mode="palace",
                    placement_target="",
                ),
                ItemSpec(
                    id="BI02",
                    name="HoMM3_Ring_Of_Vitality",
                    display_name="Ring of Vitality",
                    image_id="HC42",
                    art_mode="homm3_artifact",
                    artifact_index=94,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVA0094.def",
                        scale=1.0,
                        fill_selection_holes=False,
                    ),
                    can_drop_item=2,
                    help_text="Ring of Vitality[newline]A Heroes III artifact. Max HP +60, Magic Resistance +15.",
                    bonuses=[ItemBonus("Max HP", 60), ItemBonus("Magic Resistance", 15)],
                    placement_mode="unit",
                    placement_target="HoMM3_Warlock_Boss",
                ),
                ItemSpec(
                    id="BI03",
                    name="HoMM3_Sword_Of_Hellfire",
                    display_name="Sword of Hellfire",
                    image_id="HC43",
                    art_mode="homm3_artifact",
                    artifact_index=11,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVA0011.def",
                        scale=1.0,
                        fill_selection_holes=False,
                    ),
                    can_drop_item=2,
                    help_text="Sword of Hellfire[newline]A Heroes III artifact. Melee attack +18, Strength +6.",
                    bonuses=[ItemBonus("Melee (HtoH)", 18), ItemBonus("Strength", 6)],
                    placement_mode="unit",
                    placement_target="HoMM3_Death_Knight",
                ),
            ],
            effects=[
                EffectSpec(
                    id="HE00",
                    name="HoMM3_Death_Ripple_Effector",
                    display_name="Death Ripple",
                    kind="overlay",
                    delivery_mode="additive",
                    template_effect_id="HRB1",
                    image_id="HC50",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="C04SPE0.def",
                        scale=0.65,
                        offset_x=0,
                        offset_y=20,
                        fill_selection_holes=False,
                    ),
                    anchor_mode="center",
                    attachment_point_id=0,
                    stack_priority=0,
                    default_sound="0",
                )
            ],
            spells=[
                SpellSpec(
                    id="HS00",
                    name="HoMM3_Death_Ripple",
                    display_name="Death Ripple",
                    kind="action",
                    spell_type="Attack",
                    effect_mode="aoe_damage",
                    power=20,
                    aoe_radius=160,
                    timeout_duration_ms=8000,
                    character_level=0,
                    spell_rank=1,
                    sound="Energy_Blast",
                    overlay_name="HoMM3_Death_Ripple_Effector",
                )
            ],
            quest_logic=QuestLogicSpec(
                intro_chat_message="A portal from Erathia has opened! Defeat the Dread Warlock and his Death Knight champion!",
                waves=[
                    WaveEventSpec(
                        name="Overlord_Raid",
                        delay_ms=90000,
                        repeat_interval_ms=0,
                        unit_name="HoMM3_Overlord",
                        count=2,
                        min_dist=900,
                        max_dist=1600,
                        minimap_beacon=True,
                        chat_message="Erathian Overlords march toward your kingdom!",
                    )
                ],
            ),
        )
