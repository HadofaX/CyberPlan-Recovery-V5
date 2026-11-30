"""Canonical append-only JSONL serialization for execution events."""

from sentinel.domain.model import to_json

from .contracts import TraceEvent


def trace_jsonl(events: tuple[TraceEvent, ...]) -> str:
    if any(event.seq != index for index, event in enumerate(events, start=1)):
        raise ValueError("Trace event sequence must be contiguous and one-based")
    if any(later.sim_time < earlier.sim_time for earlier, later in zip(events, events[1:])):
        raise ValueError("Trace simulated time cannot move backwards")
    return "".join(f"{to_json(event)}\n" for event in events)
