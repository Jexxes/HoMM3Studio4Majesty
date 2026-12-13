"""Official Majesty Gold HD (MX) SDK GPL `.dat`, `.gpl`, and `.gplproj` generators."""

from __future__ import annotations

from ..model.assets import HERO_PRIMARY_ATTRIB, ITEM_BONUSES, SPELL_BUFF_STATS, BuildingSpec, SpellSpec, UnitSpec
from ..model.project import QuestProject
from ..model.quest import MS_PER_DAY
from .xml_gen import objective_text_key, quest_intro_text_key, wave_text_key


def _lair_spawn_fn_name(b: BuildingSpec) -> str:
    return f"{b.name}_Spawn"


def _boss_birth_fn_name(u: UnitSpec) -> str:
    return f"{u.name}_Birth"


def _boss_death_fn_name(u: UnitSpec) -> str:
    return f"{u.name}_Death"


def _hero_birth_fn_name(u: UnitSpec) -> str:
    return f"{u.name}_Birth"


def _guild_birth_fn_name(b: BuildingSpec) -> str:
    return f"{b.name}_GuildBirth"


def _guild_recruit_fn_name(b: BuildingSpec) -> str:
    return f"{b.name}_AutoRecruit"


def _gpl_signed_int(n: int) -> str:
    n = int(n)
    return str(n) if n >= 0 else f"0 - {-n}"


