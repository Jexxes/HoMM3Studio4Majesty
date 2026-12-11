"""End-to-end Milestone 2 tests: Project JSON round-trip, art conversion, XML/GPL generation,
real `SDK\\Gplbcc.exe` compilation, `.q` patching, and `.cam` verification.
"""

import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import pytest

from homm3studio4majesty.art.converters import ArchivePool, convert_effect_to_bundle, homm3_artifact_map_def
from homm3studio4majesty.art.exporters import export_layered_psd
from homm3studio4majesty.art.sprite_model import (
    AnimationDir,
    AnimationSet,
    SpriteFrame,
    UnifiedSprite,
    load_from_cam,
)
from homm3studio4majesty.builder.packager import ArtLeakError, package_public_release
from homm3studio4majesty.builder.quest_builder import build_quest_pack
from homm3studio4majesty.config import StudioConfig
from homm3studio4majesty.formats.cam import CamArchive
from homm3studio4majesty.formats.q_template import read_q_entry_name
from homm3studio4majesty.model.assets import (
    ArtSourceSpec,
    BuildingSpec,
    EffectSpec,
    ItemBonus,
    ItemSpec,
    SpellSpec,
    UnitSpec,
)
from homm3studio4majesty.model.project import QuestProject
from homm3studio4majesty.model.quest import (
    BuildingRestrictionSpec,
    QuestLogicSpec,
    QuestObjectiveSpec,
    WaveEventSpec,
)
from homm3studio4majesty.model.validator import validate_project

CFG = StudioConfig.load()


