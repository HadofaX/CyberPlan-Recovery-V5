"""Generate the Phase 08 scientific figure set from verified stored evidence."""

import argparse
import csv
from pathlib import Path
from statistics import mean

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from sentinel.experiments.verify import StoredRun, load_stored_runs, verify_results

CONFIGURATIONS = ("P0", "P1", "P2", "P3", "P4")
COLORS = {
    "P0": "#4C78A8",
    "P1": "#72B7B2",
    "P2": "#54A24B",
    "P3": "#F58518",
    "P4": "#B279A2",
    "affected": "#E45756",
    "preserved": "#54A24B",
    "neutral": "#9D9D9D",
}
FOOTNOTE = "Five deterministic replays per case; repeats are not independent samples."


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _number(value: str) -> float | None:
    return None if value == "" else float(value)


def _style() -> None:
    plt.rcParams.update(
        {
            "figure.figsize": (7.2, 4.5),
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": "#333333",
            "axes.labelcolor": "#222222",
            "axes.titleweight": "bold",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "axes.axisbelow": True,
            "grid.color": "#D9D9D9",
            "grid.linewidth": 0.6,
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "legend.frameon": False,
            "savefig.bbox": "tight",
            "svg.hashsalt": "hadofax-sentinel",
        }
    )


def _save(fig, output: Path, stem: str) -> tuple[Path, Path]:
    output.mkdir(parents=True, exist_ok=True)
    fig.text(0.01, -0.02, FOOTNOTE, fontsize=7.5, color="#555555")
    png = output / f"{stem}.png"
    svg = output / f"{stem}.svg"
    fig.savefig(png, dpi=300, metadata={"Software": "HadofaX Sentinel"})
    fig.savefig(
        svg,
        metadata={"Creator": "HadofaX Sentinel", "Date": None},
    )
    plt.close(fig)
    return png, svg


def _annotate_bars(ax, bars, values, *, suffix="", decimals=1) -> None:
    for bar, value in zip(bars, values, strict=True):
        if value is None:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                2,
                "N/A",
                ha="center",
                va="bottom",
                color="#555555",
                fontweight="bold",
            )
        else:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + max(ax.get_ylim()[1] * 0.015, 0.01),
                f"{value:.{decimals}f}{suffix}",
                ha="center",
                va="bottom",
                fontsize=8.5,
            )


def _metric_figure(metrics, metric_id, title, stem, output, ylabel="Percent (%)"):
    indexed = {(row["metric"], row["configuration"]): _number(row["value"]) for row in metrics}
    values = [indexed[(metric_id, configuration)] for configuration in CONFIGURATIONS]
    fig, ax = plt.subplots()
    display = [0 if value is None else value for value in values]
    bars = ax.bar(
        CONFIGURATIONS,
        display,
        color=[COLORS[item] for item in CONFIGURATIONS],
        width=0.68,
    )
    ax.set_title(title)
    ax.set_xlabel("Planning configuration")
    ax.set_ylabel(ylabel)
    ax.set_ylim(0, 108)
    _annotate_bars(ax, bars, values, suffix="%")
    return _save(fig, output, stem)


def _repaired_primary(runs: tuple[StoredRun, ...], configuration: str) -> list[StoredRun]:
    return [
        run
        for run in runs
        if run.grid == "primary"
        and run.configuration == configuration
        and run.evidence["recovery_records"]
        and run.summary is not None
        and run.summary["authoritative_goal"]
    ]


def _boxplot(ax, data, labels, colors, ylabel, title):
    plots = ax.boxplot(data, tick_labels=labels, patch_artist=True, widths=0.48)
    for patch, color in zip(plots["boxes"], colors, strict=True):
        patch.set_facecolor(color)
        patch.set_alpha(0.75)
    for index, values in enumerate(data, start=1):
        offsets = [((item % 5) - 2) * 0.018 for item in range(len(values))]
        ax.scatter(
            [index + offset for offset in offsets],
            values,
            color="#222222",
            s=14,
            alpha=0.7,
            zorder=3,
        )
    ax.set_title(title)
    ax.set_xlabel("Recovery configuration")
    ax.set_ylabel(ylabel)


