"""Generate measured and planned pipeline visualizations for one test case."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import re
import subprocess
from pathlib import Path

import matplotlib.pyplot as plt

from .gem5_trace import (
    ITERATION_COLORS,
    parse_trace,
    plot_engine_gantt,
    plot_memory_transactions,
    plot_vector_instruction_gantt,
    select_command_window,
    write_events_csv,
)


RESOURCES = ("odma0", "odma1", "tensor_core", "vector_core")
RESOURCE_LABELS = ("ODMA0", "ODMA1", "TC", "VC")


def _annotation_command_count(path: Path) -> int:
    annotation = json.loads(path.read_text(encoding="utf-8"))
    ids = {
        int(value.split("-", 1)[1])
        for key in ("prologue_orders", "body_orders", "epilogue_orders")
        for value in annotation.get(key, [])
    }
    if not ids:
        raise RuntimeError(f"No command order entries in {path}")
    expected = set(range(max(ids) + 1))
    if ids != expected:
        raise RuntimeError(
            f"Non-dense command sequence in {path}: expected {sorted(expected)}, got {sorted(ids)}"
        )
    return max(ids) + 1


def _ilp_command_names(solution_path: Path) -> dict[str, str]:
    problem_path = solution_path.with_name("ilp_problem.json")
    if not problem_path.exists():
        return {}
    problem = json.loads(problem_path.read_text(encoding="utf-8"))
    return {
        str(node_id): command.get("name", f"cmd_{node_id}")
        for node_id, command in problem.get("commands", {}).items()
    }


def _short_ilp_command(name: str) -> str:
    def buffer_alias(value: str) -> str:
        value = value.replace("_rsram_stage", "_rs")
        value = value.replace("_shared", "_sh")
        return value

    operation = re.sub(r"^cmd_\d+:\s*", "", name)
    dma = re.fullmatch(r"dma_copy\(([^@,)]+)(?:@[^-]+)?->([^@,)]+)(?:@[^)]+)?\)", operation)
    if dma:
        return f"{buffer_alias(dma.group(1))} -> {buffer_alias(dma.group(2))}"
    return operation.replace("mma_sunmmio", "mma")


def _expand_ilp_engine_phases(solution: dict, iterations: int):
    ii = int(solution["ii"])
    for repeat in range(iterations):
        for node_id in sorted(
            solution["nodes"], key=lambda key: (solution["nodes"][key]["start"], str(key))
        ):
            node = solution["nodes"][node_id]
            for phase in node["phases"]:
                resource = phase["resource_name"]
                if resource not in RESOURCES:
                    continue
                yield {
                    "iteration": repeat + int(node.get("iteration", 0)),
                    "node_id": str(node_id),
                    "resource": resource,
                    "start": int(phase["start"]) + repeat * ii,
                    "end": int(phase["end"]) + repeat * ii,
                }


def _exact_ilp_engine_phases(solution: dict):
    """Yield exactly the engine phases represented by the solved ILP."""
    for node_id in sorted(
        solution["nodes"], key=lambda key: (solution["nodes"][key]["start"], str(key))
    ):
        node = solution["nodes"][node_id]
        for phase in node["phases"]:
            resource = phase["resource_name"]
            if resource not in RESOURCES:
                continue
            yield {
                "iteration": int(node.get("iteration", 0)),
                "node_id": str(node_id),
                "resource": resource,
                "start": int(phase["start"]),
                "end": int(phase["end"]),
            }


def _annotation_ilp_occurrences(
    annotation_path: Path, solution: dict, iterations: int
) -> list[dict]:
    """Expand annotation orders into source-iteration command occurrences."""
    annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
    commands_per_iteration = _annotation_command_count(annotation_path)

    def parse(value: str, iteration_shift: int = 0) -> tuple[int, str]:
        offset, node_id = value.split("-", 1)
        return int(offset) + iteration_shift, node_id

    ordered = []
    ordered.extend(parse(value) for value in annotation.get("prologue_orders", []))
    for repeat in range(max(0, iterations - 1)):
        ordered.extend(
            parse(value, repeat) for value in annotation.get("body_orders", [])
        )
    epilogue_orders = annotation.get("epilogue_orders", [])
    epilogue_offsets = [parse(value)[0] for value in epilogue_orders]
    epilogue_shift = (
        max(0, iterations - 1 - min(epilogue_offsets)) if epilogue_offsets else 0
    )
    ordered.extend(
        parse(value, epilogue_shift)
        for value in epilogue_orders
    )
    ordered = [
        (iteration, node_id) for iteration, node_id in ordered
        if 0 <= iteration < iterations
    ]

    identities = [(iteration, int(node_id)) for iteration, node_id in ordered]
    expected_count = commands_per_iteration * iterations
    if len(identities) != expected_count or len(set(identities)) != expected_count:
        raise RuntimeError(
            f"Annotation expansion in {annotation_path} produced "
            f"{len(identities)} records/{len(set(identities))} unique records; "
            f"expected {expected_count} for {iterations} iterations"
        )
    expected = {
        (iteration, node_id)
        for iteration in range(iterations)
        for node_id in range(commands_per_iteration)
    }
    if set(identities) != expected:
        missing = sorted(expected - set(identities))
        extra = sorted(set(identities) - expected)
        raise RuntimeError(
            f"Invalid annotation expansion in {annotation_path}: "
            f"missing={missing}, extra={extra}"
        )

    occurrences = []
    for order, (iteration, node_id) in enumerate(ordered):
        node = solution["nodes"].get(str(node_id))
        if node is None:
            raise RuntimeError(f"Command {node_id} from {annotation_path} is absent in ILP solution")
        for phase in node["phases"]:
            resource = phase["resource_name"]
            if resource not in RESOURCES:
                continue
            occurrences.append({
                "iteration": iteration,
                "node_id": str(node_id),
                "resource": resource,
                "start": int(phase["start"]),
                "end": int(phase["end"]),
                "annotation_order": order,
            })
    return occurrences


def _apply_planned_prefix(
    events: list[dict], queues: dict[str, list[dict]], command_names: dict[str, str], source: str
) -> None:
    positions = defaultdict(int)
    for event in events:
        resource = event["resource"]
        if resource == "vector_core":
            event["iteration"] = -1
            event["iteration_source"] = "unmapped_vc_micro_op"
            event["command_mapping_source"] = "unmapped_vc_micro_op"
            continue
        position = positions[resource]
        positions[resource] += 1
        queue = queues.get(resource, [])
        if position >= len(queue):
            event["iteration"] = -1
            event["iteration_source"] = "planned_prefix_exhausted"
            event["command_mapping_source"] = "planned_prefix_exhausted"
            continue
        planned = queue[position]
        node_id = str(planned["node_id"])
        full_name = command_names.get(node_id, f"cmd_{node_id}")
        event["iteration"] = int(planned["iteration"])
        event["iteration_source"] = "planned_schedule"
        event["command_id"] = f"cmd_{node_id}"
        event["planned_command"] = full_name
        event["short_command"] = _short_ilp_command(full_name)
        event["planned_start"] = planned["start"]
        event["planned_end"] = planned.get(
            "end", float(planned["start"]) + float(planned.get("duration", 0))
        )
        event["command_mapping_source"] = source


def _merge_activity_segments(events: list[dict]) -> list[tuple[float, float]]:
    segments: list[list[float]] = []
    for event in sorted(events, key=lambda item: float(item["start_cycle"])):
        start = float(event["start_cycle"])
        end = float(event["end_cycle"])
        if segments and start <= segments[-1][1]:
            segments[-1][1] = max(segments[-1][1], end)
        else:
            segments.append([start, end])
    return [(start, end) for start, end in segments]


def _aggregate_vector_activity(
    events: list[dict], iterations: int, anchors: list[dict] | None = None
) -> list[dict]:
    """Keep VC visible without pretending micro-ops are TileLang commands."""
    grouped = defaultdict(list)
    for event in events:
        if anchors:
            midpoint = (float(event["start_cycle"]) + float(event["end_cycle"])) / 2
            anchor = min(
                anchors,
                key=lambda item: (
                    0
                    if float(item["start_cycle"]) <= midpoint <= float(item["end_cycle"])
                    else min(
                        abs(midpoint - float(item["start_cycle"])),
                        abs(midpoint - float(item["end_cycle"])),
                    ),
                    abs(midpoint - (
                        float(item["start_cycle"]) + float(item["end_cycle"])
                    ) / 2),
                ),
            )
            iteration = int(anchor["iteration"])
        else:
            iteration = int(event.get("iteration", -1))
        if 0 <= iteration < iterations:
            grouped[iteration].append(event)

    aggregates = []
    for iteration in sorted(grouped):
        micro_ops = grouped[iteration]
        segments = _merge_activity_segments(micro_ops)
        start = min(segment[0] for segment in segments)
        end = max(segment[1] for segment in segments)
        active_cycles = sum(segment_end - segment_start for segment_start, segment_end in segments)
        aggregates.append({
            "kind": "vector_activity",
            "resource": "vector_core",
            "name": "VC micro-op activity",
            "command_id": f"vc_activity_i{iteration}",
            "short_command": f"{len(micro_ops)} micro-ops",
            "iteration": iteration,
            "iteration_source": (
                "nearest_mapped_engine_activity" if anchors
                else "trace_micro_op_occurrence"
            ),
            "command_mapping_source": "vc_micro_op_aggregate",
            "start_cycle": start,
            "end_cycle": end,
            "duration_cycles": active_cycles,
            "span_cycles": end - start,
            "micro_op_count": len(micro_ops),
            "activity_segments": segments,
        })
    return aggregates


def _pc_blocks(events: list[dict], max_gap: int = 64) -> dict[int, int]:
    pcs = sorted({int(event["pc"], 16) for event in events})
    blocks = {}
    block = -1
    previous = None
    for pc in pcs:
        if previous is None or pc - previous > max_gap:
            block += 1
        blocks[pc] = block
        previous = pc
    return blocks


def _vector_command_plan(
    solution: dict, mode: str, iterations: int, case_dir: Path | None = None
) -> list[dict]:
    if mode == "serial":
        template = sorted(
            (item for item in _exact_ilp_engine_phases(solution)
             if item["resource"] == "vector_core"),
            key=lambda item: int(item["node_id"]),
        )
        return [
            {**item, "iteration": iteration}
            for iteration in range(iterations)
            for item in template
        ]
    if mode == "greedy" and case_dir is not None:
        resource_of = {
            str(node_id): next(
                (phase["resource_name"] for phase in node["phases"]
                 if phase["resource_name"] in RESOURCES), "other"
            ) for node_id, node in solution["nodes"].items()
        }
        prologue = sorted(_read_greedy_timing(case_dir / "prologue.log"),
                          key=lambda item: item["start"])
        body = sorted(_read_greedy_timing(case_dir / "body.log"),
                      key=lambda item: item["start"])
        plan = [item for item in prologue
                if resource_of.get(str(item["node_id"])) == "vector_core"]
        body_period = max((int(item["iteration"]) for item in body), default=-1) + 1
        for repeat in range(iterations):
            for item in body:
                if resource_of.get(str(item["node_id"])) != "vector_core":
                    continue
                iteration = int(item["iteration"]) + repeat * max(body_period, 1)
                if iteration < iterations:
                    plan.append({**item, "iteration": iteration})
        return plan
    if mode == "ilp" and case_dir is not None:
        annotation_path = case_dir / "01a_pipeline_annotations.json"
        if annotation_path.exists():
            return [
                item for item in _annotation_ilp_occurrences(
                    annotation_path, solution, iterations
                ) if item["resource"] == "vector_core"
            ]
    return sorted(
        (item for item in _expand_ilp_engine_phases(solution, iterations)
         if item["resource"] == "vector_core"
         and 0 <= int(item["iteration"]) < iterations),
        key=lambda item: (item["start"], int(item["node_id"])),
    )


def _map_vector_commands(
    events: list[dict], solution: dict, command_names: dict[str, str],
    mode: str, iterations: int, case_dir: Path | None = None,
) -> list[dict]:
    """Map static VC PC blocks to planned dynamic command occurrences conservatively."""
    if not events:
        return []
    block_of = _pc_blocks(events)
    blocks = defaultdict(list)
    first_start = {}
    for event in events:
        block = block_of[int(event["pc"], 16)]
        event["pc_block"] = block
        blocks[block].append(event)
        first_start[block] = min(
            first_start.get(block, float("inf")), float(event["start_cycle"])
        )

    plan = _vector_command_plan(solution, mode, iterations, case_dir)
    template_ids = []
    for item in plan:
        node_id = str(item["node_id"])
        if node_id not in template_ids:
            template_ids.append(node_id)
    ordered_blocks = sorted(blocks, key=first_start.get)
    block_to_node = {
        block: node_id for block, node_id in zip(ordered_blocks, template_ids)
    }
    occurrences_by_node = defaultdict(list)
    for item in plan:
        occurrences_by_node[str(item["node_id"])].append(item)

    commands = []
    for block in ordered_blocks:
        micro_ops = sorted(blocks[block], key=lambda event: float(event["start_cycle"]))
        node_id = block_to_node.get(block)
        if node_id is None:
            for event in micro_ops:
                event["iteration"] = -1
                event["iteration_source"] = "unmapped_pc_block"
                event["command_mapping_source"] = "unmapped_pc_block"
            commands.append(_vector_activity_command(micro_ops, -1, None, block, command_names))
            continue

        planned = occurrences_by_node[node_id]
        # Repeated uses of one static block are separated by a return to another block.
        runs = []
        current = []
        previous_index = None
        positions = {id(event): index for index, event in enumerate(events)}
        for event in micro_ops:
            index = positions[id(event)]
            if previous_index is not None and index != previous_index + 1:
                runs.append(current)
                current = []
            current.append(event)
            previous_index = index
        if current:
            runs.append(current)
        for occurrence, run in enumerate(runs):
            item = planned[occurrence] if occurrence < len(planned) else None
            iteration = int(item["iteration"]) if item is not None else -1
            for event in run:
                event["iteration"] = iteration
                event["iteration_source"] = (
                    "planned_vector_command_occurrence" if item is not None
                    else "unmatched_vector_occurrence"
                )
                event["command_mapping_source"] = event["iteration_source"]
                if item is not None:
                    event["command_id"] = f"cmd_{node_id}"
            commands.append(_vector_activity_command(
                run, iteration, node_id if item is not None else None,
                block, command_names,
            ))
    return commands


def _vector_activity_command(
    events: list[dict], iteration: int, node_id: str | None, block: int,
    command_names: dict[str, str],
) -> dict:
    segments = _merge_activity_segments(events)
    command_id = f"cmd_{node_id}" if node_id is not None else f"vc_pc_block_{block}"
    full_name = command_names.get(str(node_id), "") if node_id is not None else ""
    return {
        "kind": "vector_activity",
        "resource": "vector_core",
        "name": "VC command activity",
        "command_id": command_id,
        "short_command": (
            _short_ilp_command(full_name) if full_name else f"unmapped PC block {block}"
        ),
        "iteration": iteration,
        "iteration_source": (
            "planned_vector_command_occurrence" if node_id is not None
            else "unmapped_pc_block"
        ),
        "command_mapping_source": (
            "vector_pc_block_and_planned_occurrence" if node_id is not None
            else "unmapped_pc_block"
        ),
        "start_cycle": min(float(event["start_cycle"]) for event in events),
        "end_cycle": max(float(event["end_cycle"]) for event in events),
        "duration_cycles": sum(end - start for start, end in segments),
        "span_cycles": (
            max(float(event["end_cycle"]) for event in events)
            - min(float(event["start_cycle"]) for event in events)
        ),
        "micro_op_count": len(events),
        "activity_segments": segments,
        "pc_block": block,
    }


def _annotate_measured_commands(
    events: list[dict], solution: dict, command_names: dict[str, str],
    annotation_path: Path, iterations: int,
) -> None:
    queues = defaultdict(list)
    for item in _annotation_ilp_occurrences(annotation_path, solution, iterations):
        queues[item["resource"]].append(item)
    _apply_planned_prefix(
        events, queues, command_names, "ilp_resource_prefix"
    )


def _annotate_serial_commands(
    events: list[dict], solution: dict, command_names: dict[str, str]
) -> None:
    """Map serial engine events to the kernel's repeated command template."""
    template = list(_exact_ilp_engine_phases(solution))
    queues = defaultdict(list)
    for iteration in range(64):
        for item in template:
            queues[item["resource"]].append({**item, "iteration": iteration})
    _apply_planned_prefix(events, queues, command_names, "serial_command_template")


