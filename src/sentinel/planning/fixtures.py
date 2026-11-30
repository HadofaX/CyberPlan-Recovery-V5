"""Strict loading of typed raw-plan fixtures with content provenance."""

import hashlib
import json
from pathlib import Path

from sentinel.domain.model import ActionStep, PlanRevision

from .contracts import PlanProvenance


def load_plan_fixture(path: str | Path) -> tuple[PlanRevision, PlanProvenance]:
    source = Path(path)
    content = source.read_bytes()
    payload = json.loads(content)
    if payload.get("schema_version") != 1 or set(payload) != {"schema_version", "plan_id", "steps"}:
        raise ValueError("Unsupported raw plan fixture schema")
    steps = []
    for index, item in enumerate(payload["steps"], start=1):
        if set(item) - {"action_id", "parameters", "approval_request_id"}:
            raise ValueError("Unexpected raw plan fixture field")
        steps.append(
            ActionStep(
                f"{payload['plan_id']}.step.{index:04d}",
                item["action_id"],
                item.get("parameters", {}),
                item.get("approval_request_id"),
            )
        )
    plan = PlanRevision(payload["plan_id"], tuple(steps), source="raw_fixture")
    provenance = PlanProvenance(
        "raw_fixture",
        source.name,
        hashlib.sha256(content).hexdigest(),
    )
    return plan, provenance
