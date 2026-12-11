"""SDK validation checks before building a Quest Pack."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..config import StudioConfig
from ..formats.q_template import read_q_entry_name
from .assets import (
    EFFECT_ANCHOR_MODES,
    EFFECT_KINDS,
    ITEM_BONUSES,
    SPELL_BUFF_STATS,
    SPELL_EFFECT_MODES,
    SPELL_KINDS,
)
from .project import QuestProject
from .quest import OBJECTIVE_KINDS, RESTRICTION_MODES

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class ValidationIssue:
    severity: str  # "error" | "warning"
    message: str


def validate_project(project: QuestProject, config: StudioConfig) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if not _IDENT_RE.match(project.quest_name):
        issues.append(
            ValidationIssue("error", f"Quest Name '{project.quest_name}' must be alphanumeric/underscore only.")
        )
    if not _IDENT_RE.match(project.file_prefix):
        issues.append(
            ValidationIssue("error", f"File Prefix '{project.file_prefix}' must be alphanumeric/underscore only.")
        )

    # Check template .q file and entry-name slot length
    q_path = Path(project.template_q)
    if not q_path.is_absolute():
        q_path = Path(config.majesty_dir) / q_path
    if not q_path.exists():
        issues.append(ValidationIssue("error", f"Template .q file not found: {q_path}"))
    else:
        try:
            orig_entry = read_q_entry_name(q_path)
            if len(project.quest_name) > len(orig_entry):
                issues.append(
                    ValidationIssue(
                        "error",
                        f"Quest Name '{project.quest_name}' ({len(project.quest_name)} chars) is longer than "
                        f"template '{q_path.name}' entry slot '{orig_entry}' ({len(orig_entry)} chars).",
                    )
                )
        except Exception as exc:
            issues.append(ValidationIssue("error", f"Invalid .q template {q_path}: {exc}"))

    # Check Gplbcc.exe
    if not config.gplbcc_path.exists():
        issues.append(ValidationIssue("error", f"SDK compiler Gplbcc.exe not found at {config.gplbcc_path}"))

    # Unique IDs, Names, ImageIDs
    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    seen_imgs: set[str] = set()

    for b in project.buildings:
        if len(b.id) != 4:
            issues.append(ValidationIssue("error", f"Building '{b.name}' ID '{b.id}' must be 4 characters."))
        if b.id in seen_ids:
            issues.append(ValidationIssue("error", f"Duplicate Unit ID '{b.id}'."))
        seen_ids.add(b.id)

        if not _IDENT_RE.match(b.name):
            issues.append(ValidationIssue("error", f"Building GPL Name '{b.name}' is not a valid identifier."))
        if b.name.lower() in seen_names:
            issues.append(ValidationIssue("error", f"Duplicate GPL Name '{b.name}'."))
        seen_names.add(b.name.lower())

        if len(b.image_id) != 4:
            issues.append(ValidationIssue("error", f"Building '{b.name}' ImageID '{b.image_id}' must be 4 chars."))
        if b.image_id in seen_imgs:
            issues.append(ValidationIssue("warning", f"ImageID '{b.image_id}' is shared by multiple assets."))
        seen_imgs.add(b.image_id)

        if b.kind == "lair" and not b.spawn_types:
            issues.append(ValidationIssue("warning", f"Lair '{b.name}' has no spawn_types configured."))
        if b.kind == "guild" and not b.produces:
            issues.append(ValidationIssue("warning", f"Guild '{b.name}' has no produces hero configured."))

    for u in project.units:
        if len(u.id) != 4:
            issues.append(ValidationIssue("error", f"Unit '{u.name}' ID '{u.id}' must be 4 characters."))
        if u.id in seen_ids:
            issues.append(ValidationIssue("error", f"Duplicate Unit ID '{u.id}'."))
        seen_ids.add(u.id)

        if not _IDENT_RE.match(u.name):
            issues.append(ValidationIssue("error", f"Unit GPL Name '{u.name}' is not a valid identifier."))
        if u.name.lower() in seen_names:
            issues.append(ValidationIssue("error", f"Duplicate GPL Name '{u.name}'."))
        seen_names.add(u.name.lower())

        if len(u.image_id) != 4:
            issues.append(ValidationIssue("error", f"Unit '{u.name}' ImageID '{u.image_id}' must be 4 chars."))
        seen_imgs.add(u.image_id)

    bldg_names = {b.name for b in project.buildings}
    unit_names = {u.name for u in project.units}
    for it in project.items:
        if not _IDENT_RE.match(it.name):
            issues.append(ValidationIssue("error", f"Item GPL Name '{it.name}' is not a valid identifier."))
        if it.name.lower() in seen_names:
            issues.append(ValidationIssue("error", f"Duplicate GPL Name '{it.name}'."))
        seen_names.add(it.name.lower())
        if it.name in seen_ids:
            issues.append(ValidationIssue("error", f"Duplicate Unit ID '{it.name}'."))
        seen_ids.add(it.name)

        if len(it.image_id) != 4:
            issues.append(ValidationIssue("error", f"Item '{it.name}' ImageID '{it.image_id}' must be 4 chars."))
        if it.image_id in seen_imgs:
            issues.append(ValidationIssue("warning", f"ImageID '{it.image_id}' is shared by multiple assets."))
        seen_imgs.add(it.image_id)

        if it.can_drop_item not in (0, 1, 2):
            issues.append(ValidationIssue("error", f"Item '{it.name}' can_drop_item must be 0, 1, or 2."))
        for bonus in it.bonuses:
            if bonus.stat not in ITEM_BONUSES:
                issues.append(ValidationIssue("error", f"Item '{it.name}' has unknown bonus '{bonus.stat}'."))
        if it.placement_mode == "building" and it.placement_target not in bldg_names:
            issues.append(
                ValidationIssue(
                    "warning",
                    f"Item '{it.name}' targets building '{it.placement_target}' which is not in project buildings.",
                )
            )
        if it.placement_mode == "unit" and it.placement_target not in unit_names:
            issues.append(
                ValidationIssue(
                    "warning",
                    f"Item '{it.name}' targets unit '{it.placement_target}' which is not in project units.",
                )
            )

    seen_override_ids: set[str] = set()
    for eff in project.effects:
        if eff.kind not in EFFECT_KINDS:
            issues.append(ValidationIssue("error", f"Effect '{eff.name}' has invalid kind '{eff.kind}'."))
        if eff.anchor_mode not in EFFECT_ANCHOR_MODES:
            issues.append(
                ValidationIssue("error", f"Effect '{eff.name}' has invalid anchor_mode '{eff.anchor_mode}'.")
            )
        if len(eff.id) != 4:
            issues.append(ValidationIssue("error", f"Effect '{eff.name}' ID '{eff.id}' must be 4 characters."))
        elif eff.delivery_mode == "slot_override":
            if eff.id in seen_override_ids:
                issues.append(ValidationIssue("error", f"Duplicate slot-override Effect ID '{eff.id}'."))
            seen_override_ids.add(eff.id)
        else:
            if eff.id in seen_ids:
                issues.append(ValidationIssue("error", f"Duplicate Unit/Effect ID '{eff.id}'."))
            seen_ids.add(eff.id)

        if not _IDENT_RE.match(eff.name):
            issues.append(ValidationIssue("error", f"Effect GPL/XML Name '{eff.name}' is not a valid identifier."))
        elif eff.delivery_mode != "slot_override":
            if eff.name.lower() in seen_names:
                issues.append(ValidationIssue("error", f"Duplicate GPL Name '{eff.name}'."))
            seen_names.add(eff.name.lower())

        if len(eff.image_id) != 4:
            issues.append(ValidationIssue("error", f"Effect '{eff.name}' ImageID '{eff.image_id}' must be 4 chars."))
        if eff.image_id in seen_imgs:
            issues.append(ValidationIssue("warning", f"ImageID '{eff.image_id}' is shared by multiple assets."))
        seen_imgs.add(eff.image_id)

    overlay_names = {e.name for e in project.effects if e.kind == "overlay"}
    projectile_names = {e.name for e in project.effects if e.kind == "projectile"}
    seen_sov_slots: set[str] = set()

    for sp in project.spells:
        if sp.kind not in SPELL_KINDS:
            issues.append(ValidationIssue("error", f"Spell '{sp.name}' has invalid kind '{sp.kind}'."))
        if sp.effect_mode not in SPELL_EFFECT_MODES:
            issues.append(
                ValidationIssue("error", f"Spell '{sp.name}' has invalid effect_mode '{sp.effect_mode}'.")
            )
        if not _IDENT_RE.match(sp.name):
            issues.append(ValidationIssue("error", f"Spell GPL Name '{sp.name}' is not a valid identifier."))
        if sp.name.lower() in seen_names:
            issues.append(ValidationIssue("error", f"Duplicate GPL Name '{sp.name}'."))
        seen_names.add(sp.name.lower())

        if sp.kind == "action":
            if len(sp.id) != 4:
                issues.append(ValidationIssue("error", f"Spell '{sp.name}' ID '{sp.id}' must be 4 characters."))
            if sp.id in seen_ids:
                issues.append(ValidationIssue("error", f"Duplicate Action/Unit ID '{sp.id}'."))
            seen_ids.add(sp.id)
        elif sp.kind == "sovereign_override":
            if not sp.sovereign_slot:
                issues.append(
                    ValidationIssue("error", f"Sovereign override '{sp.name}' must specify a sovereign_slot.")
                )
            elif sp.sovereign_slot in seen_sov_slots:
                issues.append(
                    ValidationIssue("error", f"Duplicate sovereign_slot override '{sp.sovereign_slot}'.")
                )
            seen_sov_slots.add(sp.sovereign_slot)

        if sp.effect_mode == "buff" and sp.buff_stat not in SPELL_BUFF_STATS:
            issues.append(ValidationIssue("error", f"Spell '{sp.name}' has unknown buff_stat '{sp.buff_stat}'."))
        if sp.projectile_name and sp.projectile_name not in projectile_names:
            issues.append(
                ValidationIssue(
                    "warning",
                    f"Spell '{sp.name}' projectile '{sp.projectile_name}' is not in project effects (assuming stock Majesty projectile).",
                )
            )
        if sp.overlay_name and sp.overlay_name not in overlay_names:
            issues.append(
                ValidationIssue(
                    "warning",
                    f"Spell '{sp.name}' overlay '{sp.overlay_name}' is not in project effects (assuming stock Majesty overlay).",
                )
            )

    ql = project.quest_logic
    for idx, r in enumerate(ql.restrictions, start=1):
        if r.mode not in RESTRICTION_MODES:
            issues.append(
                ValidationIssue("error", f"Restriction #{idx} has invalid mode '{r.mode}'.")
            )
        if not _IDENT_RE.match(r.unit_name):
            issues.append(
                ValidationIssue(
                    "error", f"Restriction #{idx} unit_name '{r.unit_name}' is not a valid identifier."
                )
            )
        if r.mode == "limit" and r.limit < 0:
            issues.append(
                ValidationIssue("error", f"Restriction #{idx} limit must be >= 0 (got {r.limit}).")
            )

    for idx, w in enumerate(ql.waves, start=1):
        if not _IDENT_RE.match(w.name):
            issues.append(
                ValidationIssue("error", f"Wave #{idx} name '{w.name}' is not a valid identifier.")
            )
        if w.delay_ms < 0:
            issues.append(ValidationIssue("error", f"Wave '{w.name}' delay_ms must be >= 0."))
        if w.repeat_interval_ms < 0:
            issues.append(ValidationIssue("error", f"Wave '{w.name}' repeat_interval_ms must be >= 0."))
        if w.count < 0:
            issues.append(ValidationIssue("error", f"Wave '{w.name}' count must be >= 0."))
        if w.min_dist > w.max_dist:
            issues.append(
                ValidationIssue(
                    "error",
                    f"Wave '{w.name}' min_dist ({w.min_dist}) cannot exceed max_dist ({w.max_dist}).",
                )
            )
        if w.unit_name and not _IDENT_RE.match(w.unit_name):
            issues.append(
                ValidationIssue(
                    "error", f"Wave '{w.name}' unit_name '{w.unit_name}' is not a valid identifier."
                )
            )

    for idx, obj in enumerate(ql.objectives, start=1):
        if obj.kind not in OBJECTIVE_KINDS:
            issues.append(
                ValidationIssue("error", f"Objective #{idx} has invalid kind '{obj.kind}'.")
            )
        if obj.kind == "survive_days" and obj.days < 1:
            issues.append(
                ValidationIssue("error", f"Objective #{idx} (survive_days) days must be >= 1.")
            )
        if obj.kind == "gold_threshold" and obj.gold_amount < 1:
            issues.append(
                ValidationIssue("error", f"Objective #{idx} (gold_threshold) gold_amount must be >= 1.")
            )
        if obj.check_interval_ms < 500:
            issues.append(
                ValidationIssue(
                    "error", f"Objective #{idx} check_interval_ms must be >= 500 (got {obj.check_interval_ms})."
                )
            )

    return issues
