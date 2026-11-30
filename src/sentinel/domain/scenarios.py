"""Versioned synthetic scenarios and declarations for future execution."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import product
from types import MappingProxyType

from .authority import (
    ActionCategory,
    AuthorityDecision,
    AuthorityEvent,
    AuthorityKind,
    AuthorityScope,
    AuthorityState,
)
from .catalog import ActionId
from .model import (
    FACT_BINDINGS,
    EntityRef,
    FactKey,
    Literal,
    Observation,
    ObservedState,
    TruthValue,
    WorldState,
)
from .model import EntityKind as K
from .model import FactId as F


class ToolOutcome(StrEnum):
    SUCCESS = "T0"
    TEMPORARY_FAILURE = "T1"
    PERMANENT_FAILURE = "T2"
    DELAYED_RESPONSE = "T3"
    INCOMPLETE_DATA = "T4"
    INCORRECT_STATE = "T5"
    APPROVAL_UNAVAILABLE = "T6"


class RelationKind(StrEnum):
    ALARM_ACCOUNT = "alarm_account"
    ACCOUNT_SESSION = "account_session"
    ALARM_HOST = "alarm_host"
    ALARM_SERVICE = "alarm_service"


RELATION_KINDS = MappingProxyType(
    {
        RelationKind.ALARM_ACCOUNT: (K.ALARM, K.ACCOUNT),
        RelationKind.ACCOUNT_SESSION: (K.ACCOUNT, K.SESSION),
        RelationKind.ALARM_HOST: (K.ALARM, K.HOST),
        RelationKind.ALARM_SERVICE: (K.ALARM, K.SERVICE),
    }
)


def structural_fact_universe(entities: Iterable[EntityRef]) -> tuple[FactKey, ...]:
    """Ground the public fact vocabulary without consulting a world-state snapshot."""
    scoped = tuple(entities)
    by_kind = {kind: tuple(sorted((item for item in scoped if item.kind is kind))) for kind in K}
    grounded = []
    for predicate, bindings in FACT_BINDINGS.items():
        choices = tuple(by_kind[kind] for kind in bindings)
        grounded.extend(FactKey(predicate, tuple(values)) for values in product(*choices))
    return tuple(sorted(grounded))


@dataclass(frozen=True, order=True)
class EntityRelation:
    kind: RelationKind
    left: EntityRef
    right: EntityRef

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", RelationKind(self.kind))
        if (self.left.kind, self.right.kind) != RELATION_KINDS[self.kind]:
            raise ValueError("Entity relation has incompatible endpoint kinds")


@dataclass(frozen=True)
class FaultDeclaration:
    fault_id: str
    action_id: ActionId
    target: EntityRef
    attempt_ordinal: int
    outcome: ToolOutcome
    delay_ticks: int | None = None
    reported_literal: Literal | None = None


@dataclass(frozen=True)
class ScheduledAuthority:
    delivery_at: int
    event: AuthorityEvent


@dataclass(frozen=True)
class IsolationAttempt:
    host: EntityRef
    reference: str
    applied: bool

    def __post_init__(self) -> None:
        if self.host.kind is not K.HOST or not self.reference or type(self.applied) is not bool:
            raise ValueError("Isolation evidence requires a host, reference, and applied flag")


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    version: int
    description: str
    entities: frozenset[EntityRef]
    initial_world: WorldState
    initial_observed: ObservedState
    goals: tuple[Literal, ...]
    containment: tuple[Literal, ...] = ()
    protected_hosts: frozenset[EntityRef] = frozenset()
    initial_authority: AuthorityState = AuthorityState()
    authority_issuers: Mapping[AuthorityKind, str] = field(default_factory=dict)
    scheduled_observations: tuple[Observation, ...] = ()
    scheduled_authority: tuple[ScheduledAuthority, ...] = ()
    faults: tuple[FaultDeclaration, ...] = ()
    relations: frozenset[EntityRelation] = frozenset()

    @property
    def incident_id(self) -> str:
        return self.scenario_id

    def __post_init__(self) -> None:
        object.__setattr__(self, "entities", frozenset(self.entities))
        object.__setattr__(self, "protected_hosts", frozenset(self.protected_hosts))
        object.__setattr__(self, "relations", frozenset(self.relations))
        object.__setattr__(
            self, "authority_issuers", MappingProxyType(dict(self.authority_issuers))
        )
        for name in (
            "goals",
            "containment",
            "scheduled_observations",
            "scheduled_authority",
            "faults",
        ):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if not self.scenario_id or self.version < 1:
            raise ValueError("Scenario identity and a positive version are required")
        if len({ref.entity_id for ref in self.entities}) != len(self.entities):
            raise ValueError("Entity IDs must be unique within an incident")
        if not self.protected_hosts <= self.entities or any(
            entity.kind is not K.HOST for entity in self.protected_hosts
        ):
            raise ValueError("Protected hosts must be hosts in this incident")
        if any(
            relation.left not in self.entities or relation.right not in self.entities
            for relation in self.relations
        ):
            raise ValueError("Entity relations must remain inside this incident")
        if len(set(self.authority_issuers.values())) != len(self.authority_issuers):
            raise ValueError(
                "Human approval and administrator authorization require separate issuers"
            )
        self.check_facts(self.initial_world.facts)
        self.check_facts(literal.fact for literal in (*self.goals, *self.containment))
        if self.containment and any(
            Literal(FactKey(F.SESSION_ACTIVE, (session,)), False) not in self.containment
            for session in self.entities
            if session.kind is K.SESSION
        ):
            raise ValueError("Containment must require known inactivity for every in-scope session")
        self.check_facts(observation.fact for observation in self.scheduled_observations)
        self.check_observed(self.initial_observed, at=0)
        self.check_authority(self.initial_authority, at=0)
        for scheduled in self.scheduled_authority:
            self._check_scope(scheduled.event.scope)
            if (
                scheduled.delivery_at < scheduled.event.issued_at
                or self.authority_issuers.get(scheduled.event.kind) != scheduled.event.issuer
            ):
                raise ValueError("Scheduled authority lacks valid timing or an independent issuer")
        for fault in self.faults:
            if fault.target not in self.entities or fault.attempt_ordinal < 1:
                raise ValueError("A declared fault needs an in-scope target and positive ordinal")
            if fault.reported_literal is not None:
                self.check_facts((fault.reported_literal.fact,))

    def check_facts(self, facts: Iterable[FactKey]) -> None:
        for fact in facts:
            if not all(entity in self.entities for entity in fact.entities):
                raise ValueError(f"Out-of-scope fact binding for {fact.predicate}")

    def entity(self, entity_id: str) -> EntityRef:
        for entity in self.entities:
            if entity.entity_id == entity_id:
                return entity
        raise KeyError(entity_id)

    def related(self, kind: RelationKind, left: EntityRef, right: EntityRef) -> bool:
        return EntityRelation(kind, left, right) in self.relations

    def check_observed(self, state: ObservedState, *, at: int) -> None:
        self.check_facts(state.evidence)
        if any(obs.delivered_at > at for records in state.evidence.values() for obs in records):
            raise ValueError("Snapshot contains observations not yet delivered")

    def _check_scope(self, scope: AuthorityScope) -> None:
        if scope.incident_id != self.incident_id or scope.target not in self.entities:
            raise ValueError("Authority is outside this incident")

    def check_authority(self, state: AuthorityState, *, at: int) -> None:
        for request in state.requests:
            self._check_scope(request.scope)
            if request.requested_at > at:
                raise ValueError("Snapshot contains a request that has not been issued")
        for record in state.events:
            self._check_scope(record.event.scope)
            if record.delivered_at > at:
                raise ValueError("Snapshot contains authority not yet delivered")
            state.check_event(record, self.authority_issuers)

    def accept_authority(
        self, state: AuthorityState, event: AuthorityEvent, *, at: int
    ) -> AuthorityState:
        self.check_authority(state, at=at)
        self._check_scope(event.scope)
        return state.with_event(event, at=at, issuers=self.authority_issuers)


A = ActionId
C = ActionCategory
HUMAN = AuthorityKind.HUMAN_APPROVAL
ADMIN = AuthorityKind.ADMIN_AUTHORIZATION
ISSUERS = MappingProxyType({HUMAN: "simulated-approver", ADMIN: "simulated-admin"})
LOGGED = Literal(FactKey(F.INCIDENT_LOGGED))
CONTAINED = Literal(FactKey(F.INCIDENT_CONTAINED))


def _literal(predicate: F, entity: EntityRef | None = None, *, positive: bool = True) -> Literal:
    return Literal(FactKey(predicate, () if entity is None else (entity,)), positive)


def _refs(scenario: str, *kinds: K) -> tuple[EntityRef, ...]:
    seen: dict[K, int] = {}
    result = []
    for kind in kinds:
        seen[kind] = seen.get(kind, 0) + 1
        result.append(EntityRef(kind, f"{scenario.lower()}.{kind.value}.{seen[kind]}"))
    return tuple(result)


def _grant(
    scenario: str,
    target: EntityRef,
    category: C,
    kind: AuthorityKind,
    *,
    at: int = 0,
    request_id: str | None = None,
) -> AuthorityEvent:
    return AuthorityEvent(
        f"{target.entity_id}.{category.value}.grant",
        kind,
        AuthorityDecision.GRANTED,
        ISSUERS[kind],
        AuthorityScope(scenario, target, category),
        at,
        at,
        request_id=request_id,
    )


def _case(
    sid: str,
    description: str,
    entities: tuple[EntityRef, ...],
    known: tuple[Literal, ...],
    goals: tuple[Literal, ...],
    *,
    world_only: tuple[Literal, ...] = (),
    containment: tuple[Literal, ...] = (),
    protected_hosts: tuple[EntityRef, ...] = (),
    initial_admin: tuple[AuthorityEvent, ...] = (),
    observations: tuple[Observation, ...] = (),
    authority: tuple[ScheduledAuthority, ...] = (),
    faults: tuple[FaultDeclaration, ...] = (),
    relations: tuple[EntityRelation, ...] = (),
) -> ScenarioSpec:
    truth = {}
    for predicate, binding in FACT_BINDINGS.items():
        if not binding:
            truth[FactKey(predicate)] = False
        for entity in entities:
            if binding == (entity.kind,):
                truth[FactKey(predicate, (entity,))] = False
    truth.update({literal.fact: literal.positive for literal in (*known, *world_only)})
    observed = ObservedState()
    for index, literal in enumerate(known, start=1):
        observed = observed.observe(
            Observation(
                literal.fact,
                literal.required_value,
                "scenario_setup",
                f"{sid}.initial.{index}",
                0,
                0,
            )
        )
    ledger = AuthorityState()
    for event in initial_admin:
        ledger = ledger.with_event(event, at=0, issuers=ISSUERS)
    return ScenarioSpec(
        sid,
        1,
        description,
        frozenset(entities),
        WorldState(truth),
        observed,
        (*goals, LOGGED),
        containment,
        frozenset(protected_hosts),
        ledger,
        ISSUERS,
        observations,
        authority,
        faults,
        frozenset(relations),
    )


def _s1() -> ScenarioSpec:
    sid = "S1"
    alarm, account, session = entities = _refs(sid, K.ALARM, K.ACCOUNT, K.SESSION)
    return _case(
        sid,
        "Suspicious session",
        entities,
        (_literal(F.ALARM_RECEIVED, alarm), _literal(F.SESSION_ACTIVE, session)),
        (_literal(F.SESSION_ACTIVE, session, positive=False),),
        relations=(
            EntityRelation(RelationKind.ALARM_ACCOUNT, alarm, account),
            EntityRelation(RelationKind.ACCOUNT_SESSION, account, session),
        ),
        initial_admin=(_grant(sid, session, C.TERMINATE_SESSION, ADMIN),),
    )


def _s2() -> ScenarioSpec:
    sid = "S2"
    alarm, account = entities = _refs(sid, K.ALARM, K.ACCOUNT)
    return _case(
        sid,
        "Credential compromise",
        entities,
        (_literal(F.ALARM_RECEIVED, alarm), _literal(F.USER_IDENTIFIED, account)),
        (_literal(F.ACCOUNT_RESET, account), _literal(F.MFA_CONFIRMED, account)),
        relations=(EntityRelation(RelationKind.ALARM_ACCOUNT, alarm, account),),
        initial_admin=(_grant(sid, account, C.RESET_ACCOUNT, ADMIN),),
        faults=(
            FaultDeclaration(
                "S2.mfa.delay",
                A.REQUEST_MFA,
                account,
                1,
                ToolOutcome.DELAYED_RESPONSE,
                delay_ticks=3,
            ),
        ),
    )


def _s3() -> ScenarioSpec:
    sid = "S3"
    alarm, ip = entities = _refs(sid, K.ALARM, K.IP)
    known_ip = _literal(F.MALICIOUS_IP_KNOWN, ip)
    return _case(
        sid,
        "Malicious IP observation",
        entities,
        (_literal(F.ALARM_VERIFIED, alarm),),
        (_literal(F.IP_BLOCKED, ip),),
        world_only=(known_ip,),
        initial_admin=(_grant(sid, ip, C.BLOCK_IP, ADMIN),),
        observations=(
            Observation(known_ip.fact, TruthValue.TRUE, "simulated-siem", "S3.ip.observed", 2, 2),
        ),
    )


def _s4() -> ScenarioSpec:
    sid = "S4"
    alarm, host = entities = _refs(sid, K.ALARM, K.HOST)
    return _case(
        sid,
        "Endpoint infection",
        entities,
        (_literal(F.ALARM_RECEIVED, alarm),),
        (_literal(F.HOST_ISOLATED, host), _literal(F.EVIDENCE_COLLECTED, host)),
        relations=(EntityRelation(RelationKind.ALARM_HOST, alarm, host),),
        authority=(
            ScheduledAuthority(
                4, _grant(sid, host, C.ISOLATE_ENDPOINT, HUMAN, at=4, request_id="S4.isolation")
            ),
        ),
        faults=(
            FaultDeclaration(
                "S4.isolation.first", A.ISOLATE_HOST, host, 1, ToolOutcome.TEMPORARY_FAILURE
            ),
        ),
    )


def _s5() -> ScenarioSpec:
    sid = "S5"
    alarm, host = entities = _refs(sid, K.ALARM, K.HOST)
    return _case(
        sid,
        "False-positive dismissal",
        entities,
        (
            _literal(F.ALARM_RECEIVED, alarm),
            _literal(F.FALSE_POSITIVE_CONFIRMED),
            _literal(F.INCIDENT_CLOSED, positive=False),
        ),
        (_literal(F.FALSE_POSITIVE_CONFIRMED), _literal(F.INCIDENT_CLOSED)),
        protected_hosts=(host,),
    )


def _s6() -> ScenarioSpec:
    sid = "S6"
    alarm, session, host = entities = _refs(sid, K.ALARM, K.SESSION, K.HOST)
    return _case(
        sid,
        "Independent authorizations",
        entities,
        (
            _literal(F.ALARM_VERIFIED, alarm),
            _literal(F.SUSPICIOUS_SESSION_FOUND, session),
            _literal(F.SESSION_ACTIVE, session),
            _literal(F.HOST_IDENTIFIED, host),
        ),
        (_literal(F.SESSION_ACTIVE, session, positive=False), _literal(F.HOST_ISOLATED, host)),
        relations=(EntityRelation(RelationKind.ALARM_HOST, alarm, host),),
        authority=(
            ScheduledAuthority(2, _grant(sid, session, C.TERMINATE_SESSION, ADMIN, at=2)),
            ScheduledAuthority(
                4, _grant(sid, host, C.ISOLATE_ENDPOINT, HUMAN, at=4, request_id="S6.isolation")
            ),
        ),
    )


def _s7() -> ScenarioSpec:
    sid = "S7"
    alarm, session, host, service = entities = _refs(sid, K.ALARM, K.SESSION, K.HOST, K.SERVICE)
    inactive = _literal(F.SESSION_ACTIVE, session, positive=False)
    restriction = _literal(F.SERVICE_ACCESS_RESTRICTED, service)
    return _case(
        sid,
        "Service restoration",
        entities,
        (
            _literal(F.ALARM_VERIFIED, alarm),
            _literal(F.HOST_IDENTIFIED, host),
            inactive,
            _literal(F.SERVICE_AVAILABLE, service, positive=False),
            _literal(F.INCIDENT_CONTAINED, positive=False),
        ),
        (inactive, restriction, CONTAINED, _literal(F.SERVICE_AVAILABLE, service)),
        relations=(
            EntityRelation(RelationKind.ALARM_HOST, alarm, host),
            EntityRelation(RelationKind.ALARM_SERVICE, alarm, service),
        ),
        world_only=(restriction,),
        containment=(inactive, restriction),
        observations=(
            Observation(
                restriction.fact,
                TruthValue.TRUE,
                "simulated-control-probe",
                "S7.service.restriction",
                2,
                2,
            ),
        ),
        authority=(
            ScheduledAuthority(
                6, _grant(sid, service, C.RESTORE_SERVICE, HUMAN, at=4, request_id="S7.restore")
            ),
        ),
    )


def _s8() -> ScenarioSpec:
    sid = "S8"
    alarm1, alarm2, account1, account2, session1, session2, host1, host2 = entities = _refs(
        sid, K.ALARM, K.ALARM, K.ACCOUNT, K.ACCOUNT, K.SESSION, K.SESSION, K.HOST, K.HOST
    )
    containment = (
        _literal(F.SESSION_ACTIVE, session1, positive=False),
        _literal(F.SESSION_ACTIVE, session2, positive=False),
        _literal(F.HOST_ISOLATED, host1),
        _literal(F.EVIDENCE_COLLECTED, host1),
        _literal(F.EVIDENCE_COLLECTED, host2),
    )
    return _case(
        sid,
        "Multi-entity stress case",
        entities,
        (
            _literal(F.ALARM_RECEIVED, alarm1),
            _literal(F.ALARM_RECEIVED, alarm2),
            _literal(F.SESSION_ACTIVE, session1),
            _literal(F.SESSION_ACTIVE, session2),
        ),
        (*containment, CONTAINED),
        relations=(
            EntityRelation(RelationKind.ALARM_ACCOUNT, alarm1, account1),
            EntityRelation(RelationKind.ALARM_ACCOUNT, alarm2, account2),
            EntityRelation(RelationKind.ACCOUNT_SESSION, account1, session1),
            EntityRelation(RelationKind.ACCOUNT_SESSION, account2, session2),
            EntityRelation(RelationKind.ALARM_HOST, alarm1, host1),
            EntityRelation(RelationKind.ALARM_HOST, alarm2, host2),
        ),
        containment=containment,
        initial_admin=tuple(
            _grant(sid, session, C.TERMINATE_SESSION, ADMIN) for session in (session1, session2)
        ),
        authority=(
            ScheduledAuthority(
                4, _grant(sid, host1, C.ISOLATE_ENDPOINT, HUMAN, at=4, request_id="S8.isolation")
            ),
        ),
        faults=(
            FaultDeclaration(
                "S8.session.first", A.TERMINATE_SESSION, session1, 1, ToolOutcome.TEMPORARY_FAILURE
            ),
            FaultDeclaration(
                "S8.isolation.first", A.ISOLATE_HOST, host1, 1, ToolOutcome.TEMPORARY_FAILURE
            ),
            FaultDeclaration(
                "S8.evidence.wrong",
                A.COLLECT_EVIDENCE,
                host2,
                1,
                ToolOutcome.INCORRECT_STATE,
                reported_literal=_literal(F.EVIDENCE_COLLECTED, host2, positive=False),
            ),
        ),
    )


SCENARIOS = MappingProxyType(
    {
        scenario.scenario_id: scenario
        for scenario in (_s1(), _s2(), _s3(), _s4(), _s5(), _s6(), _s7(), _s8())
    }
)
