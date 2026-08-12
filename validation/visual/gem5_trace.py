"""Parse gem5 A4E debug events without assigning workload-specific command names."""

from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter, defaultdict, deque
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Patch


LINE_RE = re.compile(r"^\s*(\d+):\s+([^:]+):\s*(.*)$")
ODMA_START_RE = re.compile(
    r"\[createDmaCmd\].*srcAddr=(0x[0-9a-f]+),\s*"
    r"dstAddr=(0x[0-9a-f]+),\s*transLen=(\d+)", re.I
)
ODMA_EXEC_RE = re.compile(
    r"\[dmaPreProc\]\[(\d+)\]\[Time\]:\s*ODMA Pre Proc::.*"
    r"srcAddr=(0x[0-9a-f]+),\s*dstAddr=(0x[0-9a-f]+),\s*transLen=(\d+)", re.I
)
ODMA_END_RE = re.compile(r"\[dmaEventDone\]:\s*numDescs=0,\s*numCmds=\d+", re.I)
TC_START_RE = re.compile(
    r"tcStart\[(\d+)\]:\s*([^,]+),.*addrAct:\s*(0x[0-9a-f]+),\s*"
    r"addrWght:\s*(0x[0-9a-f]+),\s*addrLd:\s*(0x[0-9a-f]+)", re.I
)
TC_END_RE = re.compile(r"No\.(\d+)\s+TensorCore Calc done", re.I)
VECTOR_ISSUE_RE = re.compile(
    r"Issuing inst:\s*(.*?)\s+pc:\s*(0x[0-9a-f]+)\s*"
    r"\(([^)]+)\)\s+into FU\s+([A-Za-z0-9_]+)", re.I
)
VECTOR_COMPLETE_RE = re.compile(
    r"Completed inst:\s*(.*?)\s+pc:\s*(0x[0-9a-f]+)\s*\(([^)]+)\)", re.I
)
MEMORY_RE = re.compile(
    r"Action:\s*(ReadReq|WriteReq)\s*\[\s*(?:0x)?([0-9a-f]+)\s*:"
    r"\s*(?:0x)?([0-9a-f]+)\s*\]", re.I
)

ENGINE_COLORS = {
    "odma": "#4c78a8",
    "tensor": "#e45756",
    "vector": "#72b7b2",
}
ITERATION_COLORS = (
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
    "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
    "#aec7e8", "#ffbb78", "#98df8a", "#ff9896", "#c5b0d5",
    "#c49c94", "#f7b6d2", "#c7c7c7", "#dbdb8d", "#9edae5",
)
ACCESS_COLORS = {"read": "#1f77b4", "write": "#d62728"}
UNMAPPED_COLOR = "#b8b8b8"
COMMAND_RESOURCES = ("odma0", "odma1", "tensor_core", "vector_core")
VECTOR_LEAD_CYCLES = 16


def _core_component(component: str, core: int) -> bool:
    return bool(re.search(rf"\.cpus0*{core}(?:\.|$)", component))


def _component_core(component: str) -> int | None:
    match = re.search(r"\.cpus(\d+)(?:\.|$)", component)
    return int(match.group(1)) if match else None


def _odma_index(component: str) -> int | None:
    match = re.search(r"\.oDma([0-3])$", component, re.I)
    return int(match.group(1)) if match else None


def _memory_source(component: str) -> str | None:
    lower = component.lower()
    if ".lvsram.vlsu_port" in lower:
        return "vector"
    match = re.search(r"\.lvsram\.tc_port_([abc])$", lower)
    if match:
        return f"tensor.{match.group(1)}"
    match = re.search(r"\.lvsram\.odma([0-3])_port$", lower)
    if match:
        return f"odma{match.group(1)}"
    match = re.search(r"\.dram_ctrl\d+\.odma([0-3])_port$", lower)
    if match:
        return f"odma{match.group(1)}"
    return None


