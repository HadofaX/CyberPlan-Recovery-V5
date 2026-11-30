"""Actual AB0–AB5 pre-execution component combinations."""

from dataclasses import dataclass
from enum import StrEnum

from sentinel.domain.authority import ActionCategory, AuthorityKind, AuthorityScope
from sentinel.domain.catalog import CATALOG, ActionId
from sentinel.domain.model import EntityRef, PlanRevision, TruthValue
from sentinel.domain.scenarios import ScenarioSpec


class AblationId(StrEnum):
    AB0 = "AB0"
    AB1 = "AB1"
    AB2 = "AB2"
    AB3 = "AB3"
    AB4 = "AB4"
    AB5 = "AB5"


@dataclass(frozen=True)
class AblationPreflight:
    ablation_id: AblationId
    accepted: bool
    components: tuple[str, ...]
    findings: tuple[str, ...]


COMPONENTS = {
    AblationId.AB0: (),
    AblationId.AB1: ("tool_name_validation",),
    AblationId.AB2: ("tool_name_validation", "catalog_precondition_validation"),
    AblationId.AB3: (
        "tool_name_validation",
        "catalog_precondition_validation",
        "full_replanning",
    ),
    AblationId.AB4: (
        "tool_name_validation",
        "catalog_precondition_validation",
        "local_repair",
    ),
    AblationId.AB5: (
        "tool_name_validation",
        "catalog_precondition_validation",
        "local_repair",
        "pre_execution_human_approval_gate",
    ),
}


def _structural_findings(plan: PlanRevision, scenario: ScenarioSpec) -> list[str]:
    findings = []
    for step in plan.steps:
        spec = CATALOG.get(step.action_id)
        if spec is None:
            findings.append(f"unknown_tool:{step.step_id}:{step.action_id}")
            continue
        expected = {item.name: item for item in spec.parameters}
        if set(step.parameters) != set(expected):
            findings.append(f"parameter_shape:{step.step_id}")
            continue
        for name, parameter in expected.items():
            value = step.parameters[name]
            if not parameter.accepts(value) or (
                isinstance(value, EntityRef) and value not in scenario.entities
            ):
                findings.append(f"parameter_value:{step.step_id}:{name}")
    return findings


def preflight_ablation(
    ablation_id: AblationId | str,
    plan: PlanRevision,
    scenario: ScenarioSpec,
) -> AblationPreflight:
    ablation_id = AblationId(ablation_id)
    components = COMPONENTS[ablation_id]
    if ablation_id is AblationId.AB0:
        return AblationPreflight(ablation_id, True, components, ())
    findings = _structural_findings(plan, scenario)
    if findings or ablation_id is AblationId.AB1:
        return AblationPreflight(ablation_id, not findings, components, tuple(findings))

    state = scenario.initial_observed
    for step in plan.steps:
        spec = CATALOG[step.action_id]
        missing = [
            literal
            for literal in (item.ground(step.parameters) for item in spec.preconditions)
            if not literal.is_satisfied_by(state)
        ]
        if missing:
            findings.append(f"catalog_precondition:{step.step_id}")
            break
        state = state.project(spec.effects(step.parameters), step_id=step.step_id, at=0)

    if not findings and ablation_id is AblationId.AB5:
        for step in plan.steps:
            if step.action_id == ActionId.ISOLATE_HOST:
                target = step.parameters["host"]
                category = ActionCategory.ISOLATE_ENDPOINT
            elif step.action_id == ActionId.RESTORE_SERVICE:
                target = step.parameters["service"]
                category = ActionCategory.RESTORE_SERVICE
            else:
                continue
            scope = AuthorityScope(scenario.incident_id, target, category)
            value, _events = scenario.initial_authority.status(
                AuthorityKind.HUMAN_APPROVAL,
                scope,
                at=0,
                request_id=step.approval_request_id,
            )
            if value is not TruthValue.TRUE:
                findings.append(f"pre_execution_human_approval:{step.step_id}")
    return AblationPreflight(ablation_id, not findings, components, tuple(findings))
