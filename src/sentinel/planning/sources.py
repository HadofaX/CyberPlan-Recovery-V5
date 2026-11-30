"""Offline plan-source interface for archived fixtures and imported LLM JSON artifacts."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

from sentinel.domain.authority import ActionCategory
from sentinel.domain.catalog import CATALOG
from sentinel.domain.model import ActionStep, EntityRef, PlanRevision
from sentinel.domain.scenarios import ScenarioSpec


class PlanSourceKind(StrEnum):
    IMPORTED_LLM_JSON = "imported_llm_json"
    ARCHIVED_RAW_FIXTURE = "archived_raw_fixture"
    MANUAL_REVIEWED_FIXTURE = "manual_reviewed_fixture"
    FUTURE_PROVIDER = "future_provider"


@dataclass(frozen=True)
class PlanSourceProvenance:
    source_id: str
    source_kind: PlanSourceKind
    artifact_sha256: str
    artifact_path: str | None = None
    model: str | None = None
    prompt_id: str | None = None
    prompt_sha256: str | None = None
    source: str | None = None
    configuration: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "source_kind", PlanSourceKind(self.source_kind))
        object.__setattr__(self, "configuration", MappingProxyType(dict(self.configuration)))
        if not self.source_id or len(self.artifact_sha256) != 64:
            raise ValueError("Plan provenance requires a source ID and SHA-256 digest")
        if self.source_kind is PlanSourceKind.IMPORTED_LLM_JSON and not self.model:
            raise ValueError("Imported LLM artifacts require a declared model identifier")
        if self.source_kind is PlanSourceKind.MANUAL_REVIEWED_FIXTURE and self.model:
            raise ValueError("Manual fixtures cannot be labeled with an LLM model")


@dataclass(frozen=True)
class PlanParseIssue:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class PlanArtifact:
    raw_content: str
    provenance: PlanSourceProvenance
    plan: PlanRevision | None
    issues: tuple[PlanParseIssue, ...] = ()

    @property
    def acquired(self) -> bool:
        return self.plan is not None and not self.issues


class FuturePlanProvider(Protocol):
    provider_id: str

    def generate(self, prompt: str, *, configuration: Mapping[str, object]) -> str:
        """Return raw JSON. No network-backed provider is supplied by this package."""


def _digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _convert_parameter(name, value, parameter, scenario: ScenarioSpec):
    if parameter.value_type is EntityRef:
        if not isinstance(value, str):
            raise ValueError("expected a synthetic entity ID string")
        entity = scenario.entity(value)
        if entity.kind not in parameter.entity_kinds:
            raise ValueError("entity kind is incompatible with the parameter")
        return entity
    if parameter.value_type is ActionCategory:
        return ActionCategory(value)
    if parameter.value_type is str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("expected a nonempty string")
        return value
    raise ValueError(f"unsupported parameter type for {name}")


def parse_plan_artifact(
    raw_content: str,
    scenario: ScenarioSpec,
    provenance: PlanSourceProvenance,
) -> PlanArtifact:
    """Parse one JSON plan without executing, repairing, or silently substituting it."""
    if _digest(raw_content) != provenance.artifact_sha256:
        raise ValueError("Raw artifact digest does not match provenance")
    try:
        payload = json.loads(raw_content)
    except json.JSONDecodeError as error:
        issue = PlanParseIssue("E14", "$", f"invalid JSON: {error.msg}")
        return PlanArtifact(raw_content, provenance, None, (issue,))
    if not isinstance(payload, dict):
        return PlanArtifact(
            raw_content,
            provenance,
            None,
            (PlanParseIssue("E14", "$", "plan artifact must be a JSON object"),),
        )
    issues = []
    if payload.get("schema_version") != 1:
        issues.append(PlanParseIssue("E14", "$.schema_version", "expected schema version 1"))
    plan_id = payload.get("plan_id")
    if not isinstance(plan_id, str) or not plan_id.strip():
        issues.append(PlanParseIssue("E14", "$.plan_id", "nonempty plan ID required"))
    steps_payload = payload.get("steps")
    if not isinstance(steps_payload, list):
        issues.append(PlanParseIssue("E14", "$.steps", "steps must be an array"))
        steps_payload = []
    steps = []
    for index, item in enumerate(steps_payload, start=1):
        path = f"$.steps[{index - 1}]"
        if not isinstance(item, dict):
            issues.append(PlanParseIssue("E2", path, "step must be an object"))
            continue
        action_id = item.get("action_id")
        spec = CATALOG.get(action_id) if isinstance(action_id, str) else None
        if spec is None:
            issues.append(PlanParseIssue("E1", f"{path}.action_id", "unknown tool name"))
            continue
        raw_parameters = item.get("parameters", {})
        if not isinstance(raw_parameters, dict):
            issues.append(PlanParseIssue("E2", f"{path}.parameters", "expected object"))
            continue
        expected = {parameter.name: parameter for parameter in spec.parameters}
        for missing in sorted(expected.keys() - raw_parameters.keys()):
            issues.append(PlanParseIssue("E2", f"{path}.parameters.{missing}", "missing parameter"))
        for extra in sorted(raw_parameters.keys() - expected.keys()):
            issues.append(
                PlanParseIssue("E2", f"{path}.parameters.{extra}", "unexpected parameter")
            )
        converted = {}
        for name, parameter in expected.items():
            if name not in raw_parameters:
                continue
            try:
                converted[name] = _convert_parameter(
                    name, raw_parameters[name], parameter, scenario
                )
            except (KeyError, TypeError, ValueError) as error:
                issues.append(PlanParseIssue("E2", f"{path}.parameters.{name}", str(error)))
        approval = item.get("approval_request_id")
        if approval is not None and (not isinstance(approval, str) or not approval.strip()):
            issues.append(
                PlanParseIssue("E2", f"{path}.approval_request_id", "invalid correlation")
            )
        if not any(issue.path.startswith(path) for issue in issues):
            steps.append(
                ActionStep(
                    f"{plan_id}.step.{index:04d}",
                    action_id,
                    converted,
                    approval,
                )
            )
    plan = None
    if not issues:
        plan = PlanRevision(plan_id, tuple(steps), source=provenance.source_kind.value)
    return PlanArtifact(raw_content, provenance, plan, tuple(issues))


def load_archived_plan(
    path: str | Path,
    scenario: ScenarioSpec,
    *,
    source_kind: PlanSourceKind = PlanSourceKind.ARCHIVED_RAW_FIXTURE,
    model: str | None = None,
    prompt_id: str | None = None,
    prompt_sha256: str | None = None,
    source: str | None = None,
    configuration: Mapping[str, object] = MappingProxyType({}),
) -> PlanArtifact:
    artifact_path = Path(path)
    raw = artifact_path.read_text(encoding="utf-8")
    provenance = PlanSourceProvenance(
        artifact_path.name,
        source_kind,
        _digest(raw),
        str(artifact_path),
        model,
        prompt_id,
        prompt_sha256,
        source,
        configuration,
    )
    return parse_plan_artifact(raw, scenario, provenance)
