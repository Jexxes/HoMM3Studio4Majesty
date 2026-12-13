"""Official Majesty Gold HD (MX) SDK XML generators:
- `<Prefix>_Buildings.xml`
- `<Prefix>_Characters.xml`
- `<Prefix>_Text.xml` (loaded via `<Strings>`)
- `<Prefix>.mqxml`
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from ..model.assets import HERO_PRIMARY_STATS, BuildingSpec, EffectSpec, ItemSpec, SpellSpec, UnitSpec
from ..model.project import QuestProject


def _help_id(name: str) -> str:
    return f"IDTXT_{name.upper()}_HELP"


def _xml_attr(val: str) -> str:
    return escape(val, {'"': "&quot;", "'": "&apos;"})


def _building_xml_block(b: BuildingSpec, *, dialog_override: str = "") -> str:
    help_id = _help_id(b.name)
    is_lair = b.kind == "lair"
    is_guild = b.kind == "guild"

    can_use = "Monster" if is_lair else "HumanPlayer"
    menu = "2" if not is_guild else "1"
    dialog = b.dialog_id or dialog_override or ("APa5" if is_lair else ("AP47" if is_guild else "AP58"))
    sound = b.default_sound or ("Lair" if is_lair else "Warriors_Guild")

    lines = [
        f'    <Description type="Unit" subType="Building" ID="{_xml_attr(b.id)}" '
        f'Name="{_xml_attr(b.name)}" Description="{_xml_attr(b.display_name)}">',
        '      <Engine version="1">',
        '        <Info value="BlockGround"/>',
        '        <Info value="BlockFlying"/>',
        '        <Info value="ModifyTerrainTextureOnPlacement"/>',
        f'        <CanUse value="{can_use}"/>',
        f'        <Menu value="{menu}"/>',
        f'        <ImageIDBase value="{_xml_attr(b.image_id)}"/>',
        f'        <DefaultSound value="{_xml_attr(sound)}"/>',
        "      </Engine>",
        '      <Game version="1">',
        f'        <DialogID value="{_xml_attr(dialog)}"/>',
    ]

    if is_lair:
        lines.extend(
            [
                f'        <MaxHP value="{b.max_hp}"/>',
                f'        <SightRange value="{b.sight_range}"/>',
                f'        <Gold value="{b.gold_bounty}"/>',
                '        <Flags value="NotBuildable"/>',
                '        <Flags value="HasHPBar"/>',
                f'        <HelpID value="{help_id}"/>',
            ]
        )
    else:
        lines.extend(
            [
                f'        <Cost value="{b.cost}"/>',
                f'        <Multiplier value="{"1.5" if is_guild else "1.0"}"/>',
                f'        <IncomeType value="2"/>',
                f'        <IncomeAmount value="{b.income_amount}"/>',
                f'        <MaxHP value="{b.max_hp}"/>',
                f'        <SightRange value="{b.sight_range}"/>',
            ]
        )
        if b.upgrade_to:
            lines.append(f'        <UpgradeTo value="{_xml_attr(b.upgrade_to)}"/>')
        if is_guild:
            lines.append(f'        <MaxGuildMembers value="{b.max_guild_members}"/>')
            lines.append('        <Flags value="IsGuild"/>')
        lines.extend(
            [
                '        <Flags value="HasHPBar"/>',
                '        <Flags value="HasGoldToolTip"/>',
                f'        <HelpID value="{help_id}"/>',
            ]
        )
        if is_guild and b.produces:
            lines.append("        <Produces>")
            for unit_name in b.produces:
                lines.append(f'          <Unit ID="{_xml_attr(unit_name)}"/>')
            lines.append("        </Produces>")

    lines.extend(["      </Game>", "    </Description>"])
    return "\n".join(lines)


def generate_buildings_xml(
    project: QuestProject,
    guild_dialog_ids: dict[str, str] | None = None,
) -> str:
    overrides = guild_dialog_ids or {}
    blocks = [_building_xml_block(b, dialog_override=overrides.get(b.name, "")) for b in project.buildings]
    body = "\n".join(blocks)
    return f"<Majesty>\n{body}\n</Majesty>\n"


def _character_xml_block(u: UnitSpec) -> str:
    help_id = _help_id(u.name)
    is_hero = u.kind == "hero"
    is_boss = u.kind == "boss"

    can_use = "HumanPlayer" if is_hero else "Monster"
    menu = "6" if is_hero else ("4" if is_boss else "5")
    dialog = u.dialog_id or ("AP20" if is_hero else "AP97")
    sound = u.default_sound or ("Warrior" if is_hero else "Minotaur")

    lines = [
        f'    <Description type="Unit" subType="Character" ID="{_xml_attr(u.id)}" '
        f'Name="{_xml_attr(u.name)}" Description="{_xml_attr(u.display_name)}">',
        '      <Engine version="1">',
        '        <Info value="BlockGround"/>',
        f'        <CanUse value="{can_use}"/>',
        f'        <Menu value="{menu}"/>',
        f'        <ImageIDBase value="{_xml_attr(u.image_id)}"/>',
        f'        <Attachment kind="Movement" type="Walk" ID="{_xml_attr(u.movement_class)}"/>',
        f'        <DefaultSound value="{_xml_attr(sound)}"/>',
        "      </Engine>",
    ]
    lines.extend(
        [
            '      <Game version="1">',
            f'        <DialogID value="{_xml_attr(dialog)}"/>',
        ]
    )
    if is_hero:
        lines.append(f'        <Cost value="{u.cost}"/>')
    lines.extend(
        [
            f'        <Experience value="{u.experience}"/>',
            f'        <MaxHP value="{u.max_hp}"/>',
            f'        <SightRange value="{u.sight_range}"/>',
            f'        <Speed value="{u.speed}"/>',
            f'        <AttackRange min="{u.attack_min_range}" max="{u.attack_max_range}"/>',
        ]
    )
    if is_hero:
        lines.extend(
            [
                f'        <Vitality value="{u.vitality}"/>',
                f'        <Artifice value="{u.artifice}"/>',
                f'        <WillPower value="{u.willpower}"/>',
            ]
        )
    lines.extend(
        [
            f'        <Intelligence value="{u.intelligence}"/>',
            f'        <Strength value="{u.strength}"/>',
            f'        <MagicResistance value="{u.magic_resistance}"/>',
            f'        <Attack value="{u.attack}"/>',
            f'        <Parry value="{u.parry}"/>',
            f'        <Dodge value="{u.dodge}"/>',
            f'        <WeaponBasicDamage value="{u.weapon_damage}"/>',
            f'        <ArmorBasicDamage value="{u.armor_damage}"/>',
            f'        <Gold value="{u.gold_drop}"/>',
        ]
    )
    if is_hero:
        p_stat = HERO_PRIMARY_STATS.get(u.primary_stat, 3)
        lines.extend(
            [
                f'        <RecruitDelay value="{u.recruit_delay}"/>',
                f'        <PrimaryStat value="{p_stat}"/>',
                f'        <NameGenType value="{_xml_attr(u.name_gen_type)}"/>',
            ]
        )
    lines.extend(
        [
            '        <Flags value="HasHPBar"/>',
            '        <Flags value="CanHighlight"/>',
        ]
    )
    if is_hero or is_boss:
        lines.append('        <Flags value="Heals"/>')
    lines.append(f'        <HelpID value="{help_id}"/>')
    if is_hero:
        if u.allowed_weapon:
            lines.append(f'        <AllowedWeapon value="{_xml_attr(u.allowed_weapon)}"/>')
        if u.allowed_armor:
            lines.append(f'        <AllowedArmor value="{_xml_attr(u.allowed_armor)}"/>')

    if u.allowed_spells:
        lines.append("        <AllowedSpells>")
        for i, sp in enumerate(u.allowed_spells):
            lines.append(f'          <Spell ID="{i}" Value="{_xml_attr(sp)}"/>')
        lines.append("        </AllowedSpells>")

    lines.extend(["      </Game>", "    </Description>"])
    return "\n".join(lines)


def generate_characters_xml(project: QuestProject) -> str:
    blocks = [_character_xml_block(u) for u in project.units]
    body = "\n".join(blocks)
    return f"<Majesty>\n{body}\n</Majesty>\n"


def _item_xml_block(it: ItemSpec) -> str:
    name_key = f"IDTXT_{it.name.upper()}_NAME"
    help_key = _help_id(it.name)
    return "\n".join(
        [
            f'    <Description type="Unit" subType="Character" ID="{_xml_attr(it.name)}" '
            f'Name="{_xml_attr(it.name)}" Description="{_xml_attr(name_key)}">',
            '      <Engine version="1">',
            '        <Info value="Static"/>',
            '        <Info value="Directionless"/>',
            '        <Info value="BlockGround"/>',
            '        <CanUse value="HumanPlayer"/>',
            '        <Menu value="8"/>',
            f'        <ImageIDBase value="{_xml_attr(it.image_id)}"/>',
            '        <DefaultSound value="0"/>',
            "      </Engine>",
            '      <Game version="1">',
            '        <DialogID value="APb1"/>',
            '        <MaxHP value="10"/>',
            '        <RecruitDelay value="10000"/>',
            '        <Flags value="NotFlaggable"/>',
            '        <Flags value="NotSpellTarget"/>',
            '        <Flags value="IsInventoryItem"/>',
            f'        <HelpID value="{_xml_attr(help_key)}"/>',
            "        <Attributes>",
            f'          <Attribute ID="CanDropItem" Value="{it.can_drop_item}"/>',
            f'          <Attribute ID="{_xml_attr(it.name)}" Value="0"/>',
            "        </Attributes>",
            "      </Game>",
            "    </Description>",
        ]
    )


def generate_items_xml(project: QuestProject) -> str:
    blocks = [_item_xml_block(it) for it in project.items]
    body = "\n".join(blocks)
    return f"<Majesty>\n{body}\n</Majesty>\n"


def _overlay_end_script_map(project: QuestProject) -> dict[str, str]:
    out: dict[str, str] = {}
    for sp in project.spells:
        if sp.effect_mode == "buff" and sp.effector_duration_ms > 0 and sp.overlay_name:
            out.setdefault(sp.overlay_name, f"{sp.name}_End")
    return out


def _projectile_hit_script_map(project: QuestProject) -> dict[str, str]:
    out: dict[str, str] = {}
    for sp in project.spells:
        if sp.kind == "action" and sp.projectile_name:
            out.setdefault(sp.projectile_name, f"{sp.name}_Hit")
    return out


def _overlay_xml_block(eff: EffectSpec, end_script: str) -> str:
    lines = [
        f'    <Description type="Unit" subType="Overlay" ID="{_xml_attr(eff.id)}" '
        f'Name="{_xml_attr(eff.name)}" Description="{_xml_attr(eff.display_name)}">',
        '      <Engine version="1">',
        '        <Info value="Directionless"/>',
        '        <Info value="DontBlock"/>',
        '        <Menu value="11"/>',
        f'        <ImageIDBase value="{_xml_attr(eff.image_id)}"/>',
    ]
    if eff.attachment_point_id > 0:
        lines.append(f'        <AttachmentPointID value="{eff.attachment_point_id}"/>')
    if end_script:
        lines.append(f'        <Script type="0" cProc="0" GPLFunction="{_xml_attr(end_script)}"/>')
    lines.extend(
        [
            f'        <DefaultSound value="{_xml_attr(eff.default_sound or "0")}"/>',
            "      </Engine>",
            '      <Game version="1">',
            '        <DialogID value="0"/>',
            f'        <StackPriority value="{eff.stack_priority}"/>',
            '        <Flags value="TransparentToMouse"/>',
            "      </Game>",
            "    </Description>",
        ]
    )
    return "\n".join(lines)


def generate_overlays_xml(project: QuestProject) -> str:
    end_map = _overlay_end_script_map(project)
    blocks = [
        _overlay_xml_block(eff, eff.end_script or end_map.get(eff.name, ""))
        for eff in project.effects
        if eff.kind == "overlay"
    ]
    body = "\n".join(blocks)
    return f"<Majesty>\n{body}\n</Majesty>\n"


def _projectile_xml_block(eff: EffectSpec, hit_script: str) -> str:
    fn = hit_script or eff.end_script or "make_attack"
    return "\n".join(
        [
            f'    <Description type="Unit" subType="Projectile" ID="{_xml_attr(eff.id)}" '
            f'Name="{_xml_attr(eff.name)}" Description="{_xml_attr(eff.display_name)}">',
            '      <Engine version="1">',
            '        <Info value="DontBlock"/>',
            '        <Menu value="11"/>',
            f'        <ImageIDBase value="{_xml_attr(eff.image_id)}"/>',
            f'        <Script type="0" cProc="0" GPLFunction="{_xml_attr(fn)}"/>',
            f'        <Attachment kind="Movement" type="Walk" ID="{_xml_attr(eff.movement_class or "fast missile")}"/>',
            f'        <DefaultSound value="{_xml_attr(eff.default_sound or "0")}"/>',
            "      </Engine>",
            "    </Description>",
        ]
    )


def generate_projectiles_xml(project: QuestProject) -> str:
    hit_map = _projectile_hit_script_map(project)
    blocks = [
        _projectile_xml_block(eff, hit_map.get(eff.name, ""))
        for eff in project.effects
        if eff.kind == "projectile"
    ]
    body = "\n".join(blocks)
    return f"<Majesty>\n{body}\n</Majesty>\n"


def _action_xml_block(sp: SpellSpec) -> str:
    lines = [
        f'    <Description type="Action" subType="Standard" ID="{_xml_attr(sp.id)}" '
        f'Name="{_xml_attr(sp.name)}" Description="{_xml_attr(sp.display_name)}">',
        '      <Engine version="1">',
        '        <ImageSet value="Cast"/>',
        '        <CompletionImageSet value="Stand"/>',
    ]
    if sp.sound:
        lines.append(f'        <Sound value="{_xml_attr(sp.sound)}"/>')
        lines.append('        <SoundPhase begin="Begin"/>')
    if sp.projectile_name:
        lines.append(f'        <Projectile value="{_xml_attr(sp.projectile_name)}"/>')
    else:
        lines.append(f'        <Script type="0" cProc="0" GPLFunction="{_xml_attr(sp.name)}_Cast"/>')
    lines.extend(
        [
            "      </Engine>",
            '      <Game version="1">',
            '        <Flags value="IsSpell"/>',
        ]
    )
    if sp.effector_duration_ms > 0:
        lines.append(f'        <EffectorDuration value="{sp.effector_duration_ms}"/>')
    lines.extend(
        [
            f'        <TimeoutDuration value="{sp.timeout_duration_ms}"/>',
            f'        <SpellType value="{_xml_attr(sp.spell_type)}"/>',
        ]
    )
    if sp.character_level > 0:
        lines.append(f'        <CharacterLevel value="{sp.character_level}"/>')
    lines.extend(
        [
            f'        <SpellRank value="{sp.spell_rank}"/>',
            "      </Game>",
            "    </Description>",
        ]
    )
    return "\n".join(lines)


def generate_actions_xml(project: QuestProject) -> str:
    blocks = [_action_xml_block(sp) for sp in project.spells if sp.kind == "action"]
    body = "\n".join(blocks)
    return f"<Majesty>\n{body}\n</Majesty>\n"


def quest_intro_text_key(prefix: str) -> str:
    return f"IDTXT_{prefix.upper()}_INTRO"


def wave_text_key(prefix: str, idx: int, name: str) -> str:
    return f"IDTXT_{prefix.upper()}_WAVE_{idx}_{name.upper()}"


def objective_text_key(prefix: str, idx: int) -> str:
    return f"IDTXT_{prefix.upper()}_OBJ_{idx}_WIN"


def generate_text_xml(project: QuestProject) -> str:
    """Generate `<Prefix>_Text.xml` with guaranteed-unique `<Text id>` keys."""
    entries: list[tuple[str, str]] = [
        ("IDTXT_QUEST_WIN_MESSAGE", project.win_message),
        ("IDTXT_QUEST_LOSS_MESSAGE", project.loss_message),
    ]
    seen = {k for k, _ in entries}
    for b in project.buildings:
        key = _help_id(b.name)
        if key not in seen:
            entries.append((key, b.help_text or b.display_name))
            seen.add(key)
    for u in project.units:
        key = _help_id(u.name)
        if key not in seen:
            entries.append((key, u.help_text or u.display_name))
            seen.add(key)
    for it in project.items:
        nkey = f"IDTXT_{it.name.upper()}_NAME"
        if nkey not in seen:
            entries.append((nkey, it.display_name))
            seen.add(nkey)
        hkey = _help_id(it.name)
        if hkey not in seen:
            entries.append((hkey, it.help_text or it.display_name))
            seen.add(hkey)

    ql = project.quest_logic
    pfx = project.file_prefix
    if ql.intro_chat_message:
        ikey = quest_intro_text_key(pfx)
        if ikey not in seen:
            entries.append((ikey, ql.intro_chat_message))
            seen.add(ikey)
    for idx, w in enumerate(ql.waves, start=1):
        if w.chat_message:
            wkey = wave_text_key(pfx, idx, w.name)
            if wkey not in seen:
                entries.append((wkey, w.chat_message))
                seen.add(wkey)
    for idx, obj in enumerate(ql.objectives, start=1):
        if obj.victory_chat_message:
            okey = objective_text_key(pfx, idx)
            if okey not in seen:
                entries.append((okey, obj.victory_chat_message))
                seen.add(okey)

    lines = ["<Majesty>", '  <Language id="en_US">']
    for k, v in entries:
        lines.append(f'    <Text id="{_xml_attr(k)}">{escape(v)}</Text>')
    lines.extend(["  </Language>", "</Majesty>", ""])
    return "\n".join(lines)


def generate_mqxml(
    project: QuestProject,
    *,
    has_buildings: bool,
    has_characters: bool,
    has_cam: bool,
    has_textdata_cam: bool = False,
    has_items: bool = False,
    has_overlays: bool = False,
    has_projectiles: bool = False,
    has_actions: bool = False,
    has_dat: bool = True,
) -> str:
    """Generate the official `.mqxml` quest definition targeting `MajestyExpansion`."""
    pfx = project.file_prefix
    load_lines = [f"          <Template>Quests/{pfx}.q</Template>"]
    if has_overlays:
        load_lines.append(f"          <Descriptions>Data/{pfx}_Overlays.xml</Descriptions>")
    if has_projectiles:
        load_lines.append(f"          <Descriptions>Data/{pfx}_Projectiles.xml</Descriptions>")
    if has_actions:
        load_lines.append(f"          <Descriptions>Data/{pfx}_Actions.xml</Descriptions>")
    if has_characters:
        load_lines.append(f"          <Descriptions>Data/{pfx}_Characters.xml</Descriptions>")
    if has_buildings:
        load_lines.append(f"          <Descriptions>Data/{pfx}_Buildings.xml</Descriptions>")
    if has_items:
        load_lines.append(f"          <Descriptions>Data/{pfx}_Items.xml</Descriptions>")
    if has_cam:
        load_lines.append(f"          <CAM>Data/{pfx}_maindata.cam</CAM>")
    if has_textdata_cam:
        load_lines.append(f"          <CAM>Data/{pfx}_textdata.cam</CAM>")
    load_lines.extend(
        [
            f"          <Strings>Data/{pfx}_Text.xml</Strings>",
            "          <GPL>",
            f"            <Target>Data\\{pfx}.bcd</Target>",
            f"            <Source>GPL\\{pfx}.gpl</Source>",
        ]
    )
    if has_dat:
        load_lines.append(f"            <Source>GPL\\{pfx}_Data.dat</Source>")
    load_lines.extend(
        [
            "          </GPL>",
            "          <GPLSource>GPL</GPLSource>",
        ]
    )
    load_xml = "\n".join(load_lines)

    return (
        "<Majesty>\n"
        f'  <Quest id="{_xml_attr(project.quest_guid)}">\n'
        f"    <Name>{escape(project.quest_name)}</Name>\n"
        f'    <DisplayName lang="en_US">{escape(project.display_name)}</DisplayName>\n'
        '    <Description lang="en_US">\n'
        f"      <Short>{escape(project.short_description)}</Short>\n"
        f"      <Long>{escape(project.long_description)}</Long>\n"
        "    </Description>\n"
        f"    <Difficulty>{escape(project.difficulty)}</Difficulty>\n"
        "    <DataConfiguration>\n"
        '      <Dataset base="MajestyExpansion">\n'
        "        <Load>\n"
        f"{load_xml}\n"
        "        </Load>\n"
        "        <Unload>\n"
        "          <CAM/>\n"
        "          <GPL/>\n"
        "          <Constants/>\n"
        "        </Unload>\n"
        "      </Dataset>\n"
        "    </DataConfiguration>\n"
        "  </Quest>\n"
        "</Majesty>\n"
    )