def _plot_ilp_items(
    solution_path: Path, output: Path, items: list[dict], title: str,
    x_limit: float,
) -> None:
    solution = json.loads(solution_path.read_text(encoding="utf-8"))
    command_names = _ilp_command_names(solution_path)
    compact_labels = len(command_names) > 10
    y_of = {resource: index for index, resource in enumerate(RESOURCES)}
    fig, axis = plt.subplots(figsize=(18, 5))
    items = sorted(items, key=lambda item: (
        item["start"], item["resource"], int(item["node_id"])
    ))
    for item in items:
        duration = item["end"] - item["start"]
        axis.barh(
            y_of[item["resource"]], duration, left=item["start"], height=0.58,
            color=ITERATION_COLORS[item["iteration"] % len(ITERATION_COLORS)],
            edgecolor="black", alpha=0.5,
        )
        label = f"i{item['iteration']} c{item['node_id']}"
        if not compact_labels:
            label += f"\n{_short_ilp_command(command_names.get(item['node_id'], ''))}"
        axis.text(
            item["start"] + duration / 2, y_of[item["resource"]],
            label, ha="center", va="center", fontsize=5 if compact_labels else 6,
            rotation=90 if compact_labels and duration <= 2 else 0,
        )
    axis.set_xlim(0, x_limit)
    axis.set_yticks(range(len(RESOURCES)), RESOURCE_LABELS)
    axis.set_xlabel("ILP normalized schedule slot")
    axis.set_title(title)
    shown_iterations = sorted({int(item["iteration"]) for item in items})
    axis.legend(
        handles=[plt.Rectangle(
            (0, 0), 1, 1,
            facecolor=ITERATION_COLORS[index % len(ITERATION_COLORS)],
            edgecolor="black", alpha=0.5, label=f"iter {index}",
        ) for index in shown_iterations],
        loc="center left", bbox_to_anchor=(1.01, 0.5),
    )
    if command_names:
        command_text = "\n".join(
            command_names[node_id]
            for node_id in sorted(command_names, key=lambda value: int(value))
        )
        fig.text(0.01, -0.02, command_text, ha="left", va="top", fontsize=7, family="monospace")
    axis.grid(axis="x", alpha=0.2)
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)


