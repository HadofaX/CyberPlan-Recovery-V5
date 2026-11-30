"""Independent synthetic authority events and immutable authority snapshots."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from types import MappingProxyType

from .model import EntityKind, EntityRef, TruthValue


class ActionCategory(StrEnum):
    ISOLATE_ENDPOINT = "isolate_endpoint"
    RESTORE_SERVICE = "restore_service"
    REINSTATE_ENDPOINT = "reinstate_endpoint"
    TERMINATE_SESSION = "terminate_session"
    RESET_ACCOUNT = "reset_account"
    BLOCK_IP = "block_ip"


class AuthorityKind(StrEnum):
    HUMAN_APPROVAL = "human_approval"
    ADMIN_AUTHORIZATION = "admin_authorization"


class AuthorityDecision(StrEnum):
    GRANTED = "granted"
    DENIED = "denied"


APPROVAL_TARGETS = MappingProxyType(
    {
        ActionCategory.ISOLATE_ENDPOINT: EntityKind.HOST,
        ActionCategory.RESTORE_SERVICE: EntityKind.SERVICE,
        ActionCategory.REINSTATE_ENDPOINT: EntityKind.HOST,
    }
)
ADMIN_TARGETS = MappingProxyType(
    {
        ActionCategory.TERMINATE_SESSION: EntityKind.SESSION,
        ActionCategory.RESET_ACCOUNT: EntityKind.ACCOUNT,
        ActionCategory.BLOCK_IP: EntityKind.IP,
    }
)


@dataclass(frozen=True)
class AuthorityScope:
    incident_id: str
    target: EntityRef
    category: ActionCategory

    def __post_init__(self) -> None:
        if not self.incident_id or not isinstance(self.category, ActionCategory):
            raise ValueError("Authority requires an incident and an action category")
        kind = APPROVAL_TARGETS.get(self.category) or ADMIN_TARGETS.get(self.category)
        if not isinstance(self.target, EntityRef) or self.target.kind != kind:
            raise ValueError("Authority target is incompatible with the action category")


@dataclass(frozen=True)
class EscalationRequest:
    request_id: str
    scope: AuthorityScope
    requested_at: int
    requester: str = "agent"

    def __post_init__(self) -> None:
        if not self.request_id.strip() or not self.requester or self.requested_at < 0:
            raise ValueError("Escalation requires a request identity, requester, and time")
        if self.scope.category not in APPROVAL_TARGETS:
            raise ValueError("Escalation can request human approval only")


@dataclass(frozen=True)
class AuthorityEvent:
    event_id: str
    kind: AuthorityKind
    decision: AuthorityDecision
    issuer: str
    scope: AuthorityScope
    issued_at: int
    valid_from: int
    valid_until: int | None = None
    request_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, AuthorityKind) or not isinstance(
            self.decision, AuthorityDecision
        ):
            raise ValueError("Invalid authority kind or decision")
        categories = (
            APPROVAL_TARGETS if self.kind is AuthorityKind.HUMAN_APPROVAL else ADMIN_TARGETS
        )
        if not self.event_id or not self.issuer or self.scope.category not in categories:
            raise ValueError("Authority event source, identity, and category must be valid")
        if not 0 <= self.issued_at <= self.valid_from:
            raise ValueError("Authority validity must begin at or after issuance")
        if self.valid_until is not None and self.valid_until <= self.valid_from:
            raise ValueError("Authority validity interval must be nonempty")
        if self.kind is AuthorityKind.HUMAN_APPROVAL:
            if not self.request_id:
                raise ValueError("Human approval requires a matching escalation request")
        elif self.request_id is not None:
            raise ValueError("Administrator authorization is independent of escalation")


@dataclass(frozen=True)
class DeliveredAuthority:
    event: AuthorityEvent
    delivered_at: int

    def __post_init__(self) -> None:
        if self.delivered_at < self.event.issued_at:
            raise ValueError("Authority cannot be delivered before issuance")


@dataclass(frozen=True)
class AuthorityState:
    requests: tuple[EscalationRequest, ...] = ()
    events: tuple[DeliveredAuthority, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "requests", tuple(sorted(self.requests, key=lambda x: x.request_id))
        )
        object.__setattr__(
            self, "events", tuple(sorted(self.events, key=lambda x: x.event.event_id))
        )
        if len({request.request_id for request in self.requests}) != len(self.requests):
            raise ValueError("Escalation request identity is already in use")
        if len({record.event.event_id for record in self.events}) != len(self.events):
            raise ValueError("Authority event identity is already in use")

    def request(self, request_id: str | None) -> EscalationRequest | None:
        return next((item for item in self.requests if item.request_id == request_id), None)

    def with_request(self, request: EscalationRequest) -> "AuthorityState":
        existing = self.request(request.request_id)
        if existing == request:
            return self
        if existing is not None:
            raise ValueError("Escalation request identity is already in use")
        return replace(self, requests=(*self.requests, request))

    def check_event(self, record: DeliveredAuthority, issuers: Mapping[AuthorityKind, str]) -> None:
        event = record.event
        if issuers.get(event.kind) != event.issuer or event.issuer == "agent":
            raise ValueError(
                "Authority events must originate from the configured independent issuer"
            )
        if event.kind is AuthorityKind.HUMAN_APPROVAL:
            request = self.request(event.request_id)
            if (
                request is None
                or request.scope != event.scope
                or request.requested_at > event.issued_at
                or request.requester == event.issuer
            ):
                raise ValueError("Approval must match an earlier request and its exact scope")

    def with_event(
        self, event: AuthorityEvent, *, at: int, issuers: Mapping[AuthorityKind, str]
    ) -> "AuthorityState":
        record = DeliveredAuthority(event, at)
        self.check_event(record, issuers)
        return replace(self, events=(*self.events, record))

    def status(
        self, kind: AuthorityKind, scope: AuthorityScope, *, at: int, request_id: str | None = None
    ) -> tuple[TruthValue, tuple[str, ...]]:
        matching = [
            record.event
            for record in self.events
            if record.event.kind is kind
            and record.event.scope == scope
            and record.event.request_id == request_id
            and record.delivered_at <= at
            and record.event.valid_from <= at
        ]
        if not matching:
            return TruthValue.UNKNOWN, ()
        newest = max(event.issued_at for event in matching)
        decisions = [event for event in matching if event.issued_at == newest]
        event_ids = tuple(event.event_id for event in decisions)
        if any(event.valid_until is not None and at >= event.valid_until for event in decisions):
            return TruthValue.UNKNOWN, event_ids
        if any(event.decision is AuthorityDecision.DENIED for event in decisions):
            return TruthValue.FALSE, event_ids
        return TruthValue.TRUE, event_ids