def generate_dat(project: QuestProject) -> str:
    """Generate `<Prefix>_Data.dat` containing `{Lair`, `{Guild`, `{Building`, `{Monster`, `{Hero`, and `{Special_Item` records."""
    chunks: list[str] = []
    units_by_name = {u.name: u for u in project.units}

    for b in project.buildings:
        if b.kind == "lair":
            primary_spawn = b.spawn_types[0] if b.spawn_types else "Minotaur"
            special_spawn = b.special_spawn_type or "xx"
            spawn_fn = _lair_spawn_fn_name(b) if len(b.spawn_types) > 1 else "Spawn"
            chunks.append(
                f"[{b.name}]\n"
                "  {Lair\n"
                "    (type               Lair)\n"
                "    (subtype            xx)\n"
                f"    (title              {b.name})\n"
                f"    (difficulty         {b.difficulty})\n"
                "    (Dispersion_Range   300)\n"
                f"    (Spawn_Type         {primary_spawn})\n"
                f"    (Special_Spawn_Type {special_spawn})\n"
                f"    (Spawn_Function     {spawn_fn})\n"
                f"    (Base_Spawn_Rate    {b.base_spawn_rate})\n"
                "    (activeScript       Lair_Brains)\n"
                "    (birthScript        Lair_Birth)\n"
                "    (IGdeathscript      Lair_death)\n"
                "  }\n"
                "[end]\n"
            )
        elif b.kind == "guild":
            member = b.produces[0] if b.produces else "Warrior"
            hero_spec = units_by_name.get(member)
            member_tree = hero_spec.hero_decision_tree if (hero_spec and hero_spec.kind == "hero") else "warrior_tree"
            is_embassy = b.guild_recruit_mode == "embassy_auto"
            active_line = f"    (activeScript       {_guild_recruit_fn_name(b)})\n" if is_embassy else ""
            birth2_fn = _guild_birth_fn_name(b) if is_embassy else "guild_Birth"
            chunks.append(
                f"[{b.name}]\n"
                "  {Guild\n"
                "    (type               building)\n"
                "    (subtype            Guild)\n"
                f"    (title              {b.name})\n"
                f"    (member_title       {member})\n"
                f"    (member_basicscript {member_tree})\n"
                "    (Lived_In_Script    Lived_In)\n"
                "    (Sleep_for          30000)\n"
                f"{active_line}"
                "    (birthscript        basic_birth)\n"
                f"    (birthScript2       {birth2_fn})\n"
                "    (IGdeathscript      guild_destroyed_a)\n"
                "  }\n"
                "[end]\n"
            )
        else:
            chunks.append(
                f"[{b.name}]\n"
                "  {Building\n"
                "    (type               building)\n"
                "    (subtype            xx)\n"
                f"    (title              {b.name})\n"
                "    (Level              1)\n"
                "    (RevenueScript      Revenue_adjuster)\n"
                f"    (Revenue_Amount     {b.income_amount})\n"
                "    (Revenue_Time       30000)\n"
                "    (birthscript        basic_birth)\n"
                "    (birthScript2       Building_Birth)\n"
                "    (IGdeathscript      building_death)\n"
                "    (upgradescript      basic_upgrade)\n"
                "  }\n"
                "[end]\n"
            )

    for u in project.units:
        if u.kind == "hero":
            p_attrib = HERO_PRIMARY_ATTRIB.get(u.primary_stat, "ATTRIB_Strength")
            birth_fn = _hero_birth_fn_name(u) if u.allowed_spells else "hero_birth"
            chunks.append(
                f"[{u.name}]\n"
                "  {Hero\n"
                "    (type               hero)\n"
                "    (subtype            hero)\n"
                f"    (title              {u.name})\n"
                "    (original_type      Hero)\n"
                "    (EnemyType          monster)\n"
                "    (Idle_action        basic_idle)\n"
                "    (attack_action      basic_attack)\n"
                "    (Cast_Action        Basic_Cast)\n"
                f"    (PrimaryStat        {p_attrib})\n"
                "    (Friend             xx)\n"
                "    (attacktype         1)\n"
                "    (castingrange       100)\n"
                f"    (PercentageHPRetreat {u.hp_retreat_pct})\n"
                "    (enemy_estimation   1.0)\n"
                "    (self_estimation    1.2)\n"
                f"    (Greed              {u.greed})\n"
                f"    (Loyalty            {u.loyalty})\n"
                f"    (Luck               {u.luck})\n"
                f"    (Upgrade_Armor_Chance {u.upgrade_armor_chance})\n"
                f"    (Upgrade_Weapon_Chance {u.upgrade_weapon_chance})\n"
                "    (Poison_Weapon_Chance 0)\n"
                "    (evaluationScript   eval_enemies_nearby)\n"
                f"    (activeScript       {u.hero_decision_tree})\n"
                f"    (basicscript        {u.hero_decision_tree})\n"
                f"    (StartingScript     {u.hero_decision_tree})\n"
                f"    (birthScript        {birth_fn})\n"
                "    (IGdeathscript      gravestone)\n"
                "  }\n"
                "[end]\n"
            )
            continue

        is_boss = u.kind == "boss"
        needs_custom_birth = (is_boss and (u.reveal_on_birth or u.minimap_beacon)) or bool(u.allowed_spells)
        needs_custom_death = is_boss and u.victory_on_death
        birth_fn = _boss_birth_fn_name(u) if needs_custom_birth else "Monster_Birth"
        death_fn = _boss_death_fn_name(u) if needs_custom_death else "monster_gravestone"
        subtype = "Unique" if is_boss else "xx"
        resist_crit = 1 if (is_boss or u.resist_critical) else 0

        chunks.append(
            f"[{u.name}]\n"
            "  {Monster\n"
            "    (type               monster)\n"
            f"    (subtype            {subtype})\n"
            f"    (title              {u.name})\n"
            "    (original_type      Monster)\n"
            "    (EnemyType          Hero)\n"
            "    (idle_action        Monster_idle)\n"
            "    (attack_action      Basic_Attack)\n"
            "    (Friend             xx)\n"
            "    (speed              1)\n"
            "    (attacktype         1)\n"
            f"    (resist_critical    {resist_crit})\n"
            "    (castingrange       180)\n"
            f"    (activeScript       {u.ai_script})\n"
            f"    (basicScript        {u.ai_script})\n"
            f"    (backscript         {u.ai_script})\n"
            "    (evaluationScript   monster_eval_enemies)\n"
            f"    (birthScript        {birth_fn})\n"
            f"    (IGdeathscript      {death_fn})\n"
            "  }\n"
            "[end]\n"
        )

    for it in project.items:
        chunks.append(
            f"[{it.name}]\n"
            "  {Special_Item\n"
            "    (type               Special_Item)\n"
            f"    (Title              {it.name})\n"
            f"    (BirthScript        {project.file_prefix}_Item_Birth)\n"
            "  }\n"
            "[end]\n"
        )

    for sp in project.spells:
        if sp.kind == "sovereign_override":
            chunks.append(
                f"[{sp.sovereign_slot}]\n"
                "  {Spell\n"
                "    (type           spell)\n"
                "    (subtype        spell)\n"
                f"    (title          {sp.sovereign_slot})\n"
                f"    (activeScript   {sp.name}_Active)\n"
                "  }\n"
                "[end]\n"
            )

    return "\n".join(chunks)