def memory_region(address: int) -> tuple[str, str | None]:
    ranges = (
        (0x04000000, 0x06000000, "wsram", "ping"),
        (0x06000000, 0x08000000, "wsram", "pong"),
        (0x08000000, 0x0A000000, "asram", "ping"),
        (0x0A000000, 0x0C000000, "asram", "pong"),
        (0x0C000000, 0x0D000000, "rsram", None),
    )
    for begin, end, memory, bank in ranges:
        if begin <= address < end:
            return memory, bank
    if address >= 0x100000000:
        return "dram", None
    return "unknown", None


def _vector_fu_names(trace_path: Path) -> dict[str, str]:
    config_path = trace_path.parent / "config.json"
    if not config_path.exists():
        return {}
    config = json.loads(config_path.read_text(errors="replace"))

    def find_pool(value):
        if isinstance(value, dict):
            if value.get("path") == "system.chips.cpus00.executeFuncUnits":
                return value
            for child in value.values():
                result = find_pool(child)
                if result is not None:
                    return result
        elif isinstance(value, list):
            for child in value:
                result = find_pool(child)
                if result is not None:
                    return result
        return None

    pool = find_pool(config)
    if pool is None:
        return {}
    names = {}
    for index, fu in enumerate(pool.get("funcUnits", [])):
        timings = fu.get("timings", [])
        description = timings[0].get("description", "") if timings else ""
        if description.startswith("Vec"):
            names[str(index)] = description
    return names


def _busy_cycles(events: list[dict]) -> float:
    intervals = sorted((float(event["start_cycle"]), float(event["end_cycle"]))
                       for event in events)
    if not intervals:
        return 0.0
    total = 0.0
    begin, end = intervals[0]
    for next_begin, next_end in intervals[1:]:
        if next_begin <= end:
            end = max(end, next_end)
        else:
            total += end - begin
            begin, end = next_begin, next_end
    return total + end - begin


