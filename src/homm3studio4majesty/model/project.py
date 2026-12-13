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
            stage_arts = [
                ArtSourceSpec(**{k: v for k, v in a.items() if k in a_fields})
                for a in b.get("build_stage_arts", [])
                if isinstance(a, dict)
            ]
            b_copy = {
                k: v
                for k, v in b.items()
                if k in b_fields and k not in ("art", "build_stage_arts")
            }
            buildings.append(BuildingSpec(**b_copy, art=ArtSourceSpec(**art_d), build_stage_arts=stage_arts))

        units = []
        u_fields = UnitSpec.__dataclass_fields__
        for u in data.get("units", []):
            art_d = {k: v for k, v in u.get("art", {}).items() if k in a_fields}
            dead_art_raw = u.get("dead_art")
            dead_art_spec = (
                ArtSourceSpec(**{k: v for k, v in dead_art_raw.items() if k in a_fields})
                if isinstance(dead_art_raw, dict)
                else None
            )
            u_copy = {
                k: v
                for k, v in u.items()
                if k in u_fields and k not in ("art", "dead_art")
            }
            units.append(UnitSpec(**u_copy, art=ArtSourceSpec(**art_d), dead_art=dead_art_spec))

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
                        scale=1.10,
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
                        scale=1.25,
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
                        scale=1.10,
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
                        scale=1.10,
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

    @classmethod
    def create_all_factions_template(cls) -> "QuestProject":
        """Create a complete 9-faction HoMM3 template quest (including Conflux and all 18 Hero classes)."""
        embassy_defs = [
            ("BG01", "HoMM3_Castle_Embassy", "Castle Embassy", "HC01", "AVCCASZ0.def", "HoMM3_Knight_Hero"),
            ("BG02", "HoMM3_Rampart_Embassy", "Rampart Embassy", "HC02", "AVCRAMZ0.def", "HoMM3_Ranger_Hero"),
            ("BG03", "HoMM3_Tower_Embassy", "Tower Embassy", "HC03", "AVCTOWZ0.def", "HoMM3_Wizard_Hero"),
            ("BG04", "HoMM3_Conflux_Embassy", "Conflux Embassy", "HC04", "AVChforZ.def", "HoMM3_Elementalist_Hero"),
        ]
        buildings: list[BuildingSpec] = [
            BuildingSpec(
                id=bid,
                name=name,
                display_name=disp,
                kind="guild",
                delivery_mode="additive",
                guild_recruit_mode="slot_override",
                auto_recruit_interval_ms=30000,
                template_building_id="ABV1",
                image_id=img_id,
                art=ArtSourceSpec(
                    kind="homm3_def",
                    archive="H3sprite.lod",
                    entry=entry,
                    scale=1.15,
                    fill_selection_holes=True,
                ),
                cost=700,
                max_hp=650,
                produces=[hero_name],
                max_guild_members=4,
                place_count=1,
                min_dist=350,
                max_dist=700,
                minimap_beacon=False,
            )
            for bid, name, disp, img_id, entry, hero_name in embassy_defs
        ]

        lair_defs = [
            ("BL01", "HoMM3_Inferno", "Inferno", "HC05", "AVCINFZ0.def", ["HoMM3_Demoniac", "HoMM3_Heretic"], "HoMM3_Demoniac"),
            ("BL02", "HoMM3_Necropolis", "Necropolis", "HC06", "AVCNECZ0.def", ["HoMM3_Death_Knight", "HoMM3_Necromancer"], "HoMM3_Death_Knight"),
            ("BL03", "HoMM3_Dungeon", "Dungeon", "HC07", "AVCDUNZ0.def", ["HoMM3_Overlord", "Minotaur"], "Minotaur"),
            ("BL04", "HoMM3_Stronghold", "Stronghold", "HC08", "AVCSTRZ0.def", ["HoMM3_Barbarian", "HoMM3_Battle_Mage"], "HoMM3_Barbarian"),
            ("BL05", "HoMM3_Fortress", "Fortress", "HC09", "AVCFORZ0.def", ["HoMM3_Beastmaster", "HoMM3_Witch"], "HoMM3_Beastmaster"),
        ]
        buildings.extend(
            BuildingSpec(
                id=bid,
                name=name,
                display_name=disp,
                kind="lair",
                delivery_mode="additive",
                template_building_id="BBB3",
                image_id=img_id,
                art=ArtSourceSpec(
                    kind="homm3_def",
                    archive="H3sprite.lod",
                    entry=entry,
                    scale=1.15,
                    fill_selection_holes=True,
                ),
                max_hp=850,
                gold_bounty=1500,
                spawn_types=spawns,
                special_spawn_type=special,
                base_spawn_rate=40000,
                difficulty=5,
                place_count=1,
                min_dist=950,
                max_dist=2000,
                minimap_beacon=True,
            )
            for bid, name, disp, img_id, entry, spawns, special in lair_defs
        )

        # 8 Allied Hero units (Castle, Rampart, Tower, Conflux)
        allied_hero_defs = [
            ("BH10", "HoMM3_Knight_Hero", "Castle Knight", "HC10", "AH00_.def", "warrior_tree", "Strength", "Longsword", "Plate", [], 0),
            ("BH11", "HoMM3_Cleric_Hero", "Castle Cleric", "HC11", "AH01_.def", "healer_tree", "WillPower", "Mace", "Chain", [], 1),
            ("BH12", "HoMM3_Ranger_Hero", "Rampart Ranger", "HC12", "AH02_.def", "ranger_tree", "Artifice", "Longbow", "Leather", [], 0),
            ("BH13", "HoMM3_Druid_Hero", "Rampart Druid", "HC13", "AH03_.def", "wizard_tree", "Intelligence", "Staff", "Leather", [], 1),
            ("BH14", "HoMM3_Alchemist_Hero", "Tower Alchemist", "HC14", "AH04_.def", "adept_tree", "Intelligence", "Staff", "Chain", ["HoMM3_Lightning_Bolt"], 1),
            ("BH15", "HoMM3_Wizard_Hero", "Tower Wizard", "HC15", "AH05_.def", "wizard_tree", "Intelligence", "Staff", "Leather", ["HoMM3_Lightning_Bolt"], 0),
            ("BH16", "HoMM3_Planeswalker_Hero", "Conflux Planeswalker", "HC16", "AH16_.def", "paladin_tree", "Strength", "Longsword", "Plate", [], 1),
            ("BH17", "HoMM3_Elementalist_Hero", "Conflux Elementalist", "HC17", "AH17_.def", "wizard_tree", "Intelligence", "Staff", "Leather", [], 0),
        ]
        units: list[UnitSpec] = [
            UnitSpec(
                id=uid,
                name=name,
                display_name=disp,
                kind="hero",
                template_unit_id="AVL1",
                image_id=img_id,
                art=ArtSourceSpec(
                    kind="homm3_def",
                    archive="H3sprite.lod",
                    entry=entry,
                    scale=1.10,
                    fill_selection_holes=False,
                ),
                cost=450,
                max_hp=26,
                attack=75,
                parry=55,
                dodge=45,
                strength=20 if pstat == "Strength" else 14,
                intelligence=20 if pstat == "Intelligence" else 14,
                vitality=20,
                artifice=18 if pstat == "Artifice" else 12,
                willpower=20 if pstat == "WillPower" else 14,
                primary_stat=pstat,
                hero_decision_tree=tree,
                allowed_weapon=weapon,
                allowed_armor=armor,
                allowed_spells=spells,
                place_count=place_cnt,
                min_dist=250,
                max_dist=500,
            )
            for uid, name, disp, img_id, entry, tree, pstat, weapon, armor, spells, place_cnt in allied_hero_defs
        ]

        # 10 Hostile Hero units (Inferno, Necropolis, Dungeon, Stronghold, Fortress)
        hostile_hero_defs = [
            ("BK06", "HoMM3_Demoniac", "Inferno Demoniac", "HC18", "AH06_.def", [], 0),
            ("BK07", "HoMM3_Heretic", "Inferno Heretic", "HC19", "AH07_.def", [], 0),
            ("BK08", "HoMM3_Death_Knight", "Death Knight", "HC20", "AH08_.def", ["HoMM3_Death_Ripple"], 1),
            ("BK09", "HoMM3_Necromancer", "Necromancer", "HC21", "AH09_.def", ["HoMM3_Death_Ripple"], 0),
            ("BK10", "HoMM3_Overlord", "Dungeon Overlord", "HC22", "AH10_.def", [], 0),
            ("BK12", "HoMM3_Barbarian", "Stronghold Barbarian", "HC24", "AH12_.def", [], 0),
            ("BK13", "HoMM3_Battle_Mage", "Stronghold Battle Mage", "HC25", "AH13_.def", ["HoMM3_Lightning_Bolt"], 0),
            ("BK14", "HoMM3_Beastmaster", "Fortress Beastmaster", "HC26", "AH14_.def", [], 0),
            ("BK15", "HoMM3_Witch", "Fortress Witch", "HC27", "AH15_.def", [], 0),
        ]
        for uid, name, disp, img_id, entry, spells, place_cnt in hostile_hero_defs:
            units.append(
                UnitSpec(
                    id=uid,
                    name=name,
                    display_name=disp,
                    kind="monster",
                    template_unit_id="BVP1",
                    image_id=img_id,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry=entry,
                        scale=1.10,
                        fill_selection_holes=False,
                    ),
                    max_hp=150,
                    attack=80,
                    parry=65,
                    dodge=55,
                    magic_resistance=25,
                    gold_drop=350,
                    experience=750,
                    ai_script="Raider",
                    minimap_beacon=place_cnt > 0,
                    allowed_spells=spells,
                    place_count=place_cnt,
                    min_dist=900,
                    max_dist=1700,
                )
            )

        units.append(
            UnitSpec(
                id="BK11",
                name="HoMM3_Warlock_Boss",
                display_name="Dread Warlock",
                kind="boss",
                template_unit_id="BVP1",
                image_id="HC23",
                art=ArtSourceSpec(
                    kind="homm3_def",
                    archive="H3sprite.lod",
                    entry="AH11_.def",
                    scale=1.25,
                    fill_selection_holes=False,
                ),
                max_hp=520,
                attack=92,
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
                min_dist=1100,
                max_dist=1900,
            )
        )

        return cls(
            quest_guid="{A11FAC70-0001-4000-8000-000000000009}",
            quest_name="HOMM3_ALL_FACTNS",
            file_prefix="HoMM3AllFactions",
            display_name="HoMM3 All Factions: Clash of Erathia",
            difficulty="Hard",
            short_description="All 9 Heroes III towns (including Conflux) and all 18 Hero classes clash in Ardania.",
            long_description=(
                "Nine portals from Antagarich have opened across Ardania![newline][newline]"
                "Castle, Rampart, Tower, and Conflux embassies rally their heroes to your banner, while "
                "Inferno, Necropolis, Dungeon, Stronghold, and Fortress strongholds launch relentless raids. "
                "Destroy all five hostile strongholds to claim victory."
            ),
            win_message="Victory! All hostile Heroes III strongholds have been vanquished!",
            loss_message="Your Palace has fallen.",
            template_q="QuestsMX/Legendary_Heroes.q",
            buildings=buildings,
            units=units,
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
                    placement_mode="building",
                    placement_target="HoMM3_Inferno",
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
                    placement_target="HoMM3_Warlock_Boss",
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
                ),
                EffectSpec(
                    id="HE01",
                    name="HoMM3_Lightning_Effector",
                    display_name="Lightning Bolt",
                    kind="overlay",
                    delivery_mode="additive",
                    template_effect_id="WRC1",
                    image_id="HC51",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="C03SPA0.def",
                        scale=1.0,
                        offset_x=0,
                        offset_y=0,
                        fill_selection_holes=False,
                    ),
                    anchor_mode="bolt",
                    attachment_point_id=0,
                    stack_priority=0,
                    default_sound="0",
                ),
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
                ),
                SpellSpec(
                    id="HS01",
                    name="HoMM3_Lightning_Bolt",
                    display_name="Lightning Bolt",
                    kind="action",
                    spell_type="Attack",
                    effect_mode="direct_damage",
                    power=35,
                    aoe_radius=0,
                    timeout_duration_ms=7000,
                    character_level=0,
                    spell_rank=1,
                    sound="Elect_Fury",
                    overlay_name="HoMM3_Lightning_Effector",
                ),
            ],
            quest_logic=QuestLogicSpec(
                intro_chat_message=(
                    "All nine Heroes III factions have entered Ardania! "
                    "Your Castle, Rampart, Tower, and Conflux embassies stand ready."
                ),
                waves=[
                    WaveEventSpec(
                        name="HoMM3_Inferno_Vanguard",
                        delay_ms=90000,
                        repeat_interval_ms=150000,
                        unit_name="HoMM3_Demoniac",
                        count=2,
                        min_dist=950,
                        max_dist=1700,
                        minimap_beacon=True,
                        chat_message="Inferno Demoniacs surge from the portal!",
                    )
                ],
                objectives=[
                    QuestObjectiveSpec(
                        kind="destroy_lairs",
                        target_names=[
                            "HoMM3_Inferno",
                            "HoMM3_Necropolis",
                            "HoMM3_Dungeon",
                            "HoMM3_Stronghold",
                            "HoMM3_Fortress",
                        ],
                        check_interval_ms=5000,
                        victory_chat_message="All hostile HoMM3 strongholds have fallen!",
                    )
                ],
            ),
        )

    @classmethod
    def create_armageddons_blade_quest(cls) -> "QuestProject":
        """Create a 3-Act story quest: shatter 5 hostile strongholds, slay Xeron, and claim Armageddon's Blade."""
        embassy_defs = [
            ("BG01", "HoMM3_Castle_Embassy", "Castle Embassy", "HC01", "AVCCASZ0.def", "HoMM3_Knight_Hero", 1),
            ("BG02", "HoMM3_Rampart_Embassy", "Rampart Embassy", "HC02", "AVCRAMZ0.def", "HoMM3_Ranger_Hero", 0),
            ("BG03", "HoMM3_Tower_Embassy", "Tower Embassy", "HC03", "AVCTOWZ0.def", "HoMM3_Wizard_Hero", 0),
            ("BG04", "HoMM3_Conflux_Embassy", "Conflux Embassy", "HC04", "AVChforZ.def", "HoMM3_Elementalist_Hero", 0),
        ]
        buildings: list[BuildingSpec] = [
            BuildingSpec(
                id=bid,
                name=name,
                display_name=disp,
                kind="guild",
                delivery_mode="additive",
                guild_recruit_mode="slot_override",
                template_building_id="ABV1",
                image_id=img_id,
                art=ArtSourceSpec(
                    kind="homm3_def",
                    archive="H3sprite.lod",
                    entry=entry,
                    scale=1.15,
                    fill_selection_holes=True,
                ),
                cost=700,
                max_hp=650,
                produces=[hero_name],
                max_guild_members=4,
                place_count=place_cnt,
                min_dist=350,
                max_dist=650,
                minimap_beacon=False,
            )
            for bid, name, disp, img_id, entry, hero_name, place_cnt in embassy_defs
        ]

        lair_defs = [
            ("BL01", "HoMM3_Inferno", "Inferno", "HC05", "AVCINFZ0.def", ["HoMM3_Demoniac", "HoMM3_Heretic"], "HoMM3_Demoniac"),
            ("BL02", "HoMM3_Necropolis", "Necropolis", "HC06", "AVCNECZ0.def", ["HoMM3_Death_Knight", "HoMM3_Necromancer"], "HoMM3_Death_Knight"),
            ("BL03", "HoMM3_Dungeon", "Dungeon", "HC07", "AVCDUNZ0.def", ["HoMM3_Overlord", "HoMM3_Warlock"], "HoMM3_Overlord"),
            ("BL04", "HoMM3_Stronghold", "Stronghold", "HC08", "AVCSTRZ0.def", ["HoMM3_Barbarian", "HoMM3_Battle_Mage"], "HoMM3_Barbarian"),
            ("BL05", "HoMM3_Fortress", "Fortress", "HC09", "AVCFORZ0.def", ["HoMM3_Beastmaster", "HoMM3_Witch"], "HoMM3_Beastmaster"),
        ]
        buildings.extend(
            BuildingSpec(
                id=bid,
                name=name,
                display_name=disp,
                kind="lair",
                delivery_mode="additive",
                template_building_id="BBB3",
                image_id=img_id,
                art=ArtSourceSpec(
                    kind="homm3_def",
                    archive="H3sprite.lod",
                    entry=entry,
                    scale=1.15,
                    fill_selection_holes=True,
                ),
                max_hp=900,
                gold_bounty=1500,
                spawn_types=spawns,
                special_spawn_type=special,
                base_spawn_rate=42000,
                difficulty=5,
                place_count=1,
                min_dist=1050,
                max_dist=2100,
                minimap_beacon=True,
            )
            for bid, name, disp, img_id, entry, spawns, special in lair_defs
        )

        # 8 Allied Hero units with distinct stats, equipment, roles, and signature spells
        allied_hero_defs = [
            (
                "BH10", "HoMM3_Knight_Hero", "Castle Knight", "HC10", "AH00_.def",
                "paladin_tree", "Strength", "Longsword", "Plate", ["HoMM3_Bless"], 0,
                30, 2, 82, 72, 42, 22, 12, 22, 12, 16, 20, 4, 2, 1, 500,
                "Castle Knight[newline]Armored Erathian frontliner. Heavy parry, high HP, and Bless.",
            ),
            (
                "BH11", "HoMM3_Cleric_Hero", "Castle Cleric", "HC11", "AH01_.def",
                "healer_tree", "WillPower", "Mace", "Chain", ["HoMM3_Cure", "HoMM3_Bless"], 1,
                22, 2, 62, 55, 45, 14, 18, 18, 12, 24, 35, 2, 1, 1, 450,
                "Castle Cleric[newline]Devout supporter who heals allies with Cure and empowers them with Bless.",
            ),
            (
                "BH12", "HoMM3_Ranger_Hero", "Rampart Ranger", "HC12", "AH02_.def",
                "ranger_tree", "Artifice", "Longbow", "Leather", [], 0,
                22, 3, 84, 42, 65, 15, 14, 18, 24, 14, 15, 3, 1, 140, 475,
                "Rampart Ranger[newline]Swift ranged marksman with high speed, dodge, and longbow reach.",
            ),
            (
                "BH13", "HoMM3_Druid_Hero", "Rampart Druid", "HC13", "AH03_.def",
                "wizard_tree", "Intelligence", "Staff", "Leather", ["HoMM3_Cure"], 0,
                24, 2, 74, 45, 52, 12, 24, 16, 14, 20, 35, 3, 1, 115, 500,
                "Rampart Druid[newline]Mystic of AvLee combining ranged nature blasts with Cure.",
            ),
            (
                "BH14", "HoMM3_Alchemist_Hero", "Tower Alchemist", "HC14", "AH04_.def",
                "adept_tree", "Intelligence", "Staff", "Chain", ["HoMM3_Lightning_Bolt"], 0,
                26, 2, 74, 62, 48, 16, 22, 20, 16, 16, 30, 3, 3, 1, 525,
                "Tower Alchemist[newline]Armored Bracada scholar combining steel defense with Lightning Bolt.",
            ),
            (
                "BH15", "HoMM3_Wizard_Hero", "Tower Wizard", "HC15", "AH05_.def",
                "wizard_tree", "Intelligence", "Staff", "Leather", ["HoMM3_Frost_Ring", "HoMM3_Lightning_Bolt"], 0,
                18, 2, 66, 40, 50, 10, 28, 15, 12, 20, 45, 1, 1, 1, 550,
                "Tower Wizard[newline]Master archmage of Bracada casting Frost Ring and Lightning Bolt.",
            ),
            (
                "BH16", "HoMM3_Planeswalker_Hero", "Conflux Planeswalker", "HC16", "AH16_.def",
                "paladin_tree", "Strength", "Longsword", "Plate", ["HoMM3_Bless"], 1,
                28, 3, 86, 66, 56, 22, 14, 20, 14, 16, 30, 4, 2, 1, 550,
                "Conflux Planeswalker[newline]Swift planar warrior blessed with high speed, melee power, and magic resistance.",
            ),
            (
                "BH17", "HoMM3_Elementalist_Hero", "Conflux Elementalist", "HC17", "AH17_.def",
                "wizard_tree", "Intelligence", "Staff", "Leather", ["HoMM3_Fireball"], 0,
                20, 2, 70, 44, 54, 11, 27, 16, 13, 20, 45, 1, 1, 1, 575,
                "Conflux Elementalist[newline]Pyromancer conjurer unleashing explosive Fireball.",
            ),
        ]
        units: list[UnitSpec] = [
            UnitSpec(
                id=uid,
                name=name,
                display_name=disp,
                kind="hero",
                template_unit_id="AVL1",
                image_id=img_id,
                art=ArtSourceSpec(
                    kind="homm3_def",
                    archive="H3sprite.lod",
                    entry=entry,
                    scale=1.10,
                    fill_selection_holes=False,
                ),
                cost=cost,
                max_hp=hp,
                speed=spd,
                attack=atk,
                parry=par,
                dodge=ddg,
                strength=str_,
                intelligence=int_,
                vitality=vit,
                artifice=art,
                willpower=wil,
                magic_resistance=mres,
                weapon_damage=wdmg,
                armor_damage=admg,
                attack_max_range=max_rng,
                primary_stat=pstat,
                hero_decision_tree=tree,
                allowed_weapon=weapon,
                allowed_armor=armor,
                allowed_spells=spells,
                place_count=place_cnt,
                min_dist=250,
                max_dist=500,
                help_text=help_txt,
            )
            for (
                uid, name, disp, img_id, entry, tree, pstat, weapon, armor, spells, place_cnt,
                hp, spd, atk, par, ddg, str_, int_, vit, art, wil, mres, wdmg, admg, max_rng, cost, help_txt,
            ) in allied_hero_defs
        ]

        # 10 Hostile Hero Raiders with distinct combat profiles and faction spells
        hostile_hero_defs = [
            ("BK06", "HoMM3_Demoniac", "Inferno Demoniac", "HC18", "AH06_.def", [], 145, 3, 84, 58, 56, 20, 12, 4, False, 350, 750, "Inferno Demoniac[newline]Fast Eeofol shock-raider who charges swiftly across the battlefield."),
            ("BK07", "HoMM3_Heretic", "Inferno Heretic", "HC19", "AH07_.def", ["HoMM3_Fireball"], 125, 2, 74, 52, 54, 35, 8, 3, False, 350, 750, "Inferno Heretic[newline]Demonologist casting explosive Fireball spells."),
            ("BK08", "HoMM3_Death_Knight", "Death Knight", "HC20", "AH08_.def", ["HoMM3_Death_Ripple"], 180, 2, 86, 72, 54, 40, 14, 6, False, 450, 900, "Death Knight[newline]Armored Deyja dreadlord wielding heavy blows and Death Ripple."),
            ("BK09", "HoMM3_Necromancer", "Necromancer", "HC21", "AH09_.def", ["HoMM3_Death_Ripple"], 115, 2, 70, 48, 52, 45, 7, 3, False, 350, 800, "Necromancer[newline]Dark sorcerer who blasts living foes with Death Ripple."),
            ("BK10", "HoMM3_Overlord", "Dungeon Overlord", "HC22", "AH10_.def", [], 170, 2, 85, 68, 55, 25, 13, 5, False, 400, 850, "Dungeon Overlord[newline]Disciplined Nighon warlord with strong attack and parry."),
            ("BK11", "HoMM3_Warlock", "Dungeon Warlock", "HC23", "AH11_.def", ["HoMM3_Fireball"], 120, 2, 72, 48, 56, 50, 7, 3, False, 400, 850, "Dungeon Warlock[newline]Arcane Nighon glass-cannon casting explosive Fireball."),
            ("BK12", "HoMM3_Barbarian", "Stronghold Barbarian", "HC24", "AH12_.def", [], 175, 3, 92, 54, 58, 10, 16, 8, True, 425, 850, "Stronghold Barbarian[newline]Fierce Krewlod berserker with crushing speed, critical immunity, and high damage."),
            ("BK13", "HoMM3_Battle_Mage", "Stronghold Battle Mage", "HC25", "AH13_.def", ["HoMM3_Lightning_Bolt"], 145, 2, 80, 60, 52, 30, 10, 4, False, 375, 800, "Stronghold Battle Mage[newline]Frontline Krewlod caster pairing melee toughness with Lightning Bolt."),
            ("BK14", "HoMM3_Beastmaster", "Fortress Beastmaster", "HC26", "AH14_.def", [], 220, 2, 76, 82, 50, 25, 10, 10, True, 450, 900, "Fortress Beastmaster[newline]Tatalian ironclad defender with massive HP, parry, and critical resistance."),
            ("BK15", "HoMM3_Witch", "Fortress Witch", "HC27", "AH15_.def", ["HoMM3_Frost_Ring"], 120, 3, 72, 50, 72, 40, 7, 3, False, 375, 800, "Fortress Witch[newline]Elusive swamp hexer with high dodge and chilling Frost Ring."),
        ]
        for uid, name, disp, img_id, entry, spells, hp, spd, atk, par, ddg, mres, wdmg, admg, rcrit, gold, xp, help_txt in hostile_hero_defs:
            units.append(
                UnitSpec(
                    id=uid,
                    name=name,
                    display_name=disp,
                    kind="monster",
                    template_unit_id="BVP1",
                    image_id=img_id,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry=entry,
                        scale=1.10,
                        fill_selection_holes=False,
                    ),
                    max_hp=hp,
                    speed=spd,
                    attack=atk,
                    parry=par,
                    dodge=ddg,
                    magic_resistance=mres,
                    weapon_damage=wdmg,
                    armor_damage=admg,
                    resist_critical=rcrit,
                    gold_drop=gold,
                    experience=xp,
                    ai_script="Raider",
                    allowed_spells=spells,
                    place_count=0,
                    min_dist=900,
                    max_dist=1700,
                    help_text=help_txt,
                )
            )

        units.append(
            UnitSpec(
                id="BK16",
                name="HoMM3_Xeron_Boss",
                display_name="Xeron, Keeper of the Blade",
                kind="boss",
                template_unit_id="BVP1",
                image_id="HC28",
                art=ArtSourceSpec(
                    kind="homm3_def",
                    archive="H3sprite.lod",
                    entry="AH06_.def",
                    scale=1.30,
                    fill_selection_holes=False,
                ),
                max_hp=720,
                speed=3,
                attack=96,
                parry=78,
                dodge=68,
                magic_resistance=50,
                weapon_damage=18,
                armor_damage=8,
                gold_drop=2500,
                experience=3500,
                ai_script="Raider",
                resist_critical=True,
                reveal_on_birth=True,
                minimap_beacon=True,
                victory_on_death=False,
                allowed_spells=["HoMM3_Fireball"],
                place_count=0,
                min_dist=900,
                max_dist=1700,
                help_text="Xeron, Keeper of the Blade[newline]Champion of Eeofol wielding Armageddon's Blade.",
            )
        )

        stage_script = "\n".join(
            [
                "Function HoMM3Blade_StageCheck()",
                "declare",
                "  list palaces, found, matched, heroes, bosses;",
                "  agent palace, boss, hero, winner, escort, bladeObj, AIRootAgent;",
                "  integer stage, remaining, tries;",
                "  coordinate spot;",
                "begin",
                '  AIRootAgent = $RetrieveAgent("GplAIRoot");',
                '  if ($HasAttribute("BladeQuestStage", AIRootAgent) == False) return;',
                '  stage = AIRootAgent\'s "BladeQuestStage";',
                "",
                "  palaces = $ListPalaces();",
                "  if ($ListSize(palaces) == 0) return;",
                "  palace = $ListMember(palaces, 1);",
                "  if ($IsDead(palace)) return;",
                "",
                "  if (stage == 0)",
                "  begin",
                '    $ListObjects(palace, "Lair", -1, found, #NotMyPlayer, #NoHiddenMap);',
                "    remaining = 0;",
                '    matched = $ListTitles(found, "HoMM3_Inferno");',
                "    remaining = remaining + $ListSize(matched);",
                '    matched = $ListTitles(found, "HoMM3_Necropolis");',
                "    remaining = remaining + $ListSize(matched);",
                '    matched = $ListTitles(found, "HoMM3_Dungeon");',
                "    remaining = remaining + $ListSize(matched);",
                '    matched = $ListTitles(found, "HoMM3_Stronghold");',
                "    remaining = remaining + $ListSize(matched);",
                '    matched = $ListTitles(found, "HoMM3_Fortress");',
                "    remaining = remaining + $ListSize(matched);",
                "",
                "    if (remaining == 0)",
                "    begin",
                '      AIRootAgent\'s "BladeQuestStage" = 1;',
                "      tries = 0;",
                "      boss = $NullAgent();",
                "      while ((tries < 25) && ($IsValidGamePiece(boss) == False)) do",
                "      begin",
                "        spot = $RandomCoord(palace, 900, 1700);",
                '        boss = $SpawnUnit(palace, "HoMM3_Xeron_Boss", spot, #Monster_Player, "override");',
                "        tries = tries + 1;",
                "      end",
                "      if ($IsValidGamePiece(boss) == False)",
                "      begin",
                "        tries = 0;",
                "        while ((tries < 25) && ($IsValidGamePiece(boss) == False)) do",
                "        begin",
                "          spot = $RandomCoord(palace, 450, 900);",
                '          boss = $SpawnUnit(palace, "HoMM3_Xeron_Boss", spot, #Monster_Player, "override");',
                "          tries = tries + 1;",
                "        end",
                "      end",
                "      if ($IsValidGamePiece(boss))",
                "      begin",
                '        $CreateNewInventoryItem("HoMM3_Armageddons_Blade", boss);',
                "        $RevealArea(palace, $LocationOf(boss), 350);",
                '        $MiniMapAnimation(boss, "event_beacon");',
                '        escort = $SpawnUnit(palace, "HoMM3_Demoniac", $RandomEdgeCoord(#North), #Monster_Player, "override");',
                '        if ($IsValidGamePiece(escort)) $MiniMapAnimation(escort, "event_beacon");',
                '        escort = $SpawnUnit(palace, "HoMM3_Demoniac", $RandomEdgeCoord(#North), #Monster_Player, "override");',
                '        escort = $SpawnUnit(palace, "HoMM3_Heretic", $RandomEdgeCoord(#North), #Monster_Player, "override");',
                '        escort = $SpawnUnit(palace, "HoMM3_Demoniac", $RandomEdgeCoord(#South), #Monster_Player, "override");',
                '        if ($IsValidGamePiece(escort)) $MiniMapAnimation(escort, "event_beacon");',
                '        escort = $SpawnUnit(palace, "HoMM3_Heretic", $RandomEdgeCoord(#South), #Monster_Player, "override");',
                '        escort = $SpawnUnit(palace, "HoMM3_Heretic", $RandomEdgeCoord(#South), #Monster_Player, "override");',
                '        escort = $SpawnUnit(palace, "HoMM3_Demoniac", $RandomEdgeCoord(#East), #Monster_Player, "override");',
                '        if ($IsValidGamePiece(escort)) $MiniMapAnimation(escort, "event_beacon");',
                '        escort = $SpawnUnit(palace, "HoMM3_Demoniac", $RandomEdgeCoord(#East), #Monster_Player, "override");',
                '        escort = $SpawnUnit(palace, "HoMM3_Heretic", $RandomEdgeCoord(#East), #Monster_Player, "override");',
                '        escort = $SpawnUnit(palace, "HoMM3_Demoniac", $RandomEdgeCoord(#West), #Monster_Player, "override");',
                '        if ($IsValidGamePiece(escort)) $MiniMapAnimation(escort, "event_beacon");',
                '        escort = $SpawnUnit(palace, "HoMM3_Heretic", $RandomEdgeCoord(#West), #Monster_Player, "override");',
                '        escort = $SpawnUnit(palace, "HoMM3_Heretic", $RandomEdgeCoord(#West), #Monster_Player, "override");',
                "      end",
                "    end",
                "  end",
                "  else if (stage == 1)",
                "  begin",
                "    winner = $NullAgent();",
                '    $ListObjects(palace, "hero", -1, heroes, #NoHiddenMap, #MyPlayer);',
                "    foreach hero in heroes do",
                "    begin",
                "      if (($IsValidGamePiece(winner) == False) && ($IsDead(hero) == False))",
                "      begin",
                '        if ($AgentHasInventoryItem("HoMM3_Armageddons_Blade", hero))',
                "          winner = hero;",
                "      end",
                "    end",
                "    if ($IsValidGamePiece(winner))",
                "    begin",
                '      AIRootAgent\'s "BladeQuestStage" = 2;',
                '      $KillThread(AIRootAgent\'s "VictoryCondition");',
                "      $DeclareVictory(palace, $LocationOf(winner));",
                "    end",
                "    else",
                "    begin",
                '      $ListObjects(palace, "monster", -1, bosses, #NoHiddenMap, #CheckTitles, "HoMM3_Xeron_Boss");',
                "      if ($ListSize(bosses) == 0)",
                "      begin",
                '        bladeObj = $FindInventoryItem("HoMM3_Armageddons_Blade");',
                "        if ($IsValidGamePiece(bladeObj))",
                "        begin",
                "          $RevealArea(palace, $LocationOf(bladeObj), 250);",
                '          $MiniMapAnimation(bladeObj, "event_beacon");',
                "        end",
                "        else",
                "        begin",
                '          $SpawnUnit(palace, "HoMM3_Armageddons_Blade", "override", $Concatenate($MakeInventoryAttribute("HoMM3_Armageddons_Blade"), 0));',
                "        end",
                "      end",
                "    end",
                "  end",
                "end",
            ]
        )

        return cls(
            quest_guid="{B1ADE001-0001-4000-8000-000000000001}",
            quest_name="HOMM3_ARM_BLADE",
            file_prefix="HoMM3BladeQuest",
            display_name="HoMM3 Quest: The Blade of Armageddon",
            difficulty="Hard",
            short_description=(
                "Shatter all five hostile faction strongholds, slay Xeron, and claim Armageddon's Blade."
            ),
            long_description=(
                "Xeron of Eeofol seeks to forge Armageddon's Blade behind the seal of five hostile "
                "Antagarich strongholds![newline][newline]"
                "Act I: Build your Castle, Rampart, Tower, and Conflux embassies and destroy Inferno, "
                "Necropolis, Dungeon, Stronghold, and Fortress.[newline]"
                "Act II: Breaking all five seals draws out Xeron, Keeper of the Blade, bearing the relic.[newline]"
                "Act III: Slay Xeron and have one of your heroes pick up Armageddon's Blade to claim victory!"
            ),
            win_message="Victory! Armageddon's Blade has been recovered and Ardania is saved!",
            loss_message="Your Palace has fallen and Xeron claims Ardania.",
            template_q="QuestsMX/Legendary_Heroes.q",
            buildings=buildings,
            units=units,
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
                    placement_mode="building",
                    placement_target="HoMM3_Inferno",
                ),
                ItemSpec(
                    id="BI03",
                    name="HoMM3_Shield_Of_Dwarven_Lords",
                    display_name="Shield of the Dwarven Lords",
                    image_id="HC43",
                    art_mode="homm3_artifact",
                    artifact_index=13,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVA0013.def",
                        scale=1.0,
                        fill_selection_holes=False,
                    ),
                    can_drop_item=2,
                    help_text="Shield of the Dwarven Lords[newline]A Heroes III artifact. Parry +15, Max HP +40.",
                    bonuses=[ItemBonus("Parry", 15), ItemBonus("Max HP", 40)],
                    placement_mode="building",
                    placement_target="HoMM3_Necropolis",
                ),
                ItemSpec(
                    id="BI04",
                    name="HoMM3_Ogres_Club_Of_Havoc",
                    display_name="Ogre's Club of Havoc",
                    image_id="HC44",
                    art_mode="homm3_artifact",
                    artifact_index=10,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVA0010.def",
                        scale=1.0,
                        fill_selection_holes=False,
                    ),
                    can_drop_item=2,
                    help_text="Ogre's Club of Havoc[newline]A Heroes III artifact. Melee attack +16, Strength +5.",
                    bonuses=[ItemBonus("Melee (HtoH)", 16), ItemBonus("Strength", 5)],
                    placement_mode="building",
                    placement_target="HoMM3_Stronghold",
                ),
                ItemSpec(
                    id="BI05",
                    name="HoMM3_Bow_Of_Elven_Cherrywood",
                    display_name="Bow of Elven Cherrywood",
                    image_id="HC45",
                    art_mode="homm3_artifact",
                    artifact_index=60,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVA0060.def",
                        scale=1.0,
                        fill_selection_holes=False,
                    ),
                    can_drop_item=2,
                    help_text="Bow of Elven Cherrywood[newline]A Heroes III artifact. Ranged attack +15, Dodge +10.",
                    bonuses=[ItemBonus("Ranged", 15), ItemBonus("Dodge", 10)],
                    placement_mode="building",
                    placement_target="HoMM3_Fortress",
                ),
                ItemSpec(
                    id="BI06",
                    name="HoMM3_Armageddons_Blade",
                    display_name="Armageddon's Blade",
                    image_id="HC46",
                    art_mode="homm3_artifact",
                    artifact_index=128,
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="AVA0129.def",
                        scale=1.0,
                        fill_selection_holes=False,
                    ),
                    can_drop_item=2,
                    help_text="Armageddon's Blade[newline]The legendary relic guarded by Xeron. Melee +25, Strength +10, Magic Resistance +15.",
                    bonuses=[
                        ItemBonus("Melee (HtoH)", 25),
                        ItemBonus("Strength", 10),
                        ItemBonus("Magic Resistance", 15),
                    ],
                    placement_mode="unit",
                    placement_target="HoMM3_Xeron_Boss",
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
                ),
                EffectSpec(
                    id="HE01",
                    name="HoMM3_Lightning_Effector",
                    display_name="Lightning Bolt",
                    kind="overlay",
                    delivery_mode="additive",
                    template_effect_id="WRC1",
                    image_id="HC51",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="C03SPA0.def",
                        scale=1.0,
                        offset_x=0,
                        offset_y=0,
                        fill_selection_holes=False,
                    ),
                    anchor_mode="bolt",
                    attachment_point_id=0,
                    stack_priority=0,
                    default_sound="0",
                ),
                EffectSpec(
                    id="HE02",
                    name="HoMM3_Bless_Effector",
                    display_name="Bless",
                    kind="overlay",
                    delivery_mode="additive",
                    template_effect_id="HRB1",
                    image_id="HC52",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="C01SPW.DEF",
                        scale=0.80,
                        offset_x=0,
                        offset_y=0,
                        fill_selection_holes=False,
                    ),
                    anchor_mode="foot",
                    attachment_point_id=0,
                    stack_priority=0,
                    default_sound="0",
                ),
                EffectSpec(
                    id="HE03",
                    name="HoMM3_Cure_Effector",
                    display_name="Cure",
                    kind="overlay",
                    delivery_mode="additive",
                    template_effect_id="HRB1",
                    image_id="HC53",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="C03SPW0.def",
                        scale=0.75,
                        offset_x=0,
                        offset_y=10,
                        fill_selection_holes=False,
                    ),
                    anchor_mode="center",
                    attachment_point_id=0,
                    stack_priority=0,
                    default_sound="0",
                ),
                EffectSpec(
                    id="HE04",
                    name="HoMM3_Fireball_Effector",
                    display_name="Fireball",
                    kind="overlay",
                    delivery_mode="additive",
                    template_effect_id="WRC1",
                    image_id="HC54",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="C07SPF0.def",
                        scale=0.75,
                        offset_x=0,
                        offset_y=10,
                        fill_selection_holes=False,
                    ),
                    anchor_mode="center",
                    attachment_point_id=0,
                    stack_priority=0,
                    default_sound="0",
                ),
                EffectSpec(
                    id="HE05",
                    name="HoMM3_Frost_Ring_Effector",
                    display_name="Frost Ring",
                    kind="overlay",
                    delivery_mode="additive",
                    template_effect_id="WRC1",
                    image_id="HC55",
                    art=ArtSourceSpec(
                        kind="homm3_def",
                        archive="H3sprite.lod",
                        entry="C06SPW0.def",
                        scale=0.70,
                        offset_x=0,
                        offset_y=10,
                        fill_selection_holes=False,
                    ),
                    anchor_mode="center",
                    attachment_point_id=0,
                    stack_priority=0,
                    default_sound="0",
                ),
            ],
            spells=[
                SpellSpec(
                    id="HS00",
                    name="HoMM3_Death_Ripple",
                    display_name="Death Ripple",
                    kind="action",
                    spell_type="Attack",
                    effect_mode="aoe_damage",
                    power=18,
                    aoe_radius=180,
                    timeout_duration_ms=16000,
                    character_level=0,
                    spell_rank=1,
                    sound="Energy_Blast",
                    overlay_name="HoMM3_Death_Ripple_Effector",
                ),
                SpellSpec(
                    id="HS01",
                    name="HoMM3_Lightning_Bolt",
                    display_name="Lightning Bolt",
                    kind="action",
                    spell_type="Attack",
                    effect_mode="direct_damage",
                    power=35,
                    aoe_radius=0,
                    timeout_duration_ms=7000,
                    character_level=0,
                    spell_rank=1,
                    sound="Elect_Fury",
                    overlay_name="HoMM3_Lightning_Effector",
                ),
                SpellSpec(
                    id="HS02",
                    name="HoMM3_Bless",
                    display_name="Bless",
                    kind="action",
                    spell_type="CombatUtility",
                    effect_mode="buff",
                    buff_stat="Melee (HtoH)",
                    power=15,
                    effector_duration_ms=25000,
                    timeout_duration_ms=25000,
                    character_level=0,
                    spell_rank=1,
                    sound="Shield_of_Light",
                    overlay_name="HoMM3_Bless_Effector",
                ),
                SpellSpec(
                    id="HS03",
                    name="HoMM3_Cure",
                    display_name="Cure",
                    kind="action",
                    spell_type="CombatUtility",
                    effect_mode="heal",
                    power=40,
                    timeout_duration_ms=14000,
                    character_level=0,
                    spell_rank=1,
                    sound="Healing",
                    overlay_name="HoMM3_Cure_Effector",
                ),
                SpellSpec(
                    id="HS04",
                    name="HoMM3_Fireball",
                    display_name="Fireball",
                    kind="action",
                    spell_type="Attack",
                    effect_mode="aoe_damage",
                    power=28,
                    aoe_radius=130,
                    timeout_duration_ms=14000,
                    character_level=0,
                    spell_rank=1,
                    sound="Fire_Blast",
                    overlay_name="HoMM3_Fireball_Effector",
                ),
                SpellSpec(
                    id="HS05",
                    name="HoMM3_Frost_Ring",
                    display_name="Frost Ring",
                    kind="action",
                    spell_type="Attack",
                    effect_mode="aoe_damage",
                    power=22,
                    aoe_radius=150,
                    timeout_duration_ms=15000,
                    character_level=0,
                    spell_rank=1,
                    sound="Energy_Blast",
                    overlay_name="HoMM3_Frost_Ring_Effector",
                ),
            ],
            quest_logic=QuestLogicSpec(
                intro_chat_message=(
                    "Five hostile faction strongholds guard the seal to Xeron and Armageddon's Blade! "
                    "Destroy all five strongholds to summon Xeron, then defeat him and claim the blade."
                ),
                waves=[
                    WaveEventSpec(
                        name="Inferno_Vanguard",
                        delay_ms=120000,
                        repeat_interval_ms=210000,
                        unit_name="HoMM3_Demoniac",
                        count=2,
                        min_dist=1050,
                        max_dist=1900,
                        minimap_beacon=True,
                        chat_message="Xeron's Inferno vanguard rides toward your kingdom!",
                    ),
                    WaveEventSpec(
                        name="Necropolis_March",
                        delay_ms=240000,
                        repeat_interval_ms=270000,
                        unit_name="HoMM3_Death_Knight",
                        count=2,
                        min_dist=1050,
                        max_dist=1900,
                        minimap_beacon=True,
                        chat_message="Death Knights march out of the Necropolis!",
                    ),
                ],
                objectives=[],
                raw_gpl_init="\n".join(
                    [
                        '$AddAttribute(AIRootAgent, "BladeQuestStage", "integer", 0);',
                        'AIRootAgent\'s "VictoryCondition" = $HoMM3Blade_StageCheck;',
                        '$NewThread(AIRootAgent\'s "VictoryCondition", 4000);',
                    ]
                ),
                raw_gpl_extra=stage_script,
            ),
        )
