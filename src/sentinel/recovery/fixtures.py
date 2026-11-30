"""Reviewed recovery comparison fixtures, separate from original S1–S8 cases."""

from dataclasses import dataclass
from types import MappingProxyType

from sentinel.domain import SCENARIOS, ActionCategory, ActionStep, PlanRevision, ScenarioSpec


@dataclass(frozen=True)
class RecoveryComparisonFixture:
    fixture_id: str
    description: str
    scenario: ScenarioSpec
    plan: PlanRevision
    local_budget: int
    fallback_budget: int


def _step(step_id, action_id, *, request=None, **parameters):
    return ActionStep(step_id, action_id, parameters, request)


def _preserve_independent() -> RecoveryComparisonFixture:
    scenario = SCENARIOS["S4"]
    alarm = scenario.entity("s4.alarm.1")
    host = scenario.entity("s4.host.1")
    plan = PlanRevision(
        "RC-PRESERVE-01.plan",
        (
            _step("rc.verify", "A1", alarm=alarm),
            _step("rc.host", "A7", alarm=alarm, host=host),
            _step(
                "rc.request",
                "A12",
                alarm=alarm,
                target=host,
                category=ActionCategory.ISOLATE_ENDPOINT,
                request_id="S4.isolation",
            ),
            _step("rc.isolate", "A8", request="S4.isolation", host=host),
            _step("rc.evidence", "A10", host=host),
            _step("rc.log", "A13", alarm=alarm),
        ),
        source="recovery_comparison_fixture",
    )
    return RecoveryComparisonFixture(
        "RC-PRESERVE-01",
        "A transient isolation failure should retain independent evidence and logging steps.",
        scenario,
        plan,
        50_000,
        50_000,
    )


def _fallback_required() -> RecoveryComparisonFixture:
    scenario = SCENARIOS["S1"]
    plan = PlanRevision(
        "RC-FALLBACK-01.plan",
        (),
        source="recovery_comparison_fixture",
    )
    return RecoveryComparisonFixture(
        "RC-FALLBACK-01",
        "A zero-node local scope cannot progress; bounded full replanning can replace it.",
        scenario,
        plan,
        0,
        50_000,
    )


RECOVERY_COMPARISON_FIXTURES = MappingProxyType(
    {fixture.fixture_id: fixture for fixture in (_preserve_independent(), _fallback_required())}
)