def _mean_bar(runs, title, ylabel, value_fn, stem, output):
    values = []
    counts = []
    for configuration in CONFIGURATIONS:
        population = [
            run
            for run in runs
            if run.grid == "primary"
            and run.configuration == configuration
            and run.summary is not None
        ]
        counts.append(len(population))
        values.append(None if not population else mean(value_fn(run) for run in population))
    fig, ax = plt.subplots()
    bars = ax.bar(
        CONFIGURATIONS,
        [0 if value is None else value for value in values],
        color=[COLORS[item] for item in CONFIGURATIONS],
        width=0.68,
    )
    ax.set_title(title)
    ax.set_xlabel("Planning configuration")
    ax.set_ylabel(ylabel)
    upper = max((value for value in values if value is not None), default=1)
    ax.set_ylim(0, upper * 1.20 if upper else 1)
    _annotate_bars(ax, bars, values, decimals=2)
    for bar, count in zip(bars, counts, strict=True):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            -upper * 0.08,
            f"n={count}" if count else "N/A",
            ha="center",
            va="top",
            fontsize=7.5,
            color="#555555",
        )
    return _save(fig, output, stem)


def _scenario_heatmap(scenario_rows, output):
    scenarios = tuple(f"S{index}" for index in range(1, 9))
    indexed = {(row["scenario"], row["configuration"]): row for row in scenario_rows}
    matrix = []
    for scenario in scenarios:
        row_values = []
        for configuration in CONFIGURATIONS:
            row = indexed[(scenario, configuration)]
            executed = int(row["executed_runs"])
            row_values.append(
                None if executed == 0 else int(row["authoritative_goals"]) / executed * 100
            )
        matrix.append(row_values)
    masked = [[float("nan") if value is None else value for value in row] for row in matrix]
    fig, ax = plt.subplots(figsize=(7.4, 5.2))
    image = ax.imshow(masked, cmap="Blues", vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(range(len(CONFIGURATIONS)), CONFIGURATIONS)
    ax.set_yticks(range(len(scenarios)), scenarios)
    ax.set_xlabel("Planning configuration")
    ax.set_ylabel("Scenario")
    ax.set_title("Scenario Goal Attainment Among Executed Runs")
    ax.grid(False)
    for row_index, row in enumerate(matrix):
        for column_index, value in enumerate(row):
            ax.text(
                column_index,
                row_index,
                "N/A" if value is None else f"{value:.0f}%",
                ha="center",
                va="center",
                color="white" if value is not None and value >= 65 else "#222222",
                fontsize=8.5,
            )
    colorbar = fig.colorbar(image, ax=ax, fraction=0.04, pad=0.03)
    colorbar.set_label("Authoritative goal attainment (%)")
    fig.text(0.5, 0.005, "N/A indicates no executed plan.", ha="center", fontsize=8)
    return _save(fig, output, "08-scenario-performance-heatmap")


def _ablation_figure(rows, output):
    labels = [row["ablation"] for row in rows]
    gbo = [_number(row["GBO"]) for row in rows]
    pgs = [_number(row["PGS"]) for row in rows]
    x = list(range(len(labels)))
    width = 0.36
    fig, ax = plt.subplots(figsize=(7.6, 4.7))
    first = ax.bar(
        [item - width / 2 for item in x],
        [0 if value is None else value for value in gbo],
        width,
        label="Task success rate (GBO)",
        color="#4C78A8",
    )
    second = ax.bar(
        [item + width / 2 for item in x],
        [0 if value is None else value for value in pgs],
        width,
        label="Plan reliability score (PGS)",
        color="#F58518",
    )
    ax.set_xticks(x, labels)
    ax.set_ylim(0, 108)
    ax.set_xlabel("Ablation configuration")
    ax.set_ylabel("Score / rate (%)")
    ax.set_title("Ablation Results (Separate 240-Run Population)")
    ax.legend(loc="upper left")
    _annotate_bars(ax, first, gbo, suffix="%")
    _annotate_bars(ax, second, pgs, suffix="%")
    return _save(fig, output, "09-ablation-analysis")


def _step_label(step: dict) -> str:
    identity = step["step_id"].split(".")[-1]
    return f"{step['action_id']}\n{identity}"


def _dependency_figure(run: StoredRun, output):
    decision = run.evidence["recovery_decisions"][0]
    graph = decision["dependency_graph"]
    steps = decision["original_plan"]["steps"]
    step_by_id = {step["step_id"]: step for step in steps}
    affected = set(decision["affected_step_ids"])
    preserved = set(decision["preserved_step_ids"])
    columns = 3
    positions = {}
    for index, step_id in enumerate(graph["step_ids"]):
        positions[step_id] = (index % columns, -(index // columns))
    fig, ax = plt.subplots(figsize=(8.2, 4.8))
    for edge in graph["edges"]:
        start = positions[edge["provider_step_id"]]
        end = positions[edge["consumer_step_id"]]
        arrow = FancyArrowPatch(
            (start[0] + 0.23, start[1]),
            (end[0] - 0.23, end[1]),
            arrowstyle="-|>",
            mutation_scale=11,
            linewidth=0.9,
            color="#777777",
            connectionstyle="arc3,rad=0.08",
            zorder=1,
        )
        ax.add_patch(arrow)
    for step_id, (x_value, y_value) in positions.items():
        if step_id in affected:
            color = COLORS["affected"]
        elif step_id in preserved:
            color = COLORS["preserved"]
        else:
            color = COLORS["P0"]
        box = FancyBboxPatch(
            (x_value - 0.25, y_value - 0.18),
            0.5,
            0.36,
            boxstyle="round,pad=0.03,rounding_size=0.03",
            facecolor=color,
            edgecolor="#333333",
            linewidth=0.8,
            zorder=2,
        )
        ax.add_patch(box)
        ax.text(
            x_value,
            y_value,
            _step_label(step_by_id[step_id]),
            ha="center",
            va="center",
            color="white",
            fontsize=8.5,
            zorder=3,
        )
    ax.set_xlim(-0.55, columns - 0.45)
    ax.set_ylim(min(y for _, y in positions.values()) - 0.55, 0.55)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Recorded Causal Dependency Graph: RC-PRESERVE-01 / P4")
    legend = [
        plt.Line2D(
            [0], [0], marker="s", color="none", markerfacecolor=COLORS["affected"], label="Affected"
        ),
        plt.Line2D(
            [0],
            [0],
            marker="s",
            color="none",
            markerfacecolor=COLORS["preserved"],
            label="Preserved",
        ),
        plt.Line2D([0], [0], marker="s", color="none", markerfacecolor=COLORS["P0"], label="Other"),
    ]
    ax.legend(handles=legend, loc="lower center", bbox_to_anchor=(0.5, -0.08), ncol=3)
    return _save(fig, output, "10-causal-dependency-graph")


def _remaining_steps(decision: dict) -> list[dict]:
    original = decision["original_plan"]["steps"]
    trigger = decision["trigger_step_id"]
    index = next(i for i, step in enumerate(original) if step["step_id"] == trigger)
    return original[index:]


def _repair_figure(run: StoredRun, output):
    decision = run.evidence["recovery_decisions"][0]
    before = _remaining_steps(decision)
    after = decision["revised_plan"]["steps"]
    preserved = set(decision["preserved_step_ids"])
    affected = set(decision["affected_step_ids"])
    max_steps = max(len(before), len(after))
    fig, ax = plt.subplots(figsize=(8.6, 3.7))

    def draw_row(steps, y_value, label, before_row):
        ax.text(-0.55, y_value, label, ha="right", va="center", fontweight="bold")
        for index, step in enumerate(steps):
            step_id = step["step_id"]
            if step_id in preserved:
                color = COLORS["preserved"]
            elif before_row and step_id in affected:
                color = COLORS["affected"]
            else:
                color = COLORS["P3"]
            box = FancyBboxPatch(
                (index - 0.34, y_value - 0.20),
                0.68,
                0.40,
                boxstyle="round,pad=0.03,rounding_size=0.03",
                facecolor=color,
                edgecolor="#333333",
                linewidth=0.8,
            )
            ax.add_patch(box)
            ax.text(
                index,
                y_value,
                _step_label(step),
                ha="center",
                va="center",
                color="white",
                fontsize=8,
            )

    draw_row(before, 1.0, "Before", True)
    draw_row(after, 0.0, "After", False)
    before_index = {step["step_id"]: index for index, step in enumerate(before)}
    after_index = {step["step_id"]: index for index, step in enumerate(after)}
    for step_id in preserved:
        if step_id in before_index and step_id in after_index:
            ax.add_patch(
                FancyArrowPatch(
                    (before_index[step_id], 0.76),
                    (after_index[step_id], 0.24),
                    arrowstyle="-|>",
                    mutation_scale=10,
                    linewidth=1.0,
                    color=COLORS["preserved"],
                    connectionstyle="arc3,rad=0.0",
                )
            )
    ax.text(
        max_steps - 0.5,
        -0.48,
        f"Recorded identity edits: {run.evidence['edit_distance']} / {run.evidence['edit_distance_denominator']}",
        ha="right",
        fontsize=8.5,
    )
    ax.set_xlim(-0.95, max_steps - 0.45)
    ax.set_ylim(-0.65, 1.45)
    ax.axis("off")
    ax.set_title("Recorded Before-and-After Local Plan Repair")
    return _save(fig, output, "11-before-after-plan-repair")


def generate_figures(
    result_dir: str | Path = "results/phase06_07",
    output_dir: str | Path = "visualizations",
) -> tuple[Path, ...]:
    """Verify evidence, then generate all eleven PNG/SVG figure pairs."""
    result_dir = Path(result_dir)
    output = Path(output_dir)
    verify_results(result_dir)
    runs = load_stored_runs(result_dir)
    metrics = _read_csv(result_dir / "general_metrics.csv")
    scenario_rows = _read_csv(result_dir / "scenario_results.csv")
    ablation_rows = _read_csv(result_dir / "ablation_results.csv")
    _style()
    generated = []
    generated += _metric_figure(
        metrics,
        "GBO",
        "Task Success Rate (Primary 200-Run Grid)",
        "01-task-success-rate",
        output,
    )
    generated += _metric_figure(
        metrics,
        "PGO",
        "Plan Validity Rate (Acquired Plans)",
        "02-plan-validity-rate",
        output,
    )
    generated += _metric_figure(
        metrics,
        "PGS",
        "Plan Reliability Score",
        "03-plan-reliability-score",
        output,
        ylabel="PGS score (0–100)",
    )

    repaired = {
        configuration: _repaired_primary(runs, configuration) for configuration in ("P3", "P4")
    }
    timing = [
        [
            sum(item["computation_ns"] for item in run.evidence["recovery_records"]) / 1_000_000
            for run in repaired[configuration]
        ]
        for configuration in ("P3", "P4")
    ]
    fig, ax = plt.subplots()
    _boxplot(
        ax,
        timing,
        ("P3", "P4"),
        (COLORS["P3"], COLORS["P4"]),
        "Measured recovery computation (ms)",
        "Recovery Computation Time",
    )
    generated += _save(fig, output, "04-recovery-computation-time")

    edits = [
        [run.evidence["edit_distance"] for run in repaired[configuration]]
        for configuration in ("P3", "P4")
    ]
    fig, ax = plt.subplots()
    _boxplot(
        ax,
        edits,
        ("P3", "P4"),
        (COLORS["P3"], COLORS["P4"]),
        "Step-identity edit distance",
        "Repair-Scope Plan Edit Distance",
    )
    generated += _save(fig, output, "05-plan-edit-distance")

    generated += _mean_bar(
        runs,
        "Tool Calls per Executed Primary Run",
        "Mean simulated tool calls",
        lambda run: sum(event["event_type"] == "attempt_submitted" for event in run.events),
        "06-tool-calls-comparison",
        output,
    )
    generated += _mean_bar(
        runs,
        "Execution Cost per Executed Primary Run",
        "Mean nominal attempt cost (cost units)",
        lambda run: run.summary["total_cost"],
        "07-execution-cost-comparison",
        output,
    )
    generated += _scenario_heatmap(scenario_rows, output)
    generated += _ablation_figure(ablation_rows, output)
    comparison = next(run for run in runs if run.run_id == "comparison.RC-PRESERVE-01.P4.r01")
    generated += _dependency_figure(comparison, output)
    generated += _repair_figure(comparison, output)
    return tuple(generated)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Sentinel scientific figures")
    parser.add_argument("--results", type=Path, default=Path("results/phase06_07"))
    parser.add_argument("--output", type=Path, default=Path("visualizations"))
    args = parser.parse_args(argv)
    generated = generate_figures(args.results, args.output)
    print(f"figure_files={len(generated)}")
    for path in generated:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