def generate_gpl(project: QuestProject) -> str:
    """Generate `<Prefix>.gpl` following official GPL syntax (verified with `SDK\\Gplbcc.exe`)."""
    lines: list[str] = [
        f"// Auto-generated by HoMM3Studio4Majesty for quest {project.quest_name}",
        "",
    ]

    # 1. Mixed-lair spawn functions (when a lair spawns > 1 monster type)
    for b in project.buildings:
        if b.kind == "lair" and len(b.spawn_types) > 1:
            fn = _lair_spawn_fn_name(b)
            n = len(b.spawn_types)
            lines.extend(
                [
                    f"Function {fn}(agent thisAgent)",
                    "declare",
                    "  integer roll;",
                    "begin",
                    "  if ($TotalMonsters() < #Monster_Spawn_Cap)",
                    "  begin",
                    f"    roll = $RandomNumber({n});",
                ]
            )
            for idx, m_name in enumerate(b.spawn_types):
                kw = "if" if idx == 0 else "else if"
                lines.append(f"    {kw} (roll == {idx})")
                lines.append("    begin")
                lines.append(f'      $SpawnUnit(thisAgent, "{m_name}", "override");')
                lines.append("    end")
            lines.extend(
                [
                    "  end",
                    "end",
                    "",
                ]
            )

    # 2. Monster & Boss birth & death hooks
    for u in project.units:
        if u.kind == "hero":
            continue
        is_boss = u.kind == "boss"
        needs_custom_birth = (is_boss and (u.reveal_on_birth or u.minimap_beacon)) or bool(u.allowed_spells)
        if needs_custom_birth:
            lines.extend(
                [
                    f"Function {_boss_birth_fn_name(u)}(agent thisAgent)",
                    "declare",
                    "  list palaces;",
                    "  agent palace;",
                    "begin",
                ]
            )
            if is_boss:
                lines.append("  $boss_monster_birth(thisAgent);")
            lines.append("  $Monster_Birth(thisAgent);")
            if is_boss and (u.reveal_on_birth or u.minimap_beacon):
                lines.extend(
                    [
                        "  palaces = $ListPalaces();",
                        "  if ($ListSize(palaces) > 0)",
                        "  begin",
                        "    palace = $ListMember(palaces, 1);",
                    ]
                )
                if u.reveal_on_birth:
                    lines.append("    $RevealArea(palace, $LocationOf(thisAgent), 300);")
                if u.minimap_beacon:
                    lines.append('    $MiniMapAnimation(thisAgent, "event_beacon");')
                lines.append("  end")
            for sp in u.allowed_spells:
                lines.append(f'  $LearnSpell(thisAgent, "{sp}");')
            lines.extend(["end", ""])

        if u.kind == "boss" and u.victory_on_death:
            lines.extend(
                [
                    f"Function {_boss_death_fn_name(u)}(agent thisAgent)",
                    "declare",
                    "  list palaces;",
                    "  agent palace, AIRootAgent;",
                    "begin",
                    '  AIRootAgent = $RetrieveAgent("GplAIRoot");',
                    '  AIRootAgent\'s "End_coord" = $LocationOf(thisAgent);',
                    "  $Monster_Gravestone(thisAgent);",
                    "  palaces = $ListPalaces();",
                    "  if ($ListSize(palaces) > 0)",
                    "  begin",
                    "    palace = $ListMember(palaces, 1);",
                    '    $DeclareVictory(palace, AIRootAgent\'s "End_coord");',
                    "  end",
                    "end",
                    "",
                ]
            )

    # 2b. Hero birth hooks (when a custom hero starts with spells)
    for u in project.units:
        if u.kind == "hero" and u.allowed_spells:
            lines.extend(
                [
                    f"Function {_hero_birth_fn_name(u)}(agent thisAgent)",
                    "declare",
                    "begin",
                    "  $hero_birth(thisAgent);",
                ]
            )
            for sp in u.allowed_spells:
                lines.append(f'  $LearnSpell(thisAgent, "{sp}");')
            lines.extend(["end", ""])

    # 2c. Embassy-style auto-recruit Guild hooks
    for b in project.buildings:
        if b.kind == "guild" and b.guild_recruit_mode == "embassy_auto":
            hero_name = b.produces[0] if b.produces else "Warrior"
            lines.extend(
                [
                    f"Function {_guild_birth_fn_name(b)}(agent thisAgent)",
                    "declare",
                    "begin",
                    "  $guild_birth(thisAgent);",
                    f'  $NewThread(thisAgent\'s "activeScript", {b.auto_recruit_interval_ms}, thisAgent);',
                    "end",
                    "",
                    f"Function {_guild_recruit_fn_name(b)}(agent thisAgent)",
                    "declare",
                    "  list members;",
                    "  agent spawned;",
                    "begin",
                    "  if ($IsDead(thisAgent)) return;",
                    f'  $ListObjects(thisAgent, "hero", -1, members, #CheckTitles, "{hero_name}", #MyPlayer);',
                    f"  if ($ListSize(members) < {b.max_guild_members})",
                    "  begin",
                    f'    spawned = $SpawnUnit(thisAgent, "{hero_name}", $LocationOf(thisAgent), $GetUnitPlayerNumber(thisAgent), "override");',
                    f'    $check_strays(thisAgent, "{hero_name}", #MyPlayer);',
                    "  end",
                    "end",
                    "",
                ]
            )

    # 2d. Special Item Birth & Transfer hooks
    if project.items:
        pfx = project.file_prefix
        lines.extend(
            [
                f"Function {pfx}_Item_Birth(agent thisAgent)",
                "declare",
                "begin",
                f'  $AddAttribute(thisAgent, "TransferScript", "function", ${pfx}_Item_Transfer);',
                "end",
                "",
                f"Function {pfx}_Item_Transfer(agent OldOwner, agent NewOwner, integer AttributeID)",
                "declare",
                "  string itemTitle;",
                "begin",
                "  if (NewOwner == $NullAgent()) return;",
                '  itemTitle = OldOwner\'s "Title";',
            ]
        )
        for it in project.items:
            bonus_lines: list[str] = []
            for bonus in it.bonuses:
                spec = ITEM_BONUSES.get(bonus.stat)
                if spec is None:
                    continue
                attr, also, sign = spec
                amt_expr = _gpl_signed_int(sign * int(bonus.amount))
                bonus_lines.append(f"    $AdjustAttribute(NewOwner, #{attr}, {amt_expr});")
                if also:
                    bonus_lines.append(f"    $AdjustAttribute(NewOwner, #{also}, {amt_expr});")
            for sp in it.grant_spells:
                bonus_lines.append(f'    $LearnSpell(NewOwner, "{sp}");')
            if bonus_lines:
                lines.append(f'  if (itemTitle == "{it.name}")')
                lines.append("  begin")
                lines.extend(bonus_lines)
                lines.append("  end")
        lines.extend(["end", ""])

    # 2e. Custom Spells (Action Cast/Hit callbacks & Sovereign activeScripts)
    for sp in project.spells:
        lines.extend(_spell_gpl_lines(sp))

    # 2f. Quest Waves & Objectives helper functions
    ql = project.quest_logic
    pfx = project.file_prefix
    for idx, w in enumerate(ql.waves, start=1):
        fn = f"{pfx}_Wave_{idx}_{w.name}"
        lines.extend(
            [
                f"Function {fn}()",
                "declare",
                "  list palaces;",
                "  agent palace, spawned;",
                "  coordinate spot;",
                "  integer i, tries;",
                "begin",
                "  palaces = $ListPalaces();",
                "  if ($ListSize(palaces) == 0) return;",
                "  palace = $ListMember(palaces, 1);",
            ]
        )
        if w.chat_message:
            wkey = wave_text_key(pfx, idx, w.name)
            lines.append(f'  $LocalChatMessage(#Player_1, "{wkey}", palace);')
        if w.unit_name and w.count > 0:
            lines.extend(
                [
                    "  i = 0;",
                    f"  while (i < {int(w.count)}) do",
                    "  begin",
                    "    tries = 0;",
                    "    spawned = $NullAgent();",
                    "    while ((tries < 25) && ($IsValidGamePiece(spawned) == False)) do",
                    "    begin",
                    f"      spot = $RandomCoord(palace, {int(w.min_dist)}, {int(w.max_dist)});",
                    f'      spawned = $SpawnUnit(palace, "{w.unit_name}", spot, #Monster_Player, "override");',
                    "      tries = tries + 1;",
                    "    end",
                ]
            )
            if w.minimap_beacon:
                lines.append('    if ((i == 0) && $IsValidGamePiece(spawned)) $MiniMapAnimation(spawned, "event_beacon");')
            lines.extend(["    i = i + 1;", "  end"])
        lines.extend(["end", ""])

    for idx, obj in enumerate(ql.objectives, start=1):
        fn = f"{pfx}_Obj_{idx}"
        okey = objective_text_key(pfx, idx)
        if obj.kind == "survive_days":
            lines.extend(
                [
                    f"Function {fn}()",
                    "declare",
                    "  list palaces;",
                    "  agent palace;",
                    "begin",
                    "  palaces = $ListPalaces();",
                    "  if ($ListSize(palaces) == 0) return;",
                    "  palace = $ListMember(palaces, 1);",
                    "  if ($IsDead(palace)) return;",
                ]
            )
            if obj.victory_chat_message:
                lines.append(f'  $LocalChatMessage(#Player_1, "{okey}", palace);')
            lines.extend(
                [
                    "  $DeclareVictory(palace, $LocationOf(palace));",
                    "end",
                    "",
                ]
            )
        elif obj.kind == "gold_threshold":
            lines.extend(
                [
                    f"Function {fn}()",
                    "declare",
                    "  list palaces;",
                    "  agent palace;",
                    "begin",
                    "  palaces = $ListPalaces();",
                    "  if ($ListSize(palaces) == 0) return;",
                    "  palace = $ListMember(palaces, 1);",
                    "  if ($IsDead(palace)) return;",
                    f"  if ($GetAttribute(palace, #ATTRIB_gold) >= {int(obj.gold_amount)})",
                    "  begin",
                ]
            )
            if obj.victory_chat_message:
                lines.append(f'    $LocalChatMessage(#Player_1, "{okey}", palace);')
            lines.extend(
                [
                    "    $DeclareVictory(palace, $LocationOf(palace));",
                    "  end",
                    "end",
                    "",
                ]
            )
        else:
            search_type = "Lair" if obj.kind == "destroy_lairs" else "monster"
            lines.extend(
                [
                    f"Function {fn}()",
                    "declare",
                    "  list palaces, found, matched;",
                    "  agent palace;",
                    "  integer remaining;",
                    "begin",
                    "  palaces = $ListPalaces();",
                    "  if ($ListSize(palaces) == 0) return;",
                    "  palace = $ListMember(palaces, 1);",
                    "  if ($IsDead(palace)) return;",
                    f'  $ListObjects(palace, "{search_type}", -1, found, #NoHiddenMap);',
                ]
            )
            if obj.target_names:
                lines.append("  remaining = 0;")
                for tname in obj.target_names:
                    lines.append(f'  matched = $ListTitles(found, "{tname}");')
                    lines.append("  remaining = remaining + $ListSize(matched);")
            else:
                lines.append("  remaining = $ListSize(found);")
            lines.extend(
                [
                    "  if (remaining == 0)",
                    "  begin",
                ]
            )
            if obj.victory_chat_message:
                lines.append(f'    $LocalChatMessage(#Player_1, "{okey}", palace);')
            lines.extend(
                [
                    "    $DeclareVictory(palace, $LocationOf(palace));",
                    "  end",
                    "end",
                    "",
                ]
            )

    # 3. Main Quest Entry Point
    lines.extend(
        [
            f"Function {project.quest_name}()",
            "declare",
            "  list palaces;",
            "  agent palace, AIRootAgent, spawned;",
            "  coordinate spot;",
            "  integer i, tries;",
            "begin",
            '  AIRootAgent = $RetrieveAgent("GplAIRoot");',
            '  AIRootAgent\'s "Quest_Number" = 0;',
            "  $Setup_Quest_Music(AIRootAgent);",
            "",
            "  palaces = $ListPalaces();",
            "  if ($ListSize(palaces) == 0) return;",
            "  palace = $ListMember(palaces, 1);",
            "",
        ]
    )

    # Building & unit restrictions
    for r in ql.restrictions:
        if r.mode == "disable":
            lines.append(f'  $DisableUnitType("{r.unit_name}");')
        elif r.mode == "enable":
            lines.append(f'  $EnableUnitType("{r.unit_name}");')
        elif r.mode == "limit":
            lines.append(f'  $SetBuildingLimit("{r.unit_name}", {int(r.limit)});')
    if ql.restrictions:
        lines.append("")

    # Scripted placement of Buildings & Lairs
    for b in project.buildings:
        if b.place_count <= 0:
            continue
        owner = "#Monster_Player" if b.kind == "lair" else "#Player_1"
        attached_items = [
            it for it in project.items if it.placement_mode == "building" and it.placement_target == b.name
        ]
        lines.extend(
            [
                f"  // Place {b.place_count}x {b.name}",
                "  i = 0;",
                f"  while (i < {b.place_count}) do",
                "  begin",
                "    tries = 0;",
                "    spawned = $NullAgent();",
                "    while ((tries < 25) && ($IsValidGamePiece(spawned) == False)) do",
                "    begin",
                f"      spot = $RandomCoord(palace, {b.min_dist}, {b.max_dist});",
                f'      spawned = $SpawnUnit(palace, "{b.name}", spot, {owner}, "maxhp", '
                "$Concatenate(#ATTRIB_forcebuildingState, #Building_force_active));",
                "      tries = tries + 1;",
                "    end",
            ]
        )
        if b.minimap_beacon:
            lines.append('    if ($IsValidGamePiece(spawned)) $MiniMapAnimation(spawned, "event_beacon");')
        for it in attached_items:
            lines.append(
                f'    if (i == 0 && $IsValidGamePiece(spawned)) $CreateNewInventoryItem("{it.name}", spawned);'
            )
        lines.extend(["    i = i + 1;", "  end", ""])

    # Scripted placement of Monsters, Bosses & Heroes
    for u in project.units:
        if u.place_count <= 0:
            continue
        owner = "#Player_1" if u.kind == "hero" else "#Monster_Player"
        attached_items = [
            it for it in project.items if it.placement_mode == "unit" and it.placement_target == u.name
        ]
        lines.extend(
            [
                f"  // Place {u.place_count}x {u.name}",
                "  i = 0;",
                f"  while (i < {u.place_count}) do",
                "  begin",
                "    tries = 0;",
                "    spawned = $NullAgent();",
                "    while ((tries < 25) && ($IsValidGamePiece(spawned) == False)) do",
                "    begin",
                f"      spot = $RandomCoord(palace, {u.min_dist}, {u.max_dist});",
                f'      spawned = $SpawnUnit(palace, "{u.name}", spot, {owner}, "override");',
                "      tries = tries + 1;",
                "    end",
            ]
        )
        if u.minimap_beacon and u.kind != "boss":
            lines.append('    if ($IsValidGamePiece(spawned)) $MiniMapAnimation(spawned, "event_beacon");')
        for it in attached_items:
            lines.append(
                f'    if (i == 0 && $IsValidGamePiece(spawned)) $CreateNewInventoryItem("{it.name}", spawned);'
            )
        lines.extend(["    i = i + 1;", "  end", ""])

    # Scripted placement of Palace Special Items
    for it in project.items:
        if it.placement_mode == "palace":
            lines.append(
                f'  $SpawnUnit(palace, "{it.name}", "override", $Concatenate($MakeInventoryAttribute("{it.name}"), 0));'
            )
    if any(it.placement_mode == "palace" for it in project.items):
        lines.append("")

    if ql.intro_chat_message:
        lines.append(f'  $LocalChatMessage(#Player_1, "{quest_intro_text_key(pfx)}", palace);')
        lines.append("")

    for idx, w in enumerate(ql.waves, start=1):
        fn = f"{pfx}_Wave_{idx}_{w.name}"
        lines.append(f'  $AddAttribute(AIRootAgent, "{fn}", "function", ${fn});')
        if w.repeat_interval_ms > 0:
            lines.append(f'  $NewThread(AIRootAgent\'s "{fn}", {int(w.repeat_interval_ms)});')
        else:
            lines.append(f'  $RunThreadOnce(AIRootAgent\'s "{fn}", {max(1000, int(w.delay_ms))});')
    if ql.waves:
        lines.append("")

    for idx, obj in enumerate(ql.objectives, start=1):
        fn = f"{pfx}_Obj_{idx}"
        lines.append(f'  $AddAttribute(AIRootAgent, "{fn}", "function", ${fn});')
        if obj.kind == "survive_days":
            lines.append(f'  $RunThreadOnce(AIRootAgent\'s "{fn}", {max(1, int(obj.days)) * MS_PER_DAY});')
        else:
            lines.append(f'  $NewThread(AIRootAgent\'s "{fn}", {max(500, int(obj.check_interval_ms))});')
    if ql.objectives:
        lines.append("")

    if ql.raw_gpl_init.strip():
        for raw_line in ql.raw_gpl_init.splitlines():
            lines.append(f"  {raw_line}" if raw_line.strip() else "")
        lines.append("")

    lines.extend(["end", ""])
    if ql.raw_gpl_extra.strip():
        lines.append(ql.raw_gpl_extra.rstrip())
        lines.append("")
    return "\n".join(lines)


