"""AT-01 and AT-02 domain and catalog evidence."""

import json
from dataclasses import replace

import pytest

from sentinel.domain import (
    CATALOG,
    SCENARIOS,
    ActionCategory,
    ActionId,
    ActionStep,
    EntityKind,
    EntityRef,
    FactId,
    FactKey,
    Literal,
    Observation,
    ObservedState,
    StaleObservationError,
    TruthValue,
    WorldState,
    to_json,
)
from sentinel.domain.catalog import FactTemplate

HOST = EntityRef(EntityKind.HOST, "test.host")
ISOLATED = FactKey(FactId.HOST_ISOLATED, (HOST,))


@pytest.mark.parametrize("value", list(TruthValue))
@pytest.mark.parametrize("positive", [True, False])
def test_at01_literals_require_a_known_matching_value(value, positive):
    state = ObservedState().observe(Observation(ISOLATED, value, "probe", "one", 0, 0))
    expected = TruthValue.TRUE if positive else TruthValue.FALSE
    assert Literal(ISOLATED, positive).is_satisfied_by(state) == (value is expected)
    assert not Literal(ISOLATED, False).is_satisfied_by(ObservedState())


def test_at01_world_and_observations_do_not_share_state():
    original = {ISOLATED: True}
    world = WorldState(original)
    observed = ObservedState()
    original[ISOLATED] = False
    assert world.value(ISOLATED) is True
    assert observed.value(ISOLATED) is TruthValue.UNKNOWN
    predicted = observed.project((Literal(ISOLATED, False),), step_id="step", at=0)
    assert predicted.value(ISOLATED) is TruthValue.FALSE
    assert observed.value(ISOLATED) is TruthValue.UNKNOWN
    assert world.value(ISOLATED) is True
    with pytest.raises(TypeError):
        world.facts[ISOLATED] = False
    with pytest.raises(TypeError):
        predicted.evidence[ISOLATED] = ()


def test_at01_observation_freshness_uses_source_time_and_conflicts_reconcile():
    first = Observation(ISOLATED, TruthValue.TRUE, "probe-a", "one", 5, 6)
    conflict = Observation(ISOLATED, TruthValue.FALSE, "probe-b", "two", 5, 7)
    stale = Observation(ISOLATED, TruthValue.TRUE, "probe-c", "three", 4, 9)
    correction = Observation(ISOLATED, TruthValue.FALSE, "probe-c", "four", 8, 10)
    state = ObservedState().observe(first)
    assert state.observe(first) is state
    with pytest.raises(StaleObservationError):
        state.observe(stale)
    disputed = state.observe(conflict)
    assert disputed.value(ISOLATED) is TruthValue.UNKNOWN
    assert len(disputed.evidence[ISOLATED]) == 2
    assert to_json(disputed) == to_json(ObservedState().observe(conflict).observe(first))
    assert disputed.observe(correction).value(ISOLATED) is TruthValue.FALSE
    assert state.value(ISOLATED) is TruthValue.TRUE


def test_at01_rejects_invalid_bindings_foreign_states_and_plain_authority_facts():
    alarm = EntityRef(EntityKind.ALARM, "test.alarm")
    assert {fact.value for fact in FactId} >= {f"F{i}" for i in range(1, 18)}
    with pytest.raises(ValueError, match="Incorrect entity bindings"):
        FactKey(FactId.HOST_ISOLATED, (alarm,))
    with pytest.raises(ValueError, match="Incorrect entity bindings"):
        FactKey(FactId.HOST_ISOLATED)
    with pytest.raises(ValueError, match="authority evidence"):
        FactKey(FactId.HUMAN_APPROVAL)
    with pytest.raises(ValueError, match="authority evidence"):
        FactKey(FactId.ADMIN_PERMISSION)
    foreign = ObservedState().observe(Observation(ISOLATED, TruthValue.TRUE, "probe", "one", 0, 0))
    with pytest.raises(ValueError, match="Out-of-scope"):
        SCENARIOS["S1"].check_observed(foreign, at=0)


@pytest.mark.parametrize(
    ("action_id", "adds", "deletes", "cost", "duration"),
    [
        ("A1", ["F2"], [], 2, 2),
        ("A2", ["F3"], [], 3, 3),
        ("A3", ["F4"], [], 3, 3),
        ("A4", ["F8"], [], 5, 5),
        ("A5", [], ["F6"], 8, 3),
        ("A6", ["F7"], [], 10, 5),
        ("A7", ["F9"], [], 4, 3),
        ("A8", ["F10"], [], 20, 4),
        ("A9", ["F12"], [], 12, 3),
        ("A10", ["F13"], [], 7, 8),
        ("A11", ["F15"], [], 15, 6),
        ("A12", [], [], 6, 10),
        ("A13", ["F17"], [], 2, 2),
        ("A14", ["F16"], [], 2, 1),
    ],
)
def test_at02_original_effects_and_nominal_values(action_id, adds, deletes, cost, duration):
    spec = CATALOG[action_id]
    parameters = {}
    for parameter in spec.parameters:
        if parameter.value_type is EntityRef:
            parameters[parameter.name] = EntityRef(parameter.entity_kinds[0], parameter.name)
        elif parameter.value_type is ActionCategory:
            parameters[parameter.name] = ActionCategory.ISOLATE_ENDPOINT
        else:
            parameters[parameter.name] = "request"
    effects = spec.effects(parameters)
    assert [effect.fact.predicate for effect in effects if effect.positive] == adds
    assert [effect.fact.predicate for effect in effects if not effect.positive] == deletes
    assert (spec.nominal_cost, spec.nominal_duration) == (cost, duration)
    assert all(parameter.accepts(parameters[parameter.name]) for parameter in spec.parameters)


def test_at02_serialization_is_stable_and_extensions_are_distinct():
    assert json.loads(to_json(ObservedState())) == {"evidence": [], "revision": 0}
    assert to_json(ActionStep("one", "A1", {"b": True, "a": HOST})) == to_json(
        ActionStep("one", "A1", {"a": HOST, "b": True})
    )
    catalog = json.loads(to_json(CATALOG))
    assert set(catalog) == {f"A{i}" for i in range(1, 15)} | {ActionId.CLOSE_FALSE_POSITIVE}
    assert catalog["A1"]["parameters"][0]["value_type"].endswith(".EntityRef")
    assert json.loads(to_json(SCENARIOS["S8"]))["scenario_id"] == "S8"


def test_at02_catalog_rejects_malformed_effects_and_authority_fact_aliases():
    isolation = CATALOG["A8"]
    with pytest.raises(ValueError, match="explicit add and delete"):
        replace(isolation, add_effects=(FactTemplate("F10", "host", False),))
    with pytest.raises(ValueError, match="Invalid catalog binding"):
        replace(isolation, add_effects=(FactTemplate(FactId.HUMAN_APPROVAL),))
    with pytest.raises(ValueError, match="both add and delete"):
        conflict = replace(isolation, delete_effects=isolation.add_effects)
        conflict.effects({"host": HOST})
