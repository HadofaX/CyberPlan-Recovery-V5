"""Grounded facts, evidence snapshots, and plan input records."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, is_dataclass, replace
from enum import StrEnum
from types import MappingProxyType
from typing import Any


class EntityKind(StrEnum):
    ALARM = "alarm"
    ACCOUNT = "account"
    SESSION = "session"
    HOST = "host"
    IP = "ip"
    SERVICE = "service"


@dataclass(frozen=True, order=True)
class EntityRef:
    kind: EntityKind
    entity_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.kind, EntityKind) or not isinstance(self.entity_id, str):
            raise ValueError("An entity requires a typed kind and a string identifier")
        if not self.entity_id or self.entity_id.strip() != self.entity_id:
            raise ValueError("An entity requires a nonempty, trimmed identifier")


class FactId(StrEnum):
    ALARM_RECEIVED = "F1"
    ALARM_VERIFIED = "F2"
    USER_IDENTIFIED = "F3"
    SUSPICIOUS_SESSION_FOUND = "F4"
    ADMIN_PERMISSION = "F5"
    SESSION_ACTIVE = "F6"
    ACCOUNT_RESET = "F7"
    MFA_CONFIRMED = "F8"
    HOST_IDENTIFIED = "F9"
    HOST_ISOLATED = "F10"
    MALICIOUS_IP_KNOWN = "F11"
    IP_BLOCKED = "F12"
    EVIDENCE_COLLECTED = "F13"
    HUMAN_APPROVAL = "F14"
    SERVICE_AVAILABLE = "F15"
    INCIDENT_CONTAINED = "F16"
    INCIDENT_LOGGED = "F17"
    FALSE_POSITIVE_CONFIRMED = "sentinel.false_positive_confirmed"
    INCIDENT_CLOSED = "sentinel.incident_closed"
    SERVICE_ACCESS_RESTRICTED = "sentinel.service_access_restricted"


F = FactId
K = EntityKind
FACT_BINDINGS = MappingProxyType(
    {
        F.ALARM_RECEIVED: (K.ALARM,),
        F.ALARM_VERIFIED: (K.ALARM,),
        F.USER_IDENTIFIED: (K.ACCOUNT,),
        F.SUSPICIOUS_SESSION_FOUND: (K.SESSION,),
        F.SESSION_ACTIVE: (K.SESSION,),
        F.ACCOUNT_RESET: (K.ACCOUNT,),
        F.MFA_CONFIRMED: (K.ACCOUNT,),
        F.HOST_IDENTIFIED: (K.HOST,),
        F.HOST_ISOLATED: (K.HOST,),
        F.MALICIOUS_IP_KNOWN: (K.IP,),
        F.IP_BLOCKED: (K.IP,),
        F.EVIDENCE_COLLECTED: (K.HOST,),
        F.SERVICE_AVAILABLE: (K.SERVICE,),
        F.INCIDENT_CONTAINED: (),
        F.INCIDENT_LOGGED: (),
        F.FALSE_POSITIVE_CONFIRMED: (),
        F.INCIDENT_CLOSED: (),
        F.SERVICE_ACCESS_RESTRICTED: (K.SERVICE,),
    }
)


@dataclass(frozen=True, order=True)
class FactKey:
    predicate: FactId
    entities: tuple[EntityRef, ...] = ()

    def __post_init__(self) -> None:
        predicate = FactId(self.predicate)
        object.__setattr__(self, "predicate", predicate)
        object.__setattr__(self, "entities", tuple(self.entities))
        if predicate not in FACT_BINDINGS:
            raise ValueError(f"{predicate} requires scoped authority evidence")
        if any(not isinstance(entity, EntityRef) for entity in self.entities):
            raise ValueError(f"Expected entity references for {predicate}")
        if tuple(entity.kind for entity in self.entities) != FACT_BINDINGS[predicate]:
            raise ValueError(f"Incorrect entity bindings for {predicate}")


class TruthValue(StrEnum):
    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Literal:
    fact: FactKey
    positive: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.fact, FactKey) or type(self.positive) is not bool:
            raise ValueError("A literal requires a fact key and a Boolean polarity")

    @property
    def required_value(self) -> TruthValue:
        return TruthValue.TRUE if self.positive else TruthValue.FALSE

    def is_satisfied_by(self, state: "ObservedState") -> bool:
        return state.value(self.fact) is self.required_value


@dataclass(frozen=True)
class WorldState:
    facts: Mapping[FactKey, bool]

    def __post_init__(self) -> None:
        if any(
            not isinstance(key, FactKey) or type(value) is not bool
            for key, value in self.facts.items()
        ):
            raise ValueError("World facts must be grounded and Boolean")
        object.__setattr__(self, "facts", MappingProxyType(dict(self.facts)))

    def value(self, fact: FactKey) -> bool:
        return self.facts[fact]


@dataclass(frozen=True)
class Observation:
    fact: FactKey
    value: TruthValue
    source: str
    event_id: str
    observed_at: int
    delivered_at: int

    def __post_init__(self) -> None:
        if not isinstance(self.fact, FactKey) or not isinstance(self.value, TruthValue):
            raise ValueError("Expected a grounded observation with a three-valued truth")
        if not all(isinstance(value, str) and value for value in (self.source, self.event_id)):
            raise ValueError("Observation source and event identifiers are required")
        if not 0 <= self.observed_at <= self.delivered_at:
            raise ValueError("An observation cannot be delivered before it is observed")


class StaleObservationError(ValueError):
    """The source timestamp predates evidence already held for the fact."""


@dataclass(frozen=True)
class ObservedState:
    evidence: Mapping[FactKey, tuple[Observation, ...]] = field(default_factory=dict)
    revision: int = 0

    def __post_init__(self) -> None:
        evidence = {}
        for fact, records in self.evidence.items():
            records = tuple(sorted(records, key=lambda obs: (obs.source, obs.event_id)))
            if not records or any(record.fact != fact for record in records):
                raise ValueError("Observation records must match their fact key")
            if len({obs.observed_at for obs in records}) != 1:
                raise ValueError("An evidence set must contain only the newest source time")
            if len({(obs.source, obs.event_id) for obs in records}) != len(records):
                raise ValueError("An evidence set cannot repeat an observation identity")
            evidence[fact] = records
        object.__setattr__(self, "evidence", MappingProxyType(evidence))

    def value(self, fact: FactKey) -> TruthValue:
        values = {observation.value for observation in self.evidence.get(fact, ())}
        return values.pop() if len(values) == 1 else TruthValue.UNKNOWN

    def observe(self, observation: Observation) -> "ObservedState":
        current = self.evidence.get(observation.fact, ())
        if current and observation.observed_at < current[0].observed_at:
            raise StaleObservationError(f"Older evidence for {observation.fact.predicate}")
        if current and observation.observed_at == current[0].observed_at:
            for existing in current:
                if (existing.source, existing.event_id) == (
                    observation.source,
                    observation.event_id,
                ):
                    if existing == observation:
                        return self
                    raise ValueError("Observation identity reused with different evidence")
            newest = (*current, observation)
        else:
            newest = (observation,)
        return replace(
            self, evidence={**self.evidence, observation.fact: newest}, revision=self.revision + 1
        )

    def project(self, effects: tuple[Literal, ...], *, step_id: str, at: int) -> "ObservedState":
        """Build a symbolic branch. Projected effects are predictions, not delivered evidence."""
        if not effects:
            return self
        updates = {
            literal.fact: (
                Observation(
                    literal.fact, literal.required_value, "symbolic_projection", step_id, at, at
                ),
            )
            for literal in effects
        }
        return replace(self, evidence={**self.evidence, **updates}, revision=self.revision + 1)


def _freeze_parameters(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze_parameters(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_parameters(item) for item in value)
    return value


@dataclass(frozen=True)
class ActionStep:
    step_id: str
    action_id: str
    parameters: Mapping[str, object] = field(default_factory=dict)
    approval_request_id: str | None = None

    def __post_init__(self) -> None:
        if not self.step_id:
            raise ValueError("A step requires an identifier")
        object.__setattr__(self, "parameters", _freeze_parameters(self.parameters))


@dataclass(frozen=True)
class PlanRevision:
    plan_id: str
    steps: tuple[ActionStep, ...]
    revision: int = 0
    source: str = "fixture"
    parent_revision: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "steps", tuple(self.steps))
        if not self.plan_id or not self.source or self.revision < 0:
            raise ValueError("A plan requires identity, provenance, and a nonnegative revision")
        if self.parent_revision is not None and not 0 <= self.parent_revision < self.revision:
            raise ValueError("Parent revision must precede the current revision")
        if len({step.step_id for step in self.steps}) != len(self.steps):
            raise ValueError("Step identifiers must be unique within a plan revision")


def _grounded_pairs(value: Mapping) -> list:
    pairs = [[_json_data(key), _json_data(item)] for key, item in value.items()]
    return sorted(pairs, key=lambda pair: json.dumps(pair[0], sort_keys=True))


def _json_data(value: Any) -> Any:
    if isinstance(value, type):
        return f"{value.__module__}.{value.__qualname__}"
    if isinstance(value, WorldState):
        return {"facts": _grounded_pairs(value.facts)}
    if isinstance(value, ObservedState):
        return {"evidence": _grounded_pairs(value.evidence), "revision": value.revision}
    if is_dataclass(value):
        return {item.name: _json_data(getattr(value, item.name)) for item in fields(value)}
    if isinstance(value, Mapping):
        if all(isinstance(key, str) for key in value):
            return {key: _json_data(item) for key, item in value.items()}
        return _grounded_pairs(value)
    if isinstance(value, (set, frozenset)):
        items = [_json_data(item) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
    if isinstance(value, (list, tuple)):
        return [_json_data(item) for item in value]
    return value


def to_json(record: object) -> str:
    """Serialize record values deterministically, including mappings keyed by grounded facts."""
    return json.dumps(_json_data(record), sort_keys=True, separators=(",", ":"), allow_nan=False)
