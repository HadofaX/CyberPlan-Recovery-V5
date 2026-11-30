"""Deterministic action grounding constrained by explicit scenario relationships."""

from collections.abc import Mapping
from itertools import product

from sentinel.domain.authority import ActionCategory
from sentinel.domain.catalog import CATALOG, ActionId, ActionSpec
from sentinel.domain.model import ActionStep, EntityKind, EntityRef, PlanRevision, to_json
from sentinel.domain.scenarios import RelationKind, ScenarioSpec


def _action_number(action_id: str) -> tuple[int, str]:
    if action_id.startswith("A") and action_id[1:].isdigit():
        return int(action_id[1:]), ""
    return 10_000, action_id


def _request_id(scenario: ScenarioSpec, category: ActionCategory) -> str:
    suffix = {
        ActionCategory.ISOLATE_ENDPOINT: "isolation",
        ActionCategory.RESTORE_SERVICE: "restore",
        ActionCategory.REINSTATE_ENDPOINT: "reinstate",
    }[category]
    return f"{scenario.scenario_id}.{suffix}"


def _related(parameters: dict[str, object], scenario: ScenarioSpec) -> bool:
    checks = (
        ("alarm", "account", RelationKind.ALARM_ACCOUNT),
        ("account", "session", RelationKind.ACCOUNT_SESSION),
        ("alarm", "host", RelationKind.ALARM_HOST),
        ("alarm", "service", RelationKind.ALARM_SERVICE),
    )
    return all(
        left not in parameters
        or right not in parameters
        or scenario.related(kind, parameters[left], parameters[right])
        for left, right, kind in checks
    )


def _values(spec: ActionSpec, scenario: ScenarioSpec) -> list[tuple[object, ...]]:
    choices = []
    for parameter in spec.parameters:
        if parameter.value_type is EntityRef:
            choices.append(
                tuple(
                    sorted(
                        (
                            entity
                            for entity in scenario.entities
                            if entity.kind in parameter.entity_kinds
                        ),
                        key=lambda entity: (entity.kind.value, entity.entity_id),
                    )
                )
            )
        elif parameter.value_type is ActionCategory:
            choices.append(
                tuple(
                    category
                    for category in (
                        ActionCategory.ISOLATE_ENDPOINT,
                        ActionCategory.RESTORE_SERVICE,
                    )
                )
            )
        elif parameter.name == "request_id":
            choices.append(("",))
        else:
            choices.append(())
    return list(product(*choices)) if choices else [()]


def ground_actions(
    scenario: ScenarioSpec, catalog: Mapping[str, ActionSpec] = CATALOG
) -> tuple[ActionStep, ...]:
    """Ground the catalog in numeric action order and stable entity-binding order."""
    grounded = []
    for action_id, spec in sorted(catalog.items(), key=lambda item: _action_number(item[0])):
        for values in _values(spec, scenario):
            parameters = dict(zip((item.name for item in spec.parameters), values, strict=True))
            if not _related(parameters, scenario):
                continue
            if action_id == ActionId.REQUEST_ESCALATION:
                target = parameters["target"]
                category = parameters["category"]
                expected = {
                    ActionCategory.ISOLATE_ENDPOINT: EntityKind.HOST,
                    ActionCategory.RESTORE_SERVICE: EntityKind.SERVICE,
                }[category]
                if target.kind is not expected:
                    continue
                parameters["request_id"] = _request_id(scenario, category)
            approval = None
            if action_id == ActionId.ISOLATE_HOST:
                approval = _request_id(scenario, ActionCategory.ISOLATE_ENDPOINT)
            elif action_id == ActionId.RESTORE_SERVICE:
                approval = _request_id(scenario, ActionCategory.RESTORE_SERVICE)
            binding = ",".join(
                value.entity_id if isinstance(value, EntityRef) else str(value)
                for value in parameters.values()
            )
            grounded.append(
                ActionStep(f"candidate:{action_id}:{binding}", action_id, parameters, approval)
            )
    return tuple(grounded)


def operation_key(step: ActionStep) -> str:
    """Return a stable identity for one fully grounded operation."""
    return to_json(
        {
            "action_id": step.action_id,
            "parameters": step.parameters,
            "approval_request_id": step.approval_request_id,
        }
    )


def stable_plan(plan_id: str, steps: tuple[ActionStep, ...], *, source: str) -> PlanRevision:
    stable = tuple(
        ActionStep(
            f"{plan_id}.step.{index:04d}",
            step.action_id,
            step.parameters,
            step.approval_request_id,
        )
        for index, step in enumerate(steps, start=1)
    )
    return PlanRevision(plan_id, stable, source=source)
