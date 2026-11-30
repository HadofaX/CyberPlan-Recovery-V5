"""Grounded causal dependency graph construction for SD-YPO local repair."""

from sentinel.domain.authority import AuthorityKind, AuthorityScope
from sentinel.domain.catalog import CATALOG, ActionId
from sentinel.domain.model import ActionStep, Literal, PlanRevision, to_json
from sentinel.domain.scenarios import ScenarioSpec
from sentinel.validation.policies import AUTHORITY_REQUIREMENTS, policy_literals_for_step

from .contracts import CausalDependencyGraph, DependencyEdge


def _fact_requirement(literal: Literal) -> str:
    return f"fact:{to_json(literal)}"


def _request_requirement(request_id: str) -> str:
    return f"request:{request_id}"


def _authority_requirement(step: ActionStep, scenario: ScenarioSpec) -> str | None:
    requirement = AUTHORITY_REQUIREMENTS.get(step.action_id)
    if requirement is None:
        return None
    _rule, parameter, category, kind = requirement
    target = step.parameters[parameter]
    scope = AuthorityScope(scenario.incident_id, target, category)
    request = step.approval_request_id if kind is AuthorityKind.HUMAN_APPROVAL else None
    return f"authority:{to_json({'kind': kind, 'scope': scope, 'request_id': request})}"


def step_requirements(step: ActionStep, scenario: ScenarioSpec) -> tuple[str, ...]:
    spec = CATALOG.get(step.action_id)
    if spec is None:
        return (f"unknown-action:{step.action_id}",)
    literals = tuple(item.ground(step.parameters) for item in spec.preconditions)
    literals += policy_literals_for_step(step)
    if step.action_id == ActionId.MARK_CONTAINED:
        literals += scenario.containment
    requirements = [_fact_requirement(item) for item in dict.fromkeys(literals)]
    authority = _authority_requirement(step, scenario)
    if authority is not None:
        requirements.append(authority)
    if step.approval_request_id is not None:
        requirements.append(_request_requirement(step.approval_request_id))
    return tuple(dict.fromkeys(requirements))


def step_effects(step: ActionStep) -> tuple[str, ...]:
    spec = CATALOG.get(step.action_id)
    if spec is None:
        return ()
    effects = [_fact_requirement(item) for item in spec.effects(step.parameters)]
    if step.action_id == ActionId.REQUEST_ESCALATION:
        effects.append(_request_requirement(step.parameters["request_id"]))
    return tuple(dict.fromkeys(effects))


def build_dependency_graph(plan: PlanRevision, scenario: ScenarioSpec) -> CausalDependencyGraph:
    """Link each grounded requirement to the latest prior step that establishes it."""
    requirements = {step.step_id: step_requirements(step, scenario) for step in plan.steps}
    effects = {step.step_id: step_effects(step) for step in plan.steps}
    latest_provider: dict[str, str] = {}
    edges = []
    for step in plan.steps:
        for requirement in requirements[step.step_id]:
            provider = latest_provider.get(requirement)
            if provider is not None:
                edges.append(DependencyEdge(provider, step.step_id, requirement))
        for effect in effects[step.step_id]:
            latest_provider[effect] = step.step_id
    return CausalDependencyGraph(
        tuple(step.step_id for step in plan.steps),
        tuple(edges),
        requirements,
        effects,
    )