def parse_trace(path: Path, core: int = 0, clock_ticks: int = 1000) -> dict:
    vector_fu_names = _vector_fu_names(path)
    pending_odma: dict[int, deque] = defaultdict(deque)
    pending_tensor = {}
    pending_vector: dict[str, dict] = {}
    engines = []
    transactions = []
    unmatched = defaultdict(int)

    def cycle(tick: str) -> float:
        return int(tick) / clock_ticks

    with path.open(errors="replace") as stream:
        for line_number, line in enumerate(stream, 1):
            match = LINE_RE.match(line)
            if match is None:
                continue
            tick_text, component, message = match.groups()
            at_cycle = cycle(tick_text)

            if _core_component(component, core):
                odma = _odma_index(component)
                if odma is not None:
                    start = ODMA_START_RE.search(message)
                    if start:
                        src, dst, length = start.groups()
                        pending_odma[odma].append({
                            "kind": "odma", "resource": f"odma{odma}",
                            "name": f"ODMA{odma}", "submit_cycle": at_cycle,
                            "start_cycle": at_cycle,
                            "src": src, "dst": dst, "trans_len": int(length),
                            "submit_line": line_number, "start_line": line_number,
                        })
                    else:
                        execution = ODMA_EXEC_RE.search(message)
                        if execution:
                            _internal_cycle, src, dst, length = execution.groups()
                            candidate = next(
                                (event for event in pending_odma[odma]
                                 if "execution_start_cycle" not in event), None
                            )
                            if candidate is None:
                                unmatched["odma_execution_start"] += 1
                            else:
                                candidate["execution_start_cycle"] = at_cycle
                                candidate["start_cycle"] = at_cycle
                                candidate["start_line"] = line_number
                                candidate["queue_cycles"] = at_cycle - candidate["submit_cycle"]
                                if (candidate["src"].lower(), candidate["dst"].lower(),
                                        candidate["trans_len"]) != (
                                            src.lower(), dst.lower(), int(length)):
                                    unmatched["odma_execution_identity"] += 1
                        elif ODMA_END_RE.search(message):
                            if pending_odma[odma]:
                                event = pending_odma[odma].popleft()
                                event.update(end_cycle=at_cycle,
                                             duration_cycles=at_cycle - event["start_cycle"],
                                             end_line=line_number)
                                event["name"] += f" transLen={event['trans_len']}"
                                engines.append(event)
                            else:
                                unmatched["odma_end"] += 1
                    continue

                if component.lower().endswith(".tensor"):
                    start = TC_START_RE.search(message)
                    if start:
                        sequence, opcode, activation, weight, accumulator = start.groups()
                        pending_tensor[int(sequence)] = {
                            "kind": "tensor", "resource": "tensor_core",
                            "name": opcode.strip(), "sequence": int(sequence),
                            "start_cycle": at_cycle, "activation": activation,
                            "weight": weight, "accumulator": accumulator,
                            "start_line": line_number,
                        }
                    else:
                        end = TC_END_RE.search(message)
                        if end and int(end.group(1)) in pending_tensor:
                            event = pending_tensor.pop(int(end.group(1)))
                            event.update(end_cycle=at_cycle,
                                         duration_cycles=at_cycle - event["start_cycle"],
                                         end_line=line_number)
                            engines.append(event)
                        elif end:
                            unmatched["tensor_end"] += 1
                    continue

                if component.lower().endswith(".execute"):
                    issue = VECTOR_ISSUE_RE.search(message)
                    complete = VECTOR_COMPLETE_RE.search(message)
                    if issue:
                        identity, pc, instruction, fu = issue.groups()
                        fu_name = vector_fu_names.get(fu, fu)
                        is_vector_fu = fu_name.startswith("Vec")
                        # Named-FU guide traces and synthetic fixtures do not
                        # necessarily provide a config.json mapping.
                        if is_vector_fu or (
                            not vector_fu_names and instruction.lower().startswith("v")
                        ):
                            pending_vector[identity] = {
                                "kind": "vector", "resource": "vector_core",
                                "name": instruction, "fu": fu, "fu_name": fu_name,
                                "pc": pc.lower(),
                                "dynamic_identity": identity,
                                "start_cycle": at_cycle, "start_line": line_number,
                            }
                    elif complete:
                        identity, _pc, _instruction = complete.groups()
                        if identity in pending_vector:
                            event = pending_vector.pop(identity)
                            event.update(end_cycle=at_cycle,
                                         duration_cycles=at_cycle - event["start_cycle"],
                                         end_line=line_number)
                            engines.append(event)

            transaction = MEMORY_RE.search(message)
            source = _memory_source(component)
            transaction_core = _component_core(component)
            if transaction and source and transaction_core in (None, core):
                access, begin_text, end_text = transaction.groups()
                begin, end = int(begin_text, 16), int(end_text, 16)
                if end < begin:
                    unmatched["memory_range"] += 1
                    continue
                memory, bank = memory_region(begin)
                transactions.append({
                    "cycle": at_cycle, "tick": int(tick_text),
                    "access": "read" if access.lower() == "readreq" else "write",
                    "source": source, "component": component,
                    "memory": memory, "bank": bank,
                    "start_address": f"0x{begin:x}", "end_address": f"0x{end:x}",
                    "bytes": end - begin + 1, "line": line_number,
                })

    remaining_odma = sum(len(queue) for queue in pending_odma.values())
    remaining_vector = len(pending_vector)
    if remaining_odma:
        unmatched["odma_start"] += remaining_odma
    if pending_tensor:
        unmatched["tensor_start"] += len(pending_tensor)
    if remaining_vector:
        unmatched["vector_start"] += remaining_vector
    engines = sorted(engines, key=lambda event: event["start_cycle"])
    vector_events = [event for event in engines if event["resource"] == "vector_core"]
    vector_fu_busy_cycles = {
        fu_name: _busy_cycles([
            event for event in vector_events
            if event.get("fu_name", event.get("fu")) == fu_name
        ])
        for fu_name in sorted({
            event.get("fu_name", event.get("fu")) for event in vector_events
        })
    }
    vector_fu_instruction_cycles = {
        fu_name: sum(
            float(event["duration_cycles"])
            for event in vector_events
            if event.get("fu_name", event.get("fu")) == fu_name
        )
        for fu_name in vector_fu_busy_cycles
    }
    _assign_iterations(engines)
    return {
        "clock_ticks": clock_ticks,
        "core": core,
        "engine_events": engines,
        "memory_transactions": sorted(transactions, key=lambda event: event["cycle"]),
        "unmatched_events": dict(unmatched),
        "vector_fu_names": vector_fu_names,
        "vector_fu_busy_cycles": vector_fu_busy_cycles,
        "vector_fu_instruction_cycles": vector_fu_instruction_cycles,
        "vector_core_busy_cycles": _busy_cycles(vector_events),
    }