def _make_test_psd(tmp_path: Path, name: str, w: int = 80, h: int = 72) -> Path:
    pic = np.zeros((h, w, 4), dtype=np.uint8)
    pic[10 : h - 10, 12 : w - 12] = (170, 95, 50, 255)
    pic[20 : h - 20, 24 : w - 24] = (60, 130, 210, 255)
    shad = np.zeros((h, w), dtype=np.uint8)
    shad[h - 12 : h - 4, 16 : w - 16] = 128
    spr = UnifiedSprite(
        name=name,
        source_kind="imported",
        sets=[
            AnimationSet(
                208,
                "Inactive",
                100,
                [AnimationDir(0, "Dir0", [SpriteFrame(pic, shad, w // 2, h - 8)])],
            )
        ],
    )
    return export_layered_psd(spr, tmp_path)


def test_homm3_artifact_map_def_offset() -> None:
    assert homm3_artifact_map_def(7) == "AVA0007.def"
    assert homm3_artifact_map_def(127) == "AVA0127.def"
    assert homm3_artifact_map_def(128) == "AVA0129.def"
    assert homm3_artifact_map_def(135) == "AVA0136.def"


def test_project_json_roundtrip(tmp_path: Path) -> None:
    sample = QuestProject.create_starter_sample()
    p = sample.save(tmp_path / "sample.project.json")
    loaded = QuestProject.load(p)
    assert loaded.quest_name == sample.quest_name
    assert len(loaded.buildings) == len(sample.buildings)
    assert len(loaded.units) == len(sample.units)
    assert len(loaded.items) == len(sample.items)
    assert len(loaded.effects) == len(sample.effects)
    assert len(loaded.spells) == len(sample.spells)
    assert loaded.buildings[0].art.entry == "AVCDUNG0.def"
    assert any(b.kind == "guild" and b.guild_recruit_mode == "embassy_auto" for b in loaded.buildings)
    assert any(u.kind == "hero" and u.hero_decision_tree == "warrior_tree" for u in loaded.units)
    assert loaded.items[0].bonuses[0].stat == "Melee (HtoH)"
    assert loaded.items[0].bonuses[0].amount == 10
    assert loaded.effects[0].name == "HoMM3_Death_Ripple_Effector"
    assert loaded.spells[0].name == "HoMM3_Death_Ripple"

    # Backwards-compatibility: dict missing M4 fields loads cleanly with empty lists
    raw = loaded.to_dict()
    raw.pop("effects", None)
    raw.pop("spells", None)
    legacy = QuestProject.from_dict(raw)
    assert legacy.effects == []
    assert legacy.spells == []


@pytest.mark.skipif(not CFG.gplbcc_path.exists(), reason="SDK Gplbcc.exe not found")
def test_end_to_end_quest_pack_build_and_gplbcc_compile(tmp_path: Path) -> None:
    bldg_psd = _make_test_psd(tmp_path, "CustomDungeon", 96, 80)
    unit_psd = _make_test_psd(tmp_path, "CustomBoss", 48, 48)
    item_psd = _make_test_psd(tmp_path, "CustomRelic", 32, 32)

    proj = QuestProject(
        quest_name="HOMM3_M3_TEST",
        file_prefix="HoMM3M3Test",
        display_name="M3 End-to-End Test Quest",
        template_q="QuestsMX/Legendary_Heroes.q",
        buildings=[
            BuildingSpec(
                id="BH01",
                name="Test_Dungeon",
                display_name="Test Dungeon",
                kind="lair",
                template_building_id="BBB3",
                image_id="HC00",
                art=ArtSourceSpec(kind="imported_psd", archive=str(bldg_psd), entry=""),
                spawn_types=["Test_Raider", "Minotaur"],
                special_spawn_type="Minotaur",
                place_count=1,
            ),
            BuildingSpec(
                id="BG01",
                name="Test_Embassy",
                display_name="Test Embassy",
                kind="guild",
                delivery_mode="additive",
                guild_recruit_mode="embassy_auto",
                auto_recruit_interval_ms=25000,
                template_building_id="ABV1",
                image_id="HC01",
                art=ArtSourceSpec(kind="imported_psd", archive=str(bldg_psd), entry=""),
                cost=600,
                max_hp=500,
                produces=["Test_Hero"],
                max_guild_members=3,
                place_count=1,
            ),
        ],
        units=[
            UnitSpec(
                id="BK00",
                name="Test_Raider",
                display_name="Test Raider",
                kind="monster",
                image_id="HC10",
                art=ArtSourceSpec(kind="imported_psd", archive=str(unit_psd), entry="", scale=1.0),
                place_count=0,
            ),
            UnitSpec(
                id="BK01",
                name="Test_Boss",
                display_name="Test Boss",
                kind="boss",
                image_id="HC11",
                art=ArtSourceSpec(kind="imported_psd", archive=str(unit_psd), entry="", scale=1.0),
                resist_critical=True,
                reveal_on_birth=True,
                minimap_beacon=True,
                victory_on_death=True,
                place_count=1,
            ),
            UnitSpec(
                id="BH10",
                name="Test_Hero",
                display_name="Test Hero",
                kind="hero",
                template_unit_id="AVL1",
                image_id="HC12",
                art=ArtSourceSpec(kind="imported_psd", archive=str(unit_psd), entry="", scale=1.0),
                cost=450,
                max_hp=24,
                primary_stat="Strength",
                hero_decision_tree="warrior_tree",
                allowed_weapon="Longsword",
                allowed_armor="Plate",
                place_count=0,
            ),
        ],
        items=[
            ItemSpec(
                id="BI00",
                name="HoMM3_Centaurs_Axe",
                display_name="Centaur's Axe",
                image_id="HC40",
                art_mode="custom",
                art=ArtSourceSpec(kind="imported_psd", archive=str(item_psd), entry="", scale=1.0),
                can_drop_item=2,
                bonuses=[ItemBonus("Melee (HtoH)", 10), ItemBonus("Speed", 150)],
                placement_mode="building",
                placement_target="Test_Dungeon",
            ),
            ItemSpec(
                id="BI01",
                name="Test_Palace_Ring",
                display_name="Ring of Vitality",
                image_id="HC41",
                art_mode="custom",
                art=ArtSourceSpec(kind="imported_psd", archive=str(item_psd), entry="", scale=1.0),
                can_drop_item=2,
                bonuses=[ItemBonus("Max HP", 50)],
                placement_mode="palace",
            ),
        ],
    )

    out_dir = tmp_path / "build_out"
    res = build_quest_pack(proj, CFG, out_dir=out_dir)
    assert res.success, "\n".join(res.log)

    # 1. Verify .bcd compiled by Gplbcc.exe
    bcd = out_dir / "Data" / "HoMM3M3Test.bcd"
    assert bcd.exists() and bcd.stat().st_size > 100

    # 2. Verify .q template entry name patched cleanly
    q_file = out_dir / "Quests" / "HoMM3M3Test.q"
    assert read_q_entry_name(q_file) == "HOMM3_M3_TEST"

    # 3. Verify all XML files parse cleanly & follow SDK rules
    mq_root = ET.fromstring((out_dir / "HoMM3M3Test.mqxml").read_text(encoding="utf-8"))
    assert mq_root.find(".//Dataset").attrib["base"] == "MajestyExpansion"
    assert mq_root.findtext(".//Load/Strings") == "Data/HoMM3M3Test_Text.xml"
    assert mq_root.findtext(".//Load/CAM") == "Data/HoMM3M3Test_maindata.cam"
    desc_paths = [el.text for el in mq_root.findall(".//Load/Descriptions")]
    assert "Data/HoMM3M3Test_Items.xml" in desc_paths

    txt_root = ET.fromstring((out_dir / "Data" / "HoMM3M3Test_Text.xml").read_text(encoding="utf-8"))
    ids = [el.attrib["id"] for el in txt_root.findall(".//Text")]
    assert len(ids) == len(set(ids))  # strictly unique
    assert "IDTXT_QUEST_WIN_MESSAGE" in ids
    assert "IDTXT_QUEST_LOSS_MESSAGE" in ids

    ET.fromstring((out_dir / "Data" / "HoMM3M3Test_Buildings.xml").read_text(encoding="utf-8"))
    chars_xml = (out_dir / "Data" / "HoMM3M3Test_Characters.xml").read_text(encoding="utf-8")
    ET.fromstring(chars_xml)
    assert '<Menu value="6"/>' in chars_xml
    assert "<PrimaryStat" in chars_xml

    items_xml = (out_dir / "Data" / "HoMM3M3Test_Items.xml").read_text(encoding="utf-8")
    ET.fromstring(items_xml)
    assert 'ID="HoMM3_Centaurs_Axe" Name="HoMM3_Centaurs_Axe"' in items_xml
    assert '<Flags value="IsInventoryItem"/>' in items_xml
    assert '<Attribute ID="HoMM3_Centaurs_Axe" Value="0"/>' in items_xml

    # 4. Verify compiled .cam archive
    cam = CamArchive(out_dir / "Data" / "HoMM3M3Test_maindata.cam")
    assert cam.numbered_flags["TILE"] == 1
    assert cam.numbered_flags["SPLT"] == 1
    for img_id in ("HC00", "HC01", "HC10", "HC11", "HC12", "HC40", "HC41"):
        spr = load_from_cam(cam, img_id)
        assert spr.first_frame() is not None
    # Unit HC12 (Hero) must inherit AVL1 sets including 300, 400, 1000, 1001, 1002
    hero_spr = load_from_cam(cam, "HC12")
    walk = next(s for s in hero_spr.sets if s.set_id == 1)
    assert len(walk.directions) == 8
    assert {s.set_id for s in hero_spr.sets} >= {1, 8, 16, 64, 96, 128, 224, 300, 400, 1000, 1001, 1002}
    # Boss HC11 must inherit BVP1 sets including 400, 1000, 1002 plus synthesized Cast set 128
    boss_spr = load_from_cam(cam, "HC11")
    assert {s.set_id for s in boss_spr.sets} >= {1, 8, 16, 64, 96, 128, 224, 400, 1000, 1002}
    # Item HC40 must have set 208 (map), 300 (sparkle), and 1000 (icon)
    item_spr = load_from_cam(cam, "HC40")
    assert {s.set_id for s in item_spr.sets} >= {208, 300, 1000}


@pytest.mark.skipif(
    not (CFG.gplbcc_path.exists() and Path(CFG.homm3_data_dir, "H3sprite.lod").exists()),
    reason="SDK Gplbcc.exe or HoMM3 H3sprite.lod not found",
)
def test_starter_sample_homm3_build(tmp_path: Path) -> None:
    sample = QuestProject.create_starter_sample()
    res = build_quest_pack(sample, CFG, out_dir=tmp_path / "sample_out")
    assert res.success, "\n".join(res.log)
    cam = CamArchive(tmp_path / "sample_out" / "Data" / "HoMM3Sample_maindata.cam")
    for img_id in ("HC00", "HC02", "HC10", "HC11", "HC12", "HC13", "HC40", "HC41", "HC42", "HC43", "HC50"):
        assert load_from_cam(cam, img_id).first_frame() is not None
    actions_txt = (tmp_path / "sample_out" / "Data" / "HoMM3Sample_Actions.xml").read_text(encoding="utf-8")
    assert "<CharacterLevel" not in actions_txt
    boss_spr = load_from_cam(cam, "HC11")
    assert 128 in {s.set_id for s in boss_spr.sets}


@pytest.mark.skipif(not CFG.gplbcc_path.exists(), reason="SDK Gplbcc.exe not found")
def test_m4_spells_effects_build_and_gplbcc_compile(tmp_path: Path) -> None:
    unit_psd = _make_test_psd(tmp_path, "SpellCaster", 48, 48)
    eff_psd = _make_test_psd(tmp_path, "SpellBurst", 64, 64)

    proj = QuestProject(
        quest_name="HOMM3_M4_TEST",
        file_prefix="HoMM3M4Test",
        display_name="M4 Spells & Effects Test",
        template_q="QuestsMX/Legendary_Heroes.q",
        units=[
            UnitSpec(
                id="BK01",
                name="Test_Warlock",
                display_name="Test Warlock",
                kind="boss",
                image_id="HC11",
                art=ArtSourceSpec(kind="imported_psd", archive=str(unit_psd), entry="", scale=1.0),
                allowed_spells=["Test_AoE", "Test_Bolt"],
                victory_on_death=True,
                place_count=1,
            ),
            UnitSpec(
                id="BH10",
                name="Test_Mage",
                display_name="Test Mage",
                kind="hero",
                template_unit_id="AVL1",
                image_id="HC12",
                art=ArtSourceSpec(kind="imported_psd", archive=str(unit_psd), entry="", scale=1.0),
                allowed_spells=["Test_Heal", "Test_Buff", "Test_Summon"],
                place_count=1,
            ),
        ],
        effects=[
            EffectSpec(
                id="HE00",
                name="Test_Burst_Overlay",
                display_name="Test Burst",
                kind="overlay",
                template_effect_id="HRB1",
                image_id="HC50",
                art=ArtSourceSpec(kind="imported_psd", archive=str(eff_psd), entry="", scale=1.0),
                anchor_mode="center",
            ),
            EffectSpec(
                id="HE01",
                name="Test_Bolt_Projectile",
                display_name="Test Bolt Missile",
                kind="projectile",
                template_effect_id="WPa2",
                image_id="HC51",
                art=ArtSourceSpec(kind="imported_psd", archive=str(eff_psd), entry="", scale=1.0),
                anchor_mode="center",
            ),
            EffectSpec(
                id="HE02",
                name="Test_Buff_Overlay",
                display_name="Test Buff Icon",
                kind="overlay",
                template_effect_id="HRB1",
                image_id="HC52",
                art=ArtSourceSpec(kind="imported_psd", archive=str(eff_psd), entry="", scale=1.0),
                anchor_mode="foot",
            ),
        ],
        spells=[
            SpellSpec(
                id="HS00",
                name="Test_AoE",
                display_name="Death Ripple",
                kind="action",
                effect_mode="aoe_damage",
                power=20,
                aoe_radius=160,
                overlay_name="Test_Burst_Overlay",
            ),
            SpellSpec(
                id="HS01",
                name="Test_Bolt",
                display_name="Arcane Bolt",
                kind="action",
                effect_mode="direct_damage",
                power=25,
                projectile_name="Test_Bolt_Projectile",
                overlay_name="Test_Burst_Overlay",
            ),
            SpellSpec(
                id="HS02",
                name="Test_Heal",
                display_name="Cure",
                kind="action",
                spell_type="CombatUtility",
                effect_mode="heal",
                power=30,
                overlay_name="Test_Burst_Overlay",
            ),
            SpellSpec(
                id="HS03",
                name="Test_Buff",
                display_name="Shield of Air",
                kind="action",
                spell_type="CombatUtility",
                effect_mode="buff",
                buff_stat="Armor",
                power=5,
                effector_duration_ms=15000,
                overlay_name="Test_Buff_Overlay",
            ),
            SpellSpec(
                id="HS04",
                name="Test_Summon",
                display_name="Summon Minotaurs",
                kind="action",
                effect_mode="summon",
                summon_unit="Minotaur",
                summon_count=2,
                overlay_name="Test_Burst_Overlay",
            ),
            SpellSpec(
                id="HS05",
                name="Test_Sov_Strike",
                display_name="Sovereign Thunder",
                kind="sovereign_override",
                sovereign_slot="Lightning_Bolt",
                effect_mode="aoe_damage",
                power=40,
                aoe_radius=120,
                overlay_name="Test_Burst_Overlay",
            ),
        ],
    )

    out_dir = tmp_path / "m4_out"
    res = build_quest_pack(proj, CFG, out_dir=out_dir)
    assert res.success, "\n".join(res.log)
    assert (out_dir / "Data" / "HoMM3M4Test.bcd").exists()

    mq_root = ET.fromstring((out_dir / "HoMM3M4Test.mqxml").read_text(encoding="utf-8"))
    desc_paths = [el.text for el in mq_root.findall(".//Load/Descriptions")]
    for suffix in ("Overlays.xml", "Projectiles.xml", "Actions.xml"):
        assert f"Data/HoMM3M4Test_{suffix}" in desc_paths
        xml_txt = (out_dir / "Data" / f"HoMM3M4Test_{suffix}").read_text(encoding="utf-8")
        root = ET.fromstring(xml_txt)
        assert root.tag == "Majesty"
        assert all(child.tag == "Description" for child in root)

    ov_txt = (out_dir / "Data" / "HoMM3M4Test_Overlays.xml").read_text(encoding="utf-8")
    assert 'GPLFunction="Test_Buff_End"' in ov_txt
    pr_txt = (out_dir / "Data" / "HoMM3M4Test_Projectiles.xml").read_text(encoding="utf-8")
    assert 'GPLFunction="Test_Bolt_Hit"' in pr_txt
    ac_txt = (out_dir / "Data" / "HoMM3M4Test_Actions.xml").read_text(encoding="utf-8")
    assert '<Projectile value="Test_Bolt_Projectile"/>' in ac_txt
    dat_txt = (out_dir / "GPL" / "HoMM3M4Test_Data.dat").read_text(encoding="utf-8")
    assert "(attacktype" in dat_txt
    gpl_txt = (out_dir / "GPL" / "HoMM3M4Test.gpl").read_text(encoding="utf-8")
    assert "$GetUnitPlayerNumber(thisAgent)" in gpl_txt

    cam = CamArchive(out_dir / "Data" / "HoMM3M4Test_maindata.cam")
    for img_id in ("HC11", "HC12", "HC50", "HC51", "HC52"):
        assert load_from_cam(cam, img_id).first_frame() is not None


@pytest.mark.skipif(
    not Path(CFG.homm3_data_dir, "H3sprite.lod").exists(),
    reason="HoMM3 H3sprite.lod not found",
)
def test_homm3_effect_converter_center_and_bolt() -> None:
    from homm3studio4majesty.formats.cam import build_cam_bytes
    from homm3studio4majesty.formats.imag import merge_bundles

    pool = ArchivePool(CFG)
    try:
        ripple = EffectSpec(
            id="HE00",
            name="Test_Ripple",
            kind="overlay",
            template_effect_id="HRB1",
            image_id="HC50",
            art=ArtSourceSpec(kind="homm3_def", archive="H3sprite.lod", entry="C04SPE0.def", scale=0.6),
            anchor_mode="center",
        )
        bolt = EffectSpec(
            id="WRC1",
            name="lightening_bolt_effector",
            kind="overlay",
            delivery_mode="slot_override",
            template_effect_id="WRC1",
            image_id="HM10",
            art=ArtSourceSpec(kind="homm3_def", archive="H3sprite.lod", entry="C03SPA0.def", scale=1.0),
            anchor_mode="bolt",
        )
        sparks = EffectSpec(
            id="WRC2",
            name="lightening_bolt_effector2",
            kind="overlay",
            delivery_mode="slot_override",
            template_effect_id="WRC2",
            image_id="HM11",
            art=ArtSourceSpec(kind="homm3_def", archive="H3sprite.lod", entry="C03SPA1.def", scale=1.0),
            anchor_mode="center",
        )
        for spec in (ripple, bolt, sparks):
            bundle = convert_effect_to_bundle(spec, pool)
            cam = CamArchive(build_cam_bytes(merge_bundles([bundle])))
            spr = load_from_cam(cam, spec.image_id)
            assert spr.first_frame() is not None
        assert len(convert_effect_to_bundle(bolt, pool)["pals"]) == 3
    finally:
        pool.close()


def test_m5_quest_logic_roundtrip_and_validation(tmp_path: Path) -> None:
    ql = QuestLogicSpec(
        restrictions=[
            BuildingRestrictionSpec(unit_name="Fairgrounds", mode="disable"),
            BuildingRestrictionSpec(unit_name="Wizards_Guild", mode="enable"),
            BuildingRestrictionSpec(unit_name="Guardhouse", mode="limit", limit=2),
        ],
        waves=[
            WaveEventSpec(
                name="Scout_Raid",
                delay_ms=30000,
                repeat_interval_ms=0,
                unit_name="Minotaur",
                count=2,
                min_dist=800,
                max_dist=1400,
                minimap_beacon=True,
                chat_message="Scouts are approaching!",
            )
        ],
        objectives=[
            QuestObjectiveSpec(
                kind="destroy_lairs",
                target_names=["Minotaur_Lair"],
                check_interval_ms=4000,
                victory_chat_message="All lairs destroyed!",
            )
        ],
        intro_chat_message="Defend your kingdom!",
        raw_gpl_init='// custom init comment',
        raw_gpl_extra="Function Test_Helper_Noop()\ndeclare\nbegin\nend",
    )
    proj = QuestProject(quest_name="HOMM3_M5_UNIT", file_prefix="HoMM3M5Unit", quest_logic=ql)
    p = proj.save(tmp_path / "m5.project.json")
    loaded = QuestProject.load(p)
    assert len(loaded.quest_logic.restrictions) == 3
    assert loaded.quest_logic.restrictions[2].limit == 2
    assert loaded.quest_logic.waves[0].chat_message == "Scouts are approaching!"
    assert loaded.quest_logic.objectives[0].target_names == ["Minotaur_Lair"]
    assert loaded.quest_logic.intro_chat_message == "Defend your kingdom!"
    assert "Test_Helper_Noop" in loaded.quest_logic.raw_gpl_extra

    # Backwards compatibility: JSON missing quest_logic loads cleanly
    raw = loaded.to_dict()
    raw.pop("quest_logic", None)
    legacy = QuestProject.from_dict(raw)
    assert legacy.quest_logic.restrictions == []
    assert legacy.quest_logic.waves == []
    assert legacy.quest_logic.objectives == []

    # Validation catches invalid restriction mode, objective kind, and wave min_dist > max_dist
    bad_proj = QuestProject(
        quest_name="HOMM3_M5_BAD",
        file_prefix="HoMM3M5Bad",
        quest_logic=QuestLogicSpec(
            restrictions=[BuildingRestrictionSpec(unit_name="Inn", mode="ban")],
            waves=[WaveEventSpec(name="Bad_Wave", min_dist=1500, max_dist=900)],
            objectives=[QuestObjectiveSpec(kind="unknown_goal")],
        ),
    )
    msgs = [iss.message for iss in validate_project(bad_proj, CFG) if iss.severity == "error"]
    assert any("invalid mode" in m for m in msgs)
    assert any("min_dist" in m for m in msgs)
    assert any("invalid kind" in m for m in msgs)


@pytest.mark.skipif(not CFG.gplbcc_path.exists(), reason="SDK Gplbcc.exe not found")
def test_m5_quest_logic_gplbcc_compile(tmp_path: Path) -> None:
    proj = QuestProject(
        quest_name="HOMM3_M5_TEST",
        file_prefix="HoMM3M5Test",
        display_name="M5 Quest Logic Test",
        template_q="QuestsMX/Legendary_Heroes.q",
        quest_logic=QuestLogicSpec(
            restrictions=[
                BuildingRestrictionSpec(unit_name="Fairgrounds", mode="disable"),
                BuildingRestrictionSpec(unit_name="Wizards_Guild", mode="enable"),
                BuildingRestrictionSpec(unit_name="Guardhouse", mode="limit", limit=3),
            ],
            waves=[
                WaveEventSpec(
                    name="First_Raid",
                    delay_ms=30000,
                    repeat_interval_ms=0,
                    unit_name="Minotaur",
                    count=2,
                    min_dist=800,
                    max_dist=1400,
                    minimap_beacon=True,
                    chat_message="First raid arrives!",
                ),
                WaveEventSpec(
                    name="Endless_Horde",
                    delay_ms=60000,
                    repeat_interval_ms=90000,
                    unit_name="Troll",
                    count=1,
                    min_dist=1000,
                    max_dist=1600,
                    minimap_beacon=False,
                    chat_message="Another wave marches!",
                ),
            ],
            objectives=[
                QuestObjectiveSpec(
                    kind="destroy_lairs",
                    target_names=["Minotaur_Lair"],
                    check_interval_ms=5000,
                    victory_chat_message="Lairs cleared!",
                ),
                QuestObjectiveSpec(
                    kind="defeat_units",
                    target_names=[],
                    check_interval_ms=6000,
                    victory_chat_message="All monsters slain!",
                ),
                QuestObjectiveSpec(
                    kind="survive_days",
                    days=5,
                    victory_chat_message="You survived 5 days!",
                ),
                QuestObjectiveSpec(
                    kind="gold_threshold",
                    gold_amount=15000,
                    check_interval_ms=4000,
                    victory_chat_message="Treasury goal reached!",
                ),
            ],
            intro_chat_message="Welcome to the M5 test quest!",
            raw_gpl_init="// raw init snippet",
            raw_gpl_extra="Function HoMM3M5Test_CustomHelper()\ndeclare\nbegin\nend",
        ),
    )

    out_dir = tmp_path / "m5_out"
    res = build_quest_pack(proj, CFG, out_dir=out_dir, skip_art=True)
    assert res.success, "\n".join(res.log)

    bcd = out_dir / "Data" / "HoMM3M5Test.bcd"
    assert bcd.exists() and bcd.stat().st_size > 100

    txt_root = ET.fromstring((out_dir / "Data" / "HoMM3M5Test_Text.xml").read_text(encoding="utf-8"))
    ids = [el.attrib["id"] for el in txt_root.findall(".//Text")]
    assert len(ids) == len(set(ids))
    assert "IDTXT_HOMM3M5TEST_INTRO" in ids
    assert "IDTXT_HOMM3M5TEST_WAVE_1_FIRST_RAID" in ids
    assert "IDTXT_HOMM3M5TEST_WAVE_2_ENDLESS_HORDE" in ids
    assert "IDTXT_HOMM3M5TEST_OBJ_1_WIN" in ids
    assert "IDTXT_HOMM3M5TEST_OBJ_4_WIN" in ids

    gpl_txt = (out_dir / "GPL" / "HoMM3M5Test.gpl").read_text(encoding="utf-8")
    assert '$DisableUnitType("Fairgrounds")' in gpl_txt
    assert '$EnableUnitType("Wizards_Guild")' in gpl_txt
    assert '$SetBuildingLimit("Guardhouse", 3)' in gpl_txt
    assert "$LocalChatMessage(" in gpl_txt
    assert "$RunThreadOnce(" in gpl_txt
    assert "$NewThread(" in gpl_txt
    assert "$DeclareVictory(" in gpl_txt
    assert "HoMM3M5Test_CustomHelper" in gpl_txt


def test_m5_public_release_packager_and_art_leak_guard(tmp_path: Path) -> None:
    sample = QuestProject.create_starter_sample()
    orig_png = tmp_path / "my_original_banner.png"
    orig_png.write_bytes(b"\x89PNG\r\n\x1a\nfake_original_art")

    out_zip = tmp_path / "release.zip"
    packaged = package_public_release(
        sample,
        out_zip,
        original_assets=[orig_png],
    )
    assert packaged.exists()

    with zipfile.ZipFile(packaged, "r") as zf:
        names = set(zf.namelist())
        assert "projects/HoMM3Sample.project.json" in names
        assert "Install.bat" in names
        assert "pyproject.toml" in names
        assert "src/homm3studio4majesty/__init__.py" in names
        assert "original_assets/my_original_banner.png" in names
        for n in names:
            low = n.lower()
            assert not low.endswith((".cam", ".lod", ".def", ".pak", ".bcd", ".q"))
            assert Path(low).name != "settings.local.json"

    forbidden_samples = [
        "leak.cam",
        "H3sprite.lod",
        "AVCDUNG0.def",
        "sprite.pak",
        "quest.bcd",
        "settings.local.json",
        "derived.png",
        "derived.psd",
    ]
    for idx, fname in enumerate(forbidden_samples):
        dirty_dir = tmp_path / f"dirty_{idx}"
        dirty_dir.mkdir()
        (dirty_dir / fname).write_bytes(b"leak")
        with pytest.raises(ArtLeakError):
            package_public_release(
                sample,
                tmp_path / f"blocked_{idx}.zip",
                extra_staging_dir=dirty_dir,
            )


def test_build_refuses_non_empty_unrelated_out_dir(tmp_path: Path) -> None:
    dirty_out = tmp_path / "user_docs"
    dirty_out.mkdir()
    (dirty_out / "important.txt").write_text("keep", encoding="utf-8")

    res = build_quest_pack(
        QuestProject.create_starter_sample(),
        CFG,
        out_dir=dirty_out,
        skip_art=True,
    )
    assert not res.success
    assert any("Refusing to overwrite" in line for line in res.log)
    assert (dirty_out / "important.txt").read_text(encoding="utf-8") == "keep"
