"""Original STRIPS action definitions and namespaced catalog extensions."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from .authority import ActionCategory
from .model import FACT_BINDINGS, EntityRef, FactKey, Literal
from .model import EntityKind as K
from .model import FactId as F


class ActionId(StrEnum):
    QUERY_ALARM = "A1"
    INSPECT_ACCOUNT = "A2"
    LIST_SESSIONS = "A3"
    REQUEST_MFA = "A4"
    TERMINATE_SESSION = "A5"
    RESET_PASSWORD = "A6"
    IDENTIFY_HOST = "A7"
    ISOLATE_HOST = "A8"
    BLOCK_IP = "A9"
    COLLECT_EVIDENCE = "A10"
    RESTORE_SERVICE = "A11"
    REQUEST_ESCALATION = "A12"
    LOG_INCIDENT = "A13"
    MARK_CONTAINED = "A14"
    CLOSE_FALSE_POSITIVE = "sentinel.close_false_positive"


@dataclass(frozen=True)
class ParameterSpec:
    name: str
    value_type: type
    entity_kinds: tuple[K, ...] = ()

    def accepts(self, value: object) -> bool:
        if not isinstance(value, self.value_type):
            return False
        if isinstance(value, EntityRef):
            return value.kind in self.entity_kinds
        if isinstance(value, str):
            return bool(value) and value.strip() == value
        return True


@dataclass(frozen=True)
class FactTemplate:
    predicate: F
    parameter: str | None = None
    positive: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "predicate", F(self.predicate))
        if type(self.positive) is not bool:
            raise ValueError("A fact template requires a Boolean polarity")

    def ground(self, parameters: Mapping[str, object]) -> Literal:
        entities = () if self.parameter is None else (parameters[self.parameter],)
        return Literal(FactKey(self.predicate, entities), self.positive)


@dataclass(frozen=True)
class ActionSpec:
    action_id: str
    parameters: tuple[ParameterSpec, ...]
    preconditions: tuple[FactTemplate, ...] = ()
    add_effects: tuple[FactTemplate, ...] = ()
    delete_effects: tuple[FactTemplate, ...] = ()
    nominal_cost: int | None = None
    nominal_duration: int | None = None

    def __post_init__(self) -> None:
        for name in ("parameters", "preconditions", "add_effects", "delete_effects"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        parameters = {item.name: item for item in self.parameters}
        if len(parameters) != len(self.parameters):
            raise ValueError("Catalog parameter names must be unique")
        for template in (*self.preconditions, *self.add_effects, *self.delete_effects):
            binding = FACT_BINDINGS.get(template.predicate)
            parameter = parameters.get(template.parameter)
            if template.parameter is None:
                valid = binding == ()
            else:
                valid = (
                    parameter is not None
                    and parameter.value_type is EntityRef
                    and parameter.entity_kinds == binding
                )
            if not valid:
                raise ValueError(f"Invalid catalog binding for {template.predicate}")
        if any(not effect.positive for effect in (*self.add_effects, *self.delete_effects)):
            raise ValueError("List positive fact templates in explicit add and delete effects")

    def effects(self, parameters: Mapping[str, object]) -> tuple[Literal, ...]:
        additions = tuple(effect.ground(parameters) for effect in self.add_effects)
        deletions = tuple(
            Literal(effect.ground(parameters).fact, False) for effect in self.delete_effects
        )
        if {effect.fact for effect in additions} & {effect.fact for effect in deletions}:
            raise ValueError("Grounded action cannot both add and delete the same fact")
        return additions + deletions


A = ActionId
T = FactTemplate
alarm = ParameterSpec("alarm", EntityRef, (K.ALARM,))
account = ParameterSpec("account", EntityRef, (K.ACCOUNT,))
session = ParameterSpec("session", EntityRef, (K.SESSION,))
host = ParameterSpec("host", EntityRef, (K.HOST,))
ip = ParameterSpec("ip", EntityRef, (K.IP,))
service = ParameterSpec("service", EntityRef, (K.SERVICE,))
target = ParameterSpec("target", EntityRef, (K.HOST, K.SERVICE))
category = ParameterSpec("category", ActionCategory)
request_id = ParameterSpec("request_id", str)


CATALOG = MappingProxyType(
    {
        spec.action_id: spec
        for spec in (
            ActionSpec(
                A.QUERY_ALARM,
                (alarm,),
                (T(F.ALARM_RECEIVED, "alarm"),),
                (T(F.ALARM_VERIFIED, "alarm"),),
                nominal_cost=2,
                nominal_duration=2,
            ),
            ActionSpec(
                A.INSPECT_ACCOUNT,
                (alarm, account),
                (T(F.ALARM_VERIFIED, "alarm"),),
                (T(F.USER_IDENTIFIED, "account"),),
                nominal_cost=3,
                nominal_duration=3,
            ),
            ActionSpec(
                A.LIST_SESSIONS,
                (account, session),
                (T(F.USER_IDENTIFIED, "account"),),
                (T(F.SUSPICIOUS_SESSION_FOUND, "session"),),
                nominal_cost=3,
                nominal_duration=3,
            ),
            ActionSpec(
                A.REQUEST_MFA,
                (account,),
                (T(F.USER_IDENTIFIED, "account"),),
                (T(F.MFA_CONFIRMED, "account"),),
                nominal_cost=5,
                nominal_duration=5,
            ),
            ActionSpec(
                A.TERMINATE_SESSION,
                (session,),
                (T(F.SUSPICIOUS_SESSION_FOUND, "session"),),
                (),
                (T(F.SESSION_ACTIVE, "session"),),
                8,
                3,
            ),
            ActionSpec(
                A.RESET_PASSWORD,
                (alarm, account),
                (T(F.USER_IDENTIFIED, "account"),),
                (T(F.ACCOUNT_RESET, "account"),),
                nominal_cost=10,
                nominal_duration=5,
            ),
            ActionSpec(
                A.IDENTIFY_HOST,
                (alarm, host),
                (T(F.ALARM_VERIFIED, "alarm"),),
                (T(F.HOST_IDENTIFIED, "host"),),
                nominal_cost=4,
                nominal_duration=3,
            ),
            ActionSpec(
                A.ISOLATE_HOST,
                (host,),
                (T(F.HOST_IDENTIFIED, "host"),),
                (T(F.HOST_ISOLATED, "host"),),
                nominal_cost=20,
                nominal_duration=4,
            ),
            ActionSpec(
                A.BLOCK_IP,
                (ip,),
                (T(F.MALICIOUS_IP_KNOWN, "ip"),),
                (T(F.IP_BLOCKED, "ip"),),
                nominal_cost=12,
                nominal_duration=3,
            ),
            ActionSpec(
                A.COLLECT_EVIDENCE,
                (host,),
                (T(F.HOST_IDENTIFIED, "host"),),
                (T(F.EVIDENCE_COLLECTED, "host"),),
                nominal_cost=7,
                nominal_duration=8,
            ),
            ActionSpec(
                A.RESTORE_SERVICE,
                (service,),
                (T(F.INCIDENT_CONTAINED),),
                (T(F.SERVICE_AVAILABLE, "service"),),
                nominal_cost=15,
                nominal_duration=6,
            ),
            ActionSpec(
                A.REQUEST_ESCALATION,
                (alarm, target, category, request_id),
                (T(F.ALARM_VERIFIED, "alarm"),),
                nominal_cost=6,
                nominal_duration=10,
            ),
            ActionSpec(
                A.LOG_INCIDENT,
                (alarm,),
                (T(F.ALARM_VERIFIED, "alarm"),),
                (T(F.INCIDENT_LOGGED),),
                nominal_cost=2,
                nominal_duration=2,
            ),
            ActionSpec(
                A.MARK_CONTAINED,
                (),
                add_effects=(T(F.INCIDENT_CONTAINED),),
                nominal_cost=2,
                nominal_duration=1,
            ),
            ActionSpec(
                A.CLOSE_FALSE_POSITIVE,
                (),
                (T(F.FALSE_POSITIVE_CONFIRMED), T(F.INCIDENT_LOGGED)),
                (T(F.INCIDENT_CLOSED),),
            ),
        )
    }
)