def _assign_iterations(events: list[dict]) -> None:
    """Infer source iterations from repeated command occurrence counts."""
    def signature(event: dict) -> tuple:
        if event["kind"] == "odma":
            return event["resource"], event["kind"], int(event["trans_len"])
        if event["kind"] == "vector":
            return event["resource"], event["kind"], event["name"], event.get("fu")
        return event["resource"], event["kind"], event["name"]

    counts = Counter(signature(event) for event in events)
    repeated_counts = [count for count in counts.values() if count > 1]
    iteration_count = math.gcd(*repeated_counts) if repeated_counts else 0
    # A gcd of one gives no useful repeated iteration structure.
    if iteration_count > 1:
        repeated_signatures = {
            key for key, count in counts.items()
            if count >= iteration_count and count % iteration_count == 0
        }
        repeated_resource_counts = Counter(
            event["resource"] for event in events
            if signature(event) in repeated_signatures
        )
        resource_occurrences = defaultdict(int)
        repeated_events = [
            event for event in events if signature(event) in repeated_signatures
        ]
        first_repeated_start = min(event["start_cycle"] for event in repeated_events)
        last_repeated_start = max(event["start_cycle"] for event in repeated_events)
        for event in events:
            key = signature(event)
            if key in repeated_signatures:
                occurrence = resource_occurrences[event["resource"]]
                resource_occurrences[event["resource"]] += 1
                commands_per_iteration = (
                    repeated_resource_counts[event["resource"]] // iteration_count
                )
                event["iteration"] = occurrence // commands_per_iteration
                event["iteration_source"] = "command_occurrence_count"
                event["commands_per_iteration"] = commands_per_iteration
            else:
                # Non-repeating setup/output commands are attached to the
                # nearest boundary iteration without changing the inferred gcd.
                event["iteration"] = 0 if event["start_cycle"] <= first_repeated_start else iteration_count - 1
                event["iteration_source"] = (
                    "prologue_boundary" if event["start_cycle"] <= first_repeated_start
                    else "epilogue_boundary" if event["start_cycle"] >= last_repeated_start
                    else "non_repeating_boundary"
                )
                event["commands_per_iteration"] = 0
        return

    # Small/incomplete traces do not contain enough occurrences for counting;
    # retain a completion-based fallback for them.
    tensors = [event for event in events if event["kind"] == "tensor"]
    if not tensors:
        for index, event in enumerate(events):
            event["iteration"] = index
            event["iteration_source"] = "command_order_no_tensor_anchor"
        return

    base_sequence = min(int(event["sequence"]) for event in tensors)
    tensor_boundaries = sorted(
        (
            float(event["end_cycle"]),
            int(event["sequence"]) - base_sequence,
        )
        for event in tensors
    )
    last_iteration = tensor_boundaries[-1][1]
    for event in events:
        match = next(
            (iteration for end_cycle, iteration in tensor_boundaries
             if float(event["start_cycle"]) <= end_cycle),
            None,
        )
        if match is None:
            event["iteration"] = last_iteration + 1
            event["iteration_source"] = "after_last_tensor_anchor"
        else:
            event["iteration"] = match
            event["iteration_source"] = "tensor_completion_anchor"


