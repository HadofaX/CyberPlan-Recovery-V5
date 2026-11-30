# Architecture diagram

```mermaid
flowchart LR
    Inputs["Versioned scenarios<br/>manual raw plan artifacts"] --> Sources["Plan sources<br/>offline JSON / P1 / P2"]
    Sources --> Gate["Symbolic validation gate<br/>configuration-dependent"]
    Gate --> Executor["Synthetic executor<br/>authoritative safety boundary"]
    Executor --> World["Ground-truth world state"]
    Executor --> Observed["Three-valued observed state"]
    Events["External observations<br/>independent authority<br/>fault schedule"] --> Executor
    Observed --> Recovery["P3 full replanning<br/>P4 dependency repair"]
    Recovery --> Gate
    Executor --> Trace["Immutable JSONL evidence<br/>plan revisions / outcomes / costs"]
    Trace --> Verify["Independent verification<br/>manifest / metrics / denominators"]
    Trace --> Evaluation["Trace-derived evaluation<br/>PGO–PGS / diagnostics / ablations"]
    Verify --> Figures["Scientific figures<br/>PNG 300 DPI / SVG"]
    Evaluation --> Figures

    classDef boundary fill:#f4f4f4,stroke:#333,stroke-width:1px;
    class Executor,World,Observed boundary;
```

Planner and recovery code receive only observed facts, scoped authority, public entity relationships, and current failure signals. They do not receive authoritative world truth or future event/fault schedules. The executor alone applies synthetic state transitions and enforces the invariant safety boundary. Evaluation and verification read completed evidence after execution.