def _plot_ilp_exact(solution_path: Path, output: Path) -> None:
    solution = json.loads(solution_path.read_text(encoding="utf-8"))
    _plot_ilp_items(
        solution_path,
        output,
        list(_exact_ilp_engine_phases(solution)),
        f"ILP exact solution (makespan={solution['makespan']}, II={solution['ii']})",
        float(solution["makespan"]),
    )


def _plot_ilp_unrolled(
    solution_path: Path, output: Path, iterations: int
) -> None:
    solution = json.loads(solution_path.read_text(encoding="utf-8"))
    items = [
        item for item in _expand_ilp_engine_phases(solution, iterations)
        if 0 <= int(item["iteration"]) < iterations
    ]
    x_limit = float(solution["makespan"]) + max(0, iterations - 1) * float(solution["ii"])
    items = [item for item in items if float(item["end"]) <= x_limit]
    _plot_ilp_items(
        solution_path,
        output,
        items,
        f"ILP unrolled schedule ({iterations} iterations, II={solution['ii']})",
        x_limit,
    )


def _plot_ilp(
    solution_path: Path, output: Path, iterations: int, limit: int | None = None
) -> None:
    """Compatibility entry point for reports that request an unrolled schedule."""
    _plot_ilp_unrolled(solution_path, output, iterations)