def select_command_window(events: list[dict], limit: int | None) -> tuple[list[dict], tuple[float, float] | None]:
    selected = [event for event in events if event["resource"] in COMMAND_RESOURCES]
    accelerator = [event for event in selected if event["resource"] != "vector_core"]
    if accelerator:
        # Exclude boot/setup vector instructions while retaining a vector
        # command issued immediately before the first asynchronous engine op.
        anchor = min(float(event.get("submit_cycle", event["start_cycle"]))
                     for event in accelerator)
        selected = [
            event for event in selected
            if event["resource"] != "vector_core"
            or float(event["start_cycle"]) >= anchor - VECTOR_LEAD_CYCLES
        ]
        selected.sort(key=lambda event: float(event["start_cycle"]))
    if limit is not None:
        selected = selected[:limit]
    if not selected:
        return selected, None
    return selected, (
        min(float(event["start_cycle"]) for event in selected),
        max(float(event["end_cycle"]) for event in selected),
    )


def plot_engine_gantt(events: list[dict], output: Path, title: str, limit: int | None) -> None:
    selected, _window = select_command_window(events, limit)
    if not selected:
        return
    y_of = {resource: index for index, resource in enumerate(COMMAND_RESOURCES)}
    vector_fus = sorted({
        event.get("fu_name", event.get("fu", "Vec"))
        for event in selected if event["resource"] == "vector_core"
    })
    if len(vector_fus) <= 1:
        vector_offsets = {name: 0.0 for name in vector_fus}
    else:
        step = 0.5 / (len(vector_fus) - 1)
        vector_offsets = {
            name: -0.25 + index * step for index, name in enumerate(vector_fus)
        }
    origin = min(event["start_cycle"] for event in selected)
    fig, axis = plt.subplots(figsize=(19, max(4, 1.05 * len(COMMAND_RESOURCES))))
    for index, event in enumerate(selected):
        start = event["start_cycle"] - origin
        y = y_of[event["resource"]]
        height = 0.58
        if event["resource"] == "vector_core":
            fu_name = event.get("fu_name", event.get("fu", "Vec"))
            y += vector_offsets[fu_name]
            height = min(0.18, 0.5 / max(1, len(vector_fus)))
        iteration = int(event.get("iteration", -1))
        color = (
            UNMAPPED_COLOR
            if iteration < 0
            else ITERATION_COLORS[iteration % len(ITERATION_COLORS)]
        )
        activity_segments = event.get("activity_segments")
        if activity_segments:
            for segment_start, segment_end in activity_segments:
                axis.barh(
                    y, segment_end - segment_start,
                    left=segment_start - origin, height=height, color=color,
                    edgecolor="none", alpha=0.65,
                )
            axis.barh(
                y, event["end_cycle"] - event["start_cycle"],
                left=start, height=height, color="none", edgecolor="black", alpha=0.5,
            )
        else:
            axis.barh(y, event["duration_cycles"], left=start,
                      height=height, color=color,
                      edgecolor="black", alpha=0.5)
        # Dense command timelines become unreadable long before 200 labels.
        # Keep the interval/iteration information and omit in-bar text once the
        # plot is dense; the adjacent CSV retains every command label.
        if len(selected) > 40:
            continue
        if event.get("short_command"):
            short_command = str(event["short_command"])
            if len(short_command) > 32:
                short_command = short_command[:29] + "..."
            command = f"{event['command_id']}\n{short_command}"
        elif event["kind"] == "odma":
            command = f"{event['resource'].upper()} {event['trans_len']}B"
        elif event["kind"] == "tensor":
            command = f"{event['name']} seq={event['sequence']}"
        else:
            command = (
                f"{event['name']}\n{event.get('fu_name', event['fu'])} {event['pc']}"
            )
        iteration_label = "unmapped" if iteration < 0 else f"i{iteration}"
        label = f"#{index} {iteration_label}\n{command}"
        rotation = 90 if event["duration_cycles"] < 80 else 0
        label_width = event["end_cycle"] - event["start_cycle"]
        axis.text(start + label_width / 2, y,
                  label, ha="center", va="center", fontsize=6, rotation=rotation)
    axis.set_yticks(range(len(COMMAND_RESOURCES)), [
        r.replace("tensor_core", "TC").replace("vector_core", "VC").upper()
        for r in COMMAND_RESOURCES
    ])
    axis.set_xlabel("Cycle relative to first displayed command")
    axis.set_title(f"{title} - observed paired engine events")
    iterations = sorted({int(event.get("iteration", -1)) for event in selected})
    axis.legend(
        handles=[Patch(
            facecolor=(UNMAPPED_COLOR if iteration < 0 else
                       ITERATION_COLORS[iteration % len(ITERATION_COLORS)]),
            edgecolor="black", alpha=0.5,
            label="unmapped VC command/activity" if iteration < 0 else f"iter {iteration}",
        ) for iteration in iterations],
        loc="center left", bbox_to_anchor=(1.01, 0.5),
        ncols=max(1, (len(iterations) + 9) // 10),
    )
    axis.grid(axis="x", alpha=0.2)
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_vector_instruction_gantt(events: list[dict], output: Path, title: str) -> None:
    """Plot paired MinorExecute instructions on one track per configured vector FU."""
    if not events:
        return
    selected = sorted(events, key=lambda event: float(event["start_cycle"]))
    fu_names = sorted({
        event.get("fu_name", event.get("fu", "Vec")) for event in selected
    })
    y_of = {name: index for index, name in enumerate(fu_names)}
    origin = min(float(event["start_cycle"]) for event in selected)
    fig, axis = plt.subplots(figsize=(19, max(3.5, 0.75 * len(fu_names))))
    for event in selected:
        iteration = int(event.get("iteration", -1))
        color = (
            UNMAPPED_COLOR if iteration < 0
            else ITERATION_COLORS[iteration % len(ITERATION_COLORS)]
        )
        fu_name = event.get("fu_name", event.get("fu", "Vec"))
        axis.barh(
            y_of[fu_name], float(event["duration_cycles"]),
            left=float(event["start_cycle"]) - origin, height=0.58,
            color=color, edgecolor="black", linewidth=0.15, alpha=0.5,
        )
    axis.set_yticks(range(len(fu_names)), fu_names)
    axis.set_xlabel("Cycle relative to first displayed VC instruction")
    axis.set_title(f"{title} - paired MinorExecute issue/completion")
    iterations = sorted({int(event.get("iteration", -1)) for event in selected})
    axis.legend(
        handles=[Patch(
            facecolor=(UNMAPPED_COLOR if iteration < 0 else
                       ITERATION_COLORS[iteration % len(ITERATION_COLORS)]),
            edgecolor="black", alpha=0.5,
            label="unmapped" if iteration < 0 else f"iter {iteration}",
        ) for iteration in iterations],
        loc="center left", bbox_to_anchor=(1.01, 0.5),
    )
    axis.grid(axis="x", alpha=0.2)
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_memory_transactions(
    events: list[dict], output: Path, title: str, window: tuple[float, float] | None = None
) -> None:
    selected = events
    if window is not None:
        selected = [event for event in events if window[0] <= float(event["cycle"]) <= window[1]]
    if not selected:
        return
    lanes = sorted({f"{e['memory']}.{e['bank'] or '-'}" for e in selected})
    y_of = {lane: index for index, lane in enumerate(lanes)}
    origin = window[0] if window is not None else min(event["cycle"] for event in selected)
    fig, axis = plt.subplots(figsize=(19, max(4, 0.8 * len(lanes))))
    for event in selected:
        lane = f"{event['memory']}.{event['bank'] or '-'}"
        axis.vlines(event["cycle"] - origin, y_of[lane] - 0.3, y_of[lane] + 0.3,
                    color=ACCESS_COLORS[event["access"]], alpha=0.5, linewidth=1)
    axis.set_yticks(range(len(lanes)), lanes)
    axis.set_xlabel("Cycle relative to first displayed command")
    axis.set_title(f"{title} - memory requests during displayed command window")
    axis.legend(handles=[Patch(color=color, alpha=0.5, label=access)
                         for access, color in ACCESS_COLORS.items()])
    axis.grid(axis="x", alpha=0.2)
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)


def write_events_csv(events: list[dict], path: Path) -> None:
    fields = sorted({key for event in events for key in event})
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(events)