def _spell_callback_name(sp: SpellSpec) -> str:
    if sp.kind == "sovereign_override":
        return f"{sp.name}_Active"
    if sp.projectile_name:
        return f"{sp.name}_Hit"
    return f"{sp.name}_Cast"


def _spell_gpl_lines(sp: SpellSpec) -> list[str]:
    fn = _spell_callback_name(sp)
    mode = sp.effect_mode
    ov = sp.overlay_name

    if mode == "raw_gpl":
        body = sp.raw_gpl_body.strip() or "  // Custom raw GPL spell body"
        return [
            f"Function {fn}(agent thisAgent, agent target)",
            "declare",
            "begin",
            body,
            "end",
            "",
        ]

    if mode == "direct_damage":
        out = [
            f"Function {fn}(agent thisAgent, agent target)",
            "declare",
            "begin",
            "  if (($IsValidGamePiece(target) == False) || $IsDead(target)) return;",
            "  if ((target == thisAgent) || ($GetUnitPlayerNumber(target) == $GetUnitPlayerNumber(thisAgent))) return;",
        ]
        if ov:
            out.append(f'  $CreateEffector(target, "{ov}", 0);')
        out.extend(
            [
                f"  $spell_attack(thisAgent, target, {int(sp.power)});",
                "end",
                "",
            ]
        )
        return out

    if mode == "aoe_damage":
        out = [
            f"Function {fn}(agent thisAgent, agent target)",
            "declare",
            "  list heroes, monsters;",
            "  agent victim, center;",
            "  integer casterPlayer;",
            "begin",
            "  if (($IsValidGamePiece(thisAgent) == False) || $IsDead(thisAgent)) return;",
            "  casterPlayer = $GetUnitPlayerNumber(thisAgent);",
            "  center = thisAgent;",
            "  if ($IsValidGamePiece(target)) center = target;",
            f'  $ListObjects(center, "hero", {int(sp.aoe_radius)}, heroes);',
            f'  $ListObjects(center, "monster", {int(sp.aoe_radius)}, monsters);',
            "  foreach victim in heroes do",
            "  begin",
            "    if (($IsDead(victim) == False) && (victim != thisAgent) && ($GetUnitPlayerNumber(victim) != casterPlayer))",
            "    begin",
        ]
        if ov:
            out.append(f'      $CreateEffector(victim, "{ov}", 0);')
        out.extend(
            [
                f"      $spell_attack(thisAgent, victim, {int(sp.power)});",
                "    end",
                "  end",
                "  foreach victim in monsters do",
                "  begin",
                "    if (($IsDead(victim) == False) && (victim != thisAgent) && ($GetUnitPlayerNumber(victim) != casterPlayer))",
                "    begin",
            ]
        )
        if ov:
            out.append(f'      $CreateEffector(victim, "{ov}", 0);')
        out.extend(
            [
                f"      $spell_attack(thisAgent, victim, {int(sp.power)});",
                "    end",
                "  end",
                "end",
                "",
            ]
        )
        return out

    if mode == "heal":
        out = [
            f"Function {fn}(agent thisAgent, agent target)",
            "declare",
            "begin",
            "  if (($IsValidGamePiece(target) == False) || $IsDead(target)) return;",
        ]
        if ov:
            out.append(f'  $CreateEffector(target, "{ov}", 0);')
        out.extend(
            [
                f"  $Heal(thisAgent, target, {int(sp.power)});",
                "end",
                "",
            ]
        )
        return out

    if mode == "buff":
        attrib = SPELL_BUFF_STATS.get(sp.buff_stat, "ATTRIB_dodge")
        dur = max(0, int(sp.effector_duration_ms))
        out = [
            f"Function {fn}(agent thisAgent, agent target)",
            "declare",
            "  agent recipient;",
            "begin",
            "  recipient = thisAgent;",
            "  if ($IsValidGamePiece(target) && ($IsDead(target) == False)) recipient = target;",
            "  if (($IsValidGamePiece(recipient) == False) || $IsDead(recipient)) return;",
        ]
        if ov:
            out.append(f'  $CreateEffector(recipient, "{ov}", {dur});')
        out.extend(
            [
                f"  $AdjustAttribute(recipient, #{attrib}, {_gpl_signed_int(sp.power)});",
                "end",
                "",
            ]
        )
        if dur > 0 and ov:
            out.extend(
                [
                    f"Function {sp.name}_End(agent thisAgent)",
                    "declare",
                    "begin",
                    "  if ($IsValidGamePiece(thisAgent) == False) return;",
                    f"  $AdjustAttribute(thisAgent, #{attrib}, {_gpl_signed_int(-int(sp.power))});",
                    "end",
                    "",
                ]
            )
        return out

    if mode == "summon":
        unit_name = sp.summon_unit or "Minotaur"
        count = max(1, int(sp.summon_count))
        out = [
            f"Function {fn}(agent thisAgent, agent target)",
            "declare",
            "  integer i;",
            "begin",
            "  if (($IsValidGamePiece(thisAgent) == False) || $IsDead(thisAgent)) return;",
        ]
        if ov:
            out.append(f'  $CreateEffector(thisAgent, "{ov}", 0);')
        out.extend(
            [
                "  i = 0;",
                f"  while (i < {count}) do",
                "  begin",
                f'    $SpawnUnit(thisAgent, "{unit_name}", $RandomCoord(thisAgent, 250));',
                "    i = i + 1;",
                "  end",
                "end",
                "",
            ]
        )
        return out

    return []


def generate_gplproj(project: QuestProject, *, has_dat: bool = True) -> str:
    pfx = project.file_prefix
    if has_dat:
        return f'data="{pfx}_Data.dat"\nsource="{pfx}.gpl"\n'
    return f'source="{pfx}.gpl"\n'