GREEDY_TIMING_RE = re.compile(
    r"^(?:p:)?(\d+)-(\d+)\s+\d+\s+([0-9]+(?:\.[0-9]+)?)\s+"
    r"([0-9]+(?:\.[0-9]+)?)$"
)


def _read_greedy_timing(path: Path) -> list[dict]:
    events = []
    if not path.exists():
        return events
    for line in path.read_text(encoding="utf-8").splitlines():
        match = GREEDY_TIMING_RE.match(line.strip())
        if match is None:
            continue
        iteration, node_id, start, duration = match.groups()
        events.append({
            "iteration": int(iteration), "node_id": node_id,
            "start": float(start), "duration": float(duration),
        })
    return events


def _annotate_greedy_measured_commands(
    events: list[dict], case_dir: Path, command_names: dict[str, str], solution: dict
) -> None:
    resource_of = {
        str(node_id): next(
            (phase["resource_name"] for phase in node["phases"]
             if phase["resource_name"] in RESOURCES),
            "other",
        )
        for node_id, node in solution["nodes"].items()
    }
    prologue = sorted(
        _read_greedy_timing(case_dir / "prologue.log"), key=lambda item: item["start"]
    )
    body = sorted(
        _read_greedy_timing(case_dir / "body.log"), key=lambda item: item["start"]
    )
    queues = defaultdict(list)
    for item in prologue:
        resource = resource_of.get(str(item["node_id"]), "other")
        if resource in RESOURCES:
            queues[resource].append(item)
    body_period = max((int(item["iteration"]) for item in body), default=-1) + 1
    for repeat in range(64):
        for item in body:
            resource = resource_of.get(str(item["node_id"]), "other")
            if resource not in RESOURCES:
                continue
            queues[resource].append({
                **item,
                "iteration": int(item["iteration"]) + repeat * max(body_period, 1),
                "end": float(item["start"]) + float(item["duration"]),
            })
    _apply_planned_prefix(
        events, queues, command_names, "greedy_resource_prefix"
    )


def _plot_greedy_timing(
    case_dir: Path, output: Path, timing_dir: Path | None = None,
    limit: int | None = None, iterations: int = 4,
) -> bool:
    annotations_path = case_dir / "01a_pipeline_annotations.json"
    companion = case_dir.parent / "ilp_stage2"
    solution_path = companion / "ilp_solution.json"
    if not annotations_path.exists() or not solution_path.exists():
        return False

    annotations = json.loads(annotations_path.read_text(encoding="utf-8"))
    solution = json.loads(solution_path.read_text(encoding="utf-8"))
    command_names = _ilp_command_names(solution_path)
    compact_labels = len(command_names) > 10
    resource_of = {}
    for node_id, node in solution["nodes"].items():
        resource_of[str(node_id)] = next(
            (phase["resource_name"] for phase in node["phases"]
             if phase["resource_name"] in RESOURCES),
            "other",
        )

    timing_dir = timing_dir or case_dir
    phases = [
        ("Prologue", _read_greedy_timing(timing_dir / "prologue.log")),
        ("Steady-state body", _read_greedy_timing(timing_dir / "body.log")),
        ("Epilogue", _read_greedy_timing(timing_dir / "epilogue.log")),
    ]
    phases = [(name, events) for name, events in phases if events]
    phases = [
        (name, [event for event in events if 0 <= int(event["iteration"]) < iterations])
        for name, events in phases
    ]
    phases = [(name, events) for name, events in phases if events]
    if limit is not None:
        remaining = limit
        limited_phases = []
        for name, events in phases:
            selected = sorted(events, key=lambda event: event["start"])[:remaining]
            if selected:
                limited_phases.append((name, selected))
            remaining -= len(selected)
            if remaining <= 0:
                break
        phases = limited_phases
    if not phases:
        return False

    resources = (*RESOURCES, "other")
    labels = (*RESOURCE_LABELS, "Other")
    fig, axes = plt.subplots(
        len(phases), 1, figsize=(19, max(4.2, 3.2 * len(phases))), squeeze=False
    )
    for axis, (phase_name, events) in zip(axes[:, 0], phases):
        y_of = {resource: index for index, resource in enumerate(resources)}
        present = []
        for event in events:
            iteration = event["iteration"]
            node_id = event["node_id"]
            resource = resource_of.get(node_id, "other")
            present.append(resource)
            axis.barh(
                y_of[resource], event["duration"], left=event["start"], height=0.58,
                color=ITERATION_COLORS[iteration % len(ITERATION_COLORS)],
                edgecolor="black", alpha=0.5,
            )
            short = _short_ilp_command(command_names.get(node_id, f"cmd_{node_id}"))
            label = f"i{iteration} c{node_id}"
            if not compact_labels:
                label += f"\n{short}"
            axis.text(
                event["start"] + event["duration"] / 2, y_of[resource],
                label, ha="center", va="center",
                fontsize=5 if compact_labels else 6,
                rotation=90 if compact_labels else 0,
            )
        shown = [resource for resource in resources if resource in present]
        axis.set_yticks([y_of[resource] for resource in shown],
                        [labels[resources.index(resource)] for resource in shown])
        axis.set_xlim(0, max(event["start"] + event["duration"] for event in events) * 1.02)
        axis.set_title(f"{phase_name} ({len(events)} commands)")
        axis.set_xlabel("Greedy Cost Model scheduled time")
        axis.grid(axis="x", alpha=0.2)
    config = json.loads((case_dir / "config.json").read_text(encoding="utf-8"))
    fig.suptitle(
        f"{case_dir.parent.name}: {config.get('mode')} stage{config.get('num_stages')} "
        "planned timing",
        fontsize=14,
    )
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return True


def _verify_stats(run_dir: Path, trace_dir: Path, output: Path) -> None:
    ignored = {"hostSeconds", "hostTickRate", "hostMemory", "hostInstRate", "hostOpRate"}

    def read(path):
        values = {}
        for line in path.read_text(errors="replace").splitlines():
            fields = line.split("#", 1)[0].split()
            if len(fields) >= 2:
                values[fields[0]] = " ".join(fields[1:])
        return values

    original = read(run_dir / "gem5/m5out/stats.txt")
    traced = read(trace_dir / "m5out/stats.txt")
    keys = (original.keys() | traced.keys()) - ignored
    mismatches = {
        key: {"original": original.get(key), "trace": traced.get(key)}
        for key in sorted(keys)
        if original.get(key) != traced.get(key)
    }
    output.write_text(
        json.dumps(
            {
                "semantic_match": not mismatches,
                "semantic_fields_compared": len(keys),
                "semantic_mismatches": mismatches,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if mismatches:
        raise RuntimeError(f"trace rerun differs in {len(mismatches)} semantic stats fields")


def _clock_ticks(run_dir: Path | None, trace: Path) -> int:
    candidates = [trace.parent / "stats.txt"]
    if run_dir is not None:
        candidates.append(run_dir / "gem5/m5out/stats.txt")
    for path in candidates:
        if not path.exists():
            continue
        for line in path.read_text(errors="replace").splitlines():
            if line.startswith("system.clk_domain.clock"):
                return int(line.split()[1])
    raise RuntimeError("Cannot determine gem5 clock period from stats.txt")


def _write_prediction_comparison(
    case_dir: Path,
    output_dir: Path,
    config: dict,
    events: list[dict],
    planned_image: Path | None,
    measured_image: Path | None,
) -> Path:
    manifest_path = case_dir / "run_manifest.json"
    relation = "run_manifest.json" if manifest_path.exists() else "explicit legacy trace argument"
    mapped = sum(
        event.get("command_id") is not None
        and event.get("command_mapping_source") != "vc_micro_op_aggregate"
        for event in events
    )
    lines = [
        f"# {case_dir.parent.name} {config.get('mode')} stage{config.get('num_stages', 0)}",
        "",
        "## Mapping",
        "",
        f"- Case/run relation: `{relation}`",
        f"- Displayed records: `{len(events)}` (first four logical iterations)",
        f"- Mapped planned commands: `{mapped}`",
        f"- Aggregated VC activity records: `{sum(event.get('command_mapping_source') == 'vc_micro_op_aggregate' for event in events)}`",
        "- ODMA/TC mapping: per-resource planned prefix.",
        "- VC expression: trace micro-ops are grouped by logical iteration into activity segments; an activity band is not claimed to be one TileLang command.",
        "- Planner time and gem5 cycle are different units; intervals below are not subtracted.",
        "",
        "## Gantt",
        "",
    ]
    if planned_image is not None and planned_image.exists():
        lines += [f"![Planned schedule]({planned_image.name})", ""]
    if measured_image is not None and measured_image.exists():
        lines += [f"![Measured first four iterations]({measured_image.name})", ""]
    lines += [
        "## First Four Iterations",
        "",
        "| # | Iter | Resource | Command/activity | Planned interval | Measured cycles | Active cycles | Mapping |",
        "|---:|---:|---|---|---:|---:|---:|---|",
    ]
    for index, event in enumerate(events):
        iteration = event.get("iteration", -1)
        iteration_text = "-" if int(iteration) < 0 else str(iteration)
        planned_interval = (
            f"{event['planned_start']}-{event['planned_end']}"
            if "planned_start" in event else "-"
        )
        measured_interval = f"{event['start_cycle']}-{event['end_cycle']}"
        command = event.get("command_id") or event.get("name", "-")
        lines.append(
            f"| {index} | {iteration_text} | {event['resource']} | `{command}` | "
            f"{planned_interval} | {measured_interval} | {event['duration_cycles']} | "
            f"{event.get('command_mapping_source', '-')} |"
        )
    output = output_dir / "prediction_vs_measured.md"
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-dir", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--max-operations", type=int)
    parser.add_argument("--num-iterations", type=int, default=4)
    parser.add_argument("--trace-if-missing", action="store_true")
    args = parser.parse_args()

    case_dir = args.case_dir.resolve()
    output_dir = (args.output_dir or case_dir / "visual").resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    config = json.loads((case_dir / "config.json").read_text(encoding="utf-8"))
    title = f"{config.get('mode', 'unknown')} stage{config.get('num_stages', 0)}"
    solution_path = case_dir / "ilp_solution.json"
    solution_data = (
        json.loads(solution_path.read_text(encoding="utf-8")) if solution_path.exists() else None
    )
    command_names = _ilp_command_names(solution_path) if solution_data is not None else {}
    mapping_solution = solution_data
    mapping_names = command_names
    if config.get("mode") in {"greedy", "serial"}:
        companion_solution = case_dir.parent / f"ilp_stage{config.get('num_stages', 2)}" / "ilp_solution.json"
        if config.get("mode") == "serial":
            companion_solution = case_dir.parent / "ilp_stage2" / "ilp_solution.json"
        if companion_solution.exists():
            mapping_solution = json.loads(companion_solution.read_text(encoding="utf-8"))
            mapping_names = _ilp_command_names(companion_solution)

    annotations_path = case_dir / "01a_pipeline_annotations.json"
    if not annotations_path.exists():
        companion_annotations = case_dir.parent / "ilp_stage2" / "01a_pipeline_annotations.json"
        if companion_annotations.exists():
            annotations_path = companion_annotations
    commands_per_iteration = (
        _annotation_command_count(annotations_path) if annotations_path.exists() else None
    )

    trace = args.trace
    trace_dir = None
    if trace is None and args.run_dir is not None:
        trace_dir = output_dir / "trace"
        trace = trace_dir / "m5out/operation_trace.log"
        if not trace.exists() and args.trace_if_missing:
            runner = Path(__file__).with_name("run_gem5_trace.sh")
            subprocess.run(
                ["bash", str(runner), str(args.run_dir.resolve()), str(trace_dir)], check=True
            )

    outputs = {}
    command_events = []
    engine_gantt = None
    if trace is not None and trace.exists():
        clock_ticks = _clock_ticks(args.run_dir.resolve() if args.run_dir else None, trace)
        parsed = parse_trace(trace, core=0, clock_ticks=clock_ticks)
        engine_events = parsed["engine_events"]
        high_level_events = [event for event in engine_events if event["resource"] != "vector_core"]
        if config.get("mode") == "ilp" and mapping_solution is not None:
            _annotate_measured_commands(
                high_level_events, mapping_solution, mapping_names,
                annotations_path, args.num_iterations,
            )
        elif config.get("mode") == "greedy" and mapping_solution is not None:
            _annotate_greedy_measured_commands(
                high_level_events, case_dir, mapping_names, mapping_solution
            )
        elif config.get("mode") == "serial" and mapping_solution is not None:
            _annotate_serial_commands(high_level_events, mapping_solution, mapping_names)
        else:
            for event in high_level_events:
                event["iteration"] = -1
                event["iteration_source"] = "no_planned_schedule"
                event["command_mapping_source"] = "no_planned_schedule"
        command_events = [
            event for event in high_level_events
            if 0 <= int(event.get("iteration", -1)) < args.num_iterations
        ]
        vector_events = [event for event in engine_events if event["resource"] == "vector_core"]
        if command_events:
            vector_window = (
                min(float(event["start_cycle"]) for event in command_events) - 16,
                max(float(event["end_cycle"]) for event in command_events),
            )
            vector_events = [
                event for event in vector_events
                if vector_window[0] <= float(event["start_cycle"]) <= vector_window[1]
            ]
        vector_commands = (
            _map_vector_commands(
                vector_events, mapping_solution, mapping_names,
                config.get("mode", "serial"), args.num_iterations, case_dir,
            ) if mapping_solution is not None else []
        )
        command_events.extend(vector_commands)
        raw_vector_events = vector_events
        command_events.sort(key=lambda event: float(event["start_cycle"]))
        command_events, command_window = select_command_window(command_events, None)
        memory_transactions = parsed["memory_transactions"]
        displayed_memory = (
            [event for event in memory_transactions
             if command_window[0] <= float(event["cycle"]) <= command_window[1]]
            if command_window is not None else []
        )
        engine_gantt = output_dir / "measured_engine_commands.png"
        vector_gantt = output_dir / "measured_vc_instructions.png"
        memory_timeline = output_dir / "measured_memory_transactions.png"
        plot_engine_gantt(command_events, engine_gantt, title, None)
        if raw_vector_events:
            plot_vector_instruction_gantt(raw_vector_events, vector_gantt, title)
        plot_memory_transactions(memory_transactions, memory_timeline, title, command_window)
        write_events_csv(command_events, output_dir / "engine_events.csv")
        write_events_csv(raw_vector_events, output_dir / "vector_instructions.csv")
        write_events_csv(displayed_memory, output_dir / "memory_transactions.csv")
        measured_prefix = {
            **parsed,
            "engine_events": command_events,
            "memory_transactions": displayed_memory,
        }
        (output_dir / "measured_trace.json").write_text(
            json.dumps(measured_prefix, indent=2) + "\n", encoding="utf-8"
        )
        mapped = sum(
            event.get("command_id") is not None
            and not str(event.get("command_mapping_source", "")).startswith("unmapped")
            for event in command_events
        )
        vc_aggregates = sum(
            event.get("resource") == "vector_core"
            for event in command_events
        )
        mapping_summary = {
            "requested_iterations": args.num_iterations,
            "commands_per_iteration": commands_per_iteration,
            "measured_commands": len(command_events),
            "mapped_commands": mapped,
            "vc_activity_records": vc_aggregates,
            "unmapped_commands": sum(
                int(event.get("iteration", -1)) < 0
                or str(event.get("command_mapping_source", "")).startswith("unmapped")
                for event in command_events
            ),
            "aggregated_vc_micro_ops": sum(
                event["resource"] == "vector_core" for event in engine_events
            ),
            "displayed_vc_micro_ops": len(raw_vector_events),
            "mapped_vc_micro_ops": sum(
                int(event.get("iteration", -1)) >= 0 for event in raw_vector_events
            ),
            "mapping": "ODMA/TC command template; VC static PC block plus planned command occurrence",
            "iteration_source": "planned command template",
        }
        (output_dir / "mapping_summary.json").write_text(
            json.dumps(mapping_summary, indent=2) + "\n", encoding="utf-8"
        )
        if engine_gantt.exists():
            outputs["engine_commands"] = str(engine_gantt)
        if vector_gantt.exists():
            outputs["vector_instructions"] = str(vector_gantt)
        if memory_timeline.exists():
            outputs["memory_transactions"] = str(memory_timeline)
        outputs["trace_data"] = str(output_dir / "measured_trace.json")
        outputs["mapping_summary"] = str(output_dir / "mapping_summary.json")
        outputs["event_counts"] = {
            "displayed_engine_commands": len(command_events),
            "displayed_memory_transactions": len(displayed_memory),
            "total_engine_commands": len(engine_events),
            "total_memory_transactions": len(memory_transactions),
        }
        outputs["displayed_cycle_window"] = command_window
        expected_vector = bool(
            solution_data
            and any(
                phase.get("resource_name") == "vector_core"
                for node in solution_data.get("nodes", {}).values()
                for phase in node.get("phases", [])
            )
        )
        outputs["engine_event_coverage"] = {
            "odma": "dmaPreProc -> dmaEventDone",
            "tensor_core": "tcStart -> TensorCore Calc done",
            "vector_core": (
                "Issuing -> Completed MinorExecute events"
                if any(event["resource"] == "vector_core" for event in engine_events)
                else "unavailable in this trace"
            ),
            "complete": not expected_vector or any(
                event["resource"] == "vector_core" for event in engine_events
            ),
        }
        outputs["unmatched_events"] = parsed["unmatched_events"]
        if args.run_dir is not None and trace_dir is not None:
            verification = output_dir / "trace_stats_verification.json"
            _verify_stats(args.run_dir.resolve(), trace_dir, verification)
            outputs["trace_verification"] = str(verification)

    planned_image = None
    if solution_path.exists():
        planned = output_dir / "planned_ilp.png"
        _plot_ilp_exact(solution_path, planned)
        outputs["planned"] = str(planned)
        planned_image = planned
        unrolled = output_dir / "planned_ilp_unrolled.png"
        _plot_ilp_unrolled(solution_path, unrolled, args.num_iterations)
        outputs["planned_unrolled"] = str(unrolled)
    if config.get("mode") == "greedy" and annotations_path.exists():
        planned_greedy = output_dir / "planned_greedy_order.png"
        if _plot_greedy_timing(
            case_dir, planned_greedy, limit=None,
            iterations=args.num_iterations,
        ):
            outputs["planned_greedy_timing"] = str(planned_greedy)
            planned_image = planned_greedy

    if command_events:
        comparison = _write_prediction_comparison(
            case_dir, output_dir, config, command_events, planned_image, engine_gantt
        )
        outputs["prediction_vs_measured"] = str(comparison)

    (output_dir / "visual_summary.json").write_text(
        json.dumps({"case_dir": str(case_dir), "outputs": outputs}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Visual outputs: {output_dir}")


if __name__ == "__main__":
    main()
