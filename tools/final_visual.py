import argparse
import json
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt

ITERATION_COLORS = ["#4e79a7", "#f28e2b", "#e15759", "#76b7b2", "#ffffff9c", "#3d3d3d51"]
BANK_COLORS = {"ping": "#ffffff80", "pong": "#00000080"}
GANTT_BANK_COLORS = {"ping": "#ffffff80", "pong": "#00000080"}
RESOURCE_ORDER = [
    "asram.in",
    "asram.out",
    "odma1",
    "odma0",
    "wsram.in",
    "wsram.out",
    "tensor_core",
    "vector_core",
]
MEMORY_PORT_IDS = {
    6: "wsram.in",
    7: "wsram.out",
    8: "asram.in",
    9: "asram.out",
}
MEMORY_INPUT_PORTS = {"wsram.in", "asram.in"}
MEMORY_OUTPUT_PORTS = {"wsram.out", "asram.out"}
BANK_LANES = ["asram.ping", "asram.pong", "wsram.ping", "wsram.pong"]


def _capacity_label(solution, memory):
    capacity = solution.get("bank_capacity", {}).get(memory)
    return capacity if capacity is not None else "unknown"


def _ensure_parent_dir(save_path):
    Path(save_path).parent.mkdir(parents=True, exist_ok=True)


def _other_bank(bank):
    if bank is None:
        return None
    return "pong" if bank == "ping" else "ping"


def _rotated_bank(start_bank, iter_idx):
    if start_bank is None:
        return None
    if iter_idx % 2 == 0:
        return start_bank
    return _other_bank(start_bank)


def _bank_slot_period(solution):
    ii = solution["ii"]
    period = solution.get("bank_slot_period", 2 * ii)
    return period if period and period > 0 else 2 * ii


def _bank_for_slot(start_bank, slot, ii):
    if start_bank is None:
        return None
    return start_bank if slot < ii else _other_bank(start_bank)


def _bank_for_time(start_bank, absolute_time, ii, bank_slot_period):
    if start_bank is None:
        return None
    slot = absolute_time % bank_slot_period
    return _bank_for_slot(start_bank, slot, ii)


def _bank_segments(start_bank, start, end, ii, bank_slot_period):
    if start_bank is None or end <= start:
        return []

    segments = []
    cur = start
    while cur < end:
        slot = cur % bank_slot_period
        bank = _bank_for_slot(start_bank, slot, ii)
        if slot < ii:
            next_boundary = cur + (ii - slot)
        else:
            next_boundary = cur + (bank_slot_period - slot)
        seg_end = min(end, next_boundary)
        if seg_end <= cur:
            seg_end = end
        segments.append((cur, seg_end, bank))
        cur = seg_end
    return segments


def _resource_name_from_id(resource_id):
    return MEMORY_PORT_IDS.get(resource_id)


def _resource_order(solution):
    present = set()
    for node in solution["nodes"].values():
        for phase in node["phases"]:
            present.add(phase["resource_name"])
    ordered = [name for name in RESOURCE_ORDER if name in present]
    extras = [name for name in present if name not in ordered]
    ordered.extend(sorted(extras))
    return ordered


def _build_phase_bank_maps(solution):
    maps = {
        "writer_phase": defaultdict(set),
        "reader_phase": defaultdict(set),
        "writer_resource": defaultdict(set),
        "reader_resource": defaultdict(set),
    }
    for flow in solution["flows"]:
        bank = flow.get("start_bank", flow.get("bank"))
        if bank is None:
            continue

        prod = flow.get("prod")
        cons = flow.get("cons")
        p_in = flow.get("p_in")
        p_out = flow.get("p_out")
        write_resource = _resource_name_from_id(flow.get("write_resource"))
        read_resource = _resource_name_from_id(flow.get("read_resource"))

        if flow.get("kind") != "resident" and prod is not None:
            prod_key = str(prod)
            if p_in is not None:
                maps["writer_phase"][(prod_key, p_in)].add(bank)
            if write_resource is not None:
                maps["writer_resource"][(prod_key, write_resource)].add(bank)

        if cons is not None:
            cons_key = str(cons)
            if p_out is not None:
                maps["reader_phase"][(cons_key, p_out)].add(bank)
            if read_resource is not None:
                maps["reader_resource"][(cons_key, read_resource)].add(bank)
    return maps


def _phase_start_banks(node_id, phase, phase_bank_maps):
    node_key = str(node_id)
    phase_id = phase.get("phase_id")
    resource_name = phase["resource_name"]
    banks = set()

    if resource_name in MEMORY_INPUT_PORTS:
        if phase_id is not None:
            banks.update(phase_bank_maps["writer_phase"].get((node_key, phase_id), set()))
        banks.update(phase_bank_maps["writer_resource"].get((node_key, resource_name), set()))
    elif resource_name in MEMORY_OUTPUT_PORTS:
        if phase_id is not None:
            banks.update(phase_bank_maps["reader_phase"].get((node_key, phase_id), set()))
        banks.update(phase_bank_maps["reader_resource"].get((node_key, resource_name), set()))

    return sorted(banks)


def _draw_segmented_bank_overlay(ax, y, start, end, start_banks, ii, bank_slot_period, height=0.55, zorder=2):
    if not start_banks or end <= start:
        return

    stripe_height = height / max(1, len(start_banks))
    bottom = y - height / 2
    for stripe_idx, start_bank in enumerate(start_banks):
        stripe_bottom = bottom + stripe_idx * stripe_height
        for seg_start, seg_end, bank in _bank_segments(start_bank, start, end, ii, bank_slot_period):
            ax.broken_barh(
                [(seg_start, seg_end - seg_start)],
                (stripe_bottom, stripe_height),
                facecolors=GANTT_BANK_COLORS[bank],
                edgecolors="none",
                zorder=zorder,
            )


def _draw_rotated_bank_overlay(ax, y, start, end, start_banks, iter_idx, height=0.55, zorder=2):
    if not start_banks or end <= start:
        return

    rotated_banks = [_rotated_bank(bank, iter_idx) for bank in start_banks]
    stripe_height = height / max(1, len(rotated_banks))
    bottom = y - height / 2
    for stripe_idx, bank in enumerate(rotated_banks):
        stripe_bottom = bottom + stripe_idx * stripe_height
        ax.broken_barh(
            [(start, end - start)],
            (stripe_bottom, stripe_height),
            facecolors=GANTT_BANK_COLORS[bank],
            edgecolors="none",
            zorder=zorder,
        )


def _gantt_label_lines(node_id, iter_idx, phase, phase_bank_maps):
    lines = [f"i{iter_idx}:{node_id}"]
    start_banks = _phase_start_banks(node_id, phase, phase_bank_maps)
    if len(start_banks) == 1:
        lines.append(_rotated_bank(start_banks[0], iter_idx))
    return "\n".join(lines)


def _plot_base_bars(ax, solution, num_iterations, resources):
    y_of = {name: idx for idx, name in enumerate(resources)}
    ii = solution["ii"]
    for iter_idx in range(num_iterations):
        shift = iter_idx * ii
        color = ITERATION_COLORS[iter_idx % len(ITERATION_COLORS)]
        for node_id in sorted(solution["nodes"], key=lambda x: solution["nodes"][x]["start"]):
            node = solution["nodes"][node_id]
            hatch = "--" if len(node["phases"]) > 1 else None
            links = []
            for phase in node["phases"]:
                if phase["resource_name"] not in y_of:
                    continue
                y = y_of[phase["resource_name"]]
                start = phase["start"] + shift
                end = phase["end"] + shift
                ax.barh(
                    y,
                    end - start,
                    left=start,
                    height=0.55,
                    color=color,
                    edgecolor="black",
                    hatch=hatch,
                    alpha=0.9,
                    zorder=1,
                )
                links.append((start, end, y))
            if len(links) > 1:
                links.sort()
                ax.plot(
                    [links[0][0], links[-1][1]],
                    [max(v for _, _, v in links) + 0.34] * 2,
                    color="#222",
                    linestyle="--",
                    linewidth=1.2,
                )
    return y_of


def plot_gantt(solution, num_iterations=4, save_path="final_out/ilp4_gantt_final.png"):
    _ensure_parent_dir(save_path)
    ii = solution["ii"]
    resources = _resource_order(solution)
    phase_bank_maps = _build_phase_bank_maps(solution)

    fig, ax = plt.subplots(figsize=(20, 7))
    y_of = _plot_base_bars(ax, solution, num_iterations, resources)

    for iter_idx in range(num_iterations):
        shift = iter_idx * ii
        for node_id in sorted(solution["nodes"], key=lambda x: solution["nodes"][x]["start"]):
            node = solution["nodes"][node_id]
            for phase in node["phases"]:
                resource_name = phase["resource_name"]
                if resource_name not in y_of:
                    continue
                y = y_of[resource_name]
                start = phase["start"] + shift
                end = phase["end"] + shift
                start_banks = _phase_start_banks(node_id, phase, phase_bank_maps)
                if start_banks:
                    _draw_rotated_bank_overlay(
                        ax,
                        y,
                        start,
                        end,
                        start_banks,
                        iter_idx,
                        height=0.55,
                        zorder=2,
                    )
                ax.text(
                    start + (end - start) / 2,
                    y - 0.01,
                    _gantt_label_lines(node_id, iter_idx, phase, phase_bank_maps),
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white",
                    fontweight="bold",
                    zorder=4,
                    linespacing=1.05,
                )

    for t in range(num_iterations + 1):
        ax.axvline(t * ii, color="#bbbbbb", linestyle="--", linewidth=1)

    ax.set_yticks(range(len(resources)))
    ax.set_yticklabels(resources)
    ax.set_xlabel("Absolute Time")
    ax.set_ylabel("Resource")
    ax.set_title(
        f"ILP4 Final Gantt ({num_iterations} iterations, II={ii}, "
        f"WSRAM_CAPACITY={_capacity_label(solution, 'wsram')}, "
        f"ASRAM_CAPACITY={_capacity_label(solution, 'asram')})"
    )
    handles = [
        plt.Rectangle(
            (0, 0),
            1,
            1,
            facecolor=ITERATION_COLORS[i % len(ITERATION_COLORS)],
            edgecolor="black",
            label=f"iter {i}",
        )
        for i in range(num_iterations)
    ]
    handles.append(
        plt.Rectangle((0, 0), 1, 1, facecolor=GANTT_BANK_COLORS["ping"], edgecolor="#666", label="ping overlay")
    )
    handles.append(
        plt.Rectangle((0, 0), 1, 1, facecolor=GANTT_BANK_COLORS["pong"], edgecolor="#666", label="pong overlay")
    )
    ax.legend(handles=handles, loc="upper right")
    plt.tight_layout()
    plt.savefig(save_path, dpi=220, bbox_inches="tight")
    plt.close()


def plot_sram_io(solution, num_iterations=4, save_path="final_out/ilp4_sram_io_final.png"):
    _ensure_parent_dir(save_path)
    ii = solution["ii"]
    lanes = ["asram.in", "asram.out", "wsram.in", "wsram.out"]
    y_of = {lane: idx for idx, lane in enumerate(lanes)}
    phase_bank_maps = _build_phase_bank_maps(solution)

    fig, ax = plt.subplots(figsize=(20, 5.4))
    for iter_idx in range(num_iterations):
        shift = iter_idx * ii
        color = ITERATION_COLORS[iter_idx % len(ITERATION_COLORS)]
        for node_id, node in sorted(solution["nodes"].items(), key=lambda item: item[1]["start"]):
            for phase in node["phases"]:
                resource_name = phase["resource_name"]
                if resource_name not in y_of:
                    continue
                y = y_of[resource_name]
                start = phase["start"] + shift
                end = phase["end"] + shift
                ax.barh(y, end - start, left=start, height=0.58, color=color, edgecolor="black", alpha=0.9, zorder=1)
                start_banks = _phase_start_banks(node_id, phase, phase_bank_maps)
                if start_banks:
                    _draw_rotated_bank_overlay(
                        ax,
                        y,
                        start,
                        end,
                        start_banks,
                        iter_idx,
                        height=0.58,
                        zorder=2,
                    )
                ax.text(
                    start + (end - start) / 2,
                    y - 0.02,
                    f"i{iter_idx}:{node_id}",
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white",
                    fontweight="bold",
                    zorder=4,
                )

    for t in range(num_iterations + 1):
        ax.axvline(t * ii, color="#bbbbbb", linestyle="--", linewidth=1)

    ax.set_yticks(range(len(lanes)))
    ax.set_yticklabels(lanes)
    ax.set_xlabel("Absolute Time")
    ax.set_ylabel("SRAM Port")
    ax.set_title(
        f"ILP4 SRAM IO ({num_iterations} iterations, II={ii}, "
        f"WSRAM_CAPACITY={_capacity_label(solution, 'wsram')}, "
        f"ASRAM_CAPACITY={_capacity_label(solution, 'asram')})"
    )
    handles = [
        plt.Rectangle(
            (0, 0),
            1,
            1,
            facecolor=ITERATION_COLORS[i % len(ITERATION_COLORS)],
            edgecolor="black",
            label=f"iter {i}",
        )
        for i in range(num_iterations)
    ]
    handles.append(
        plt.Rectangle((0, 0), 1, 1, facecolor=GANTT_BANK_COLORS["ping"], edgecolor="#666", label="ping overlay")
    )
    handles.append(
        plt.Rectangle((0, 0), 1, 1, facecolor=GANTT_BANK_COLORS["pong"], edgecolor="#666", label="pong overlay")
    )
    ax.legend(handles=handles, loc="upper right")
    plt.tight_layout()
    plt.savefig(save_path, dpi=220, bbox_inches="tight")
    plt.close()


def _entry_first_time(entry):
    segments = entry["resident"] + entry["write"] + entry["read"]
    if not segments:
        return float("inf")
    return min(start for start, _ in segments)


def _entry_label(flow, iter_idx):
    if flow.get("kind") == "resident":
        return f"flow{flow['idx']} resident"
    return f"i{iter_idx} flow{flow['idx']} p{flow.get('prod')} c{flow.get('cons')}"


def plot_sram_flows(solution, num_iterations=4, save_path="final_out/ilp4_sram_final.png"):
    _ensure_parent_dir(save_path)
    ii = solution["ii"]
    flows = sorted(solution["flows"], key=lambda x: x["idx"])
    horizon = max(
        ii * num_iterations,
        max(
            (
                (flow["read_end"] if flow.get("kind") == "resident" else flow["release_time"]) + (num_iterations - 1) * ii
                for flow in flows
            ),
            default=0,
        ),
    )

    lane_entries = {lane: {} for lane in BANK_LANES}
    for flow in flows:
        start_bank = flow.get("start_bank", flow.get("bank"))
        memory_name = flow["memory_name"]
        for iter_idx in range(num_iterations):
            iter_bank = _rotated_bank(start_bank, iter_idx)
            key = (iter_idx, flow["idx"])
            if flow.get("kind") == "resident":
                lane = f"{memory_name}.{iter_bank}"
                if lane not in lane_entries:
                    continue
                entry = lane_entries[lane].setdefault(
                    key, {"flow": flow, "iter_idx": iter_idx, "resident": [], "write": [], "read": []}
                )
                shift = iter_idx * ii
                read_start = flow["read_time"] + shift
                read_end = min(flow["read_end"] + shift, horizon)
                entry["resident"].append((0, horizon))
                if read_end > read_start:
                    entry["read"].append((read_start, read_end))
                continue

            shift = iter_idx * ii
            intervals = [
                ("resident", flow["write_time"] + shift, min(flow["release_time"] + shift, horizon)),
                ("write", flow["write_time"] + shift, min(flow["write_end"] + shift, horizon)),
                ("read", flow["read_time"] + shift, min(flow["read_end"] + shift, horizon)),
            ]
            for kind, start, end in intervals:
                if end <= start or start >= horizon:
                    continue
                lane = f"{memory_name}.{iter_bank}"
                if lane not in lane_entries:
                    continue
                entry = lane_entries[lane].setdefault(
                    key, {"flow": flow, "iter_idx": iter_idx, "resident": [], "write": [], "read": []}
                )
                entry[kind].append((start, end))

    lane_gap = 1.4
    row_gap = 0.26
    bar_height = 0.2
    y_ticks = []
    y_labels = []
    lane_base = {}
    cur_y = 0.0
    for lane in BANK_LANES:
        lane_base[lane] = cur_y
        y_ticks.append(cur_y)
        y_labels.append(lane)
        rows = max(1, len(lane_entries[lane]))
        cur_y += lane_gap + rows * row_gap

    fig, ax = plt.subplots(figsize=(20, 7))
    for lane in BANK_LANES:
        base_y = lane_base[lane]
        color = BANK_COLORS["ping" if lane.endswith("ping") else "pong"]
        entries = sorted(
            lane_entries[lane].values(),
            key=lambda entry: (_entry_first_time(entry), entry["flow"]["idx"], entry["iter_idx"]),
        )
        if not entries:
            ax.hlines(base_y, 0, horizon, colors="#cccccc", linestyles=":", linewidth=0.8)
            continue

        for row_idx, entry in enumerate(entries):
            y = base_y + (row_idx + 1) * row_gap
            for start, end in entry["resident"]:
                ax.barh(y, end - start, left=start, height=bar_height, color=color, edgecolor="black", alpha=0.22)
            for start, end in entry["write"]:
                ax.barh(
                    y,
                    end - start,
                    left=start,
                    height=bar_height * 0.9,
                    color="#d62728",
                    edgecolor="black",
                    alpha=0.92,
                )
            for start, end in entry["read"]:
                ax.barh(
                    y,
                    end - start,
                    left=start,
                    height=bar_height * 0.9,
                    color="#1f77b4",
                    edgecolor="black",
                    alpha=0.92,
                )

            label_segments = entry["resident"] or entry["write"] or entry["read"]
            label_x = min(start for start, _ in label_segments) + 0.6 if label_segments else 2
            ax.text(label_x, y, _entry_label(entry["flow"], entry["iter_idx"]), va="center", ha="left", fontsize=7, color="black")

    for t in range(num_iterations + 1):
        ax.axvline(t * ii, color="#bbbbbb", linestyle="--", linewidth=1)

    ax.set_xlim(0, horizon)
    ax.set_yticks(y_ticks)
    ax.set_yticklabels(y_labels)
    ax.set_xlabel("Absolute Time")
    ax.set_ylabel("SRAM Bank")
    ax.set_title(
        f"ILP4 SRAM Flow View ({num_iterations} iterations, II={ii}, "
        f"WSRAM_CAPACITY={_capacity_label(solution, 'wsram')}, "
        f"ASRAM_CAPACITY={_capacity_label(solution, 'asram')})"
    )
    handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor="#d62728", edgecolor="black", label="write"),
        plt.Rectangle((0, 0), 1, 1, facecolor="#1f77b4", edgecolor="black", label="read"),
        plt.Rectangle((0, 0), 1, 1, facecolor=BANK_COLORS["ping"], edgecolor="black", alpha=0.22, label="ping resident/load"),
        plt.Rectangle((0, 0), 1, 1, facecolor=BANK_COLORS["pong"], edgecolor="black", alpha=0.22, label="pong resident/load"),
    ]
    ax.legend(handles=handles, loc="upper right")
    plt.tight_layout()
    plt.savefig(save_path, dpi=220, bbox_inches="tight")
    plt.close()


def plot_pingpong_io(solution, num_iterations=4, save_path="final_out/ilp4_pingpong_io.png"):
    _ensure_parent_dir(save_path)
    flows = sorted(solution["flows"], key=lambda x: x["idx"])
    ii = solution["ii"]
    horizon = max(
        ii * num_iterations,
        max(
            (
                (flow["read_end"] if flow.get("kind") == "resident" else flow["release_time"]) + (num_iterations - 1) * ii
                for flow in flows
            ),
            default=0,
        ),
    )

    fig, ax = plt.subplots(figsize=(18, max(4.2, 1.2 * len(flows))))
    for y, flow in enumerate(flows):
        start_bank = flow.get("start_bank", flow.get("bank"))
        if flow.get("kind") == "resident":
            for iter_idx in range(num_iterations):
                shift = iter_idx * ii
                iter_bank = _rotated_bank(start_bank, iter_idx)
                color = BANK_COLORS[iter_bank]
                read_start = flow["read_time"] + shift
                read_end = flow["read_end"] + shift
                if read_start >= horizon:
                    continue
                ax.barh(y, horizon, left=0, height=0.56, color=color, edgecolor="black", alpha=0.18, hatch="//")
                ax.barh(
                    y,
                    max(0, min(read_end, horizon) - read_start),
                    left=read_start,
                    height=0.24,
                    color="#1f77b4",
                    edgecolor="black",
                    alpha=0.92,
                )
                ax.scatter(read_start, y + 0.21, marker="<", s=90, color="#1f77b4", zorder=3)
                ax.scatter(min(read_end, horizon), y + 0.21, marker="|", s=200, color="#08306b", zorder=3)
            continue

        for iter_idx in range(num_iterations):
            shift = iter_idx * ii
            bank = _rotated_bank(start_bank, iter_idx)
            write_start = flow["write_time"] + shift
            write_end = flow["write_end"] + shift
            read_start = flow["read_time"] + shift
            read_end = flow["read_end"] + shift
            release_time = flow["release_time"] + shift
            if write_start >= horizon:
                continue

            ax.barh(
                y,
                min(release_time, horizon) - write_start,
                left=write_start,
                height=0.56,
                color=BANK_COLORS[bank],
                edgecolor="black",
                alpha=0.18,
            )
            ax.text(
                write_start + (min(release_time, horizon) - write_start) / 2,
                y + 0.18,
                bank,
                ha="center",
                va="center",
                fontsize=7,
                color="black",
                fontweight="bold",
            )

            ax.barh(
                y,
                max(0, min(write_end, horizon) - write_start),
                left=write_start,
                height=0.24,
                color="#d62728",
                edgecolor="black",
                alpha=0.92,
            )
            ax.barh(
                y,
                max(0, min(read_end, horizon) - read_start),
                left=read_start,
                height=0.24,
                color="#1f77b4",
                edgecolor="black",
                alpha=0.92,
            )

            ax.scatter(write_start, y, marker=">", s=90, color="#d62728", zorder=3)
            ax.scatter(min(write_end, horizon), y, marker="|", s=200, color="#8b0000", zorder=3)
            if read_start < horizon:
                ax.scatter(read_start, y, marker="<", s=90, color="#1f77b4", zorder=3)
            if read_end < horizon:
                ax.scatter(read_end, y, marker="|", s=200, color="#08306b", zorder=3)
            if release_time < horizon:
                ax.scatter(release_time, y, marker="x", s=55, color="#222222", zorder=3)

            ax.text(write_start, y - 0.21, f"W{iter_idx}s", ha="left", va="center", fontsize=7, color="#d62728", fontweight="bold")
            if write_end < horizon:
                ax.text(write_end, y - 0.21, f"W{iter_idx}e", ha="right", va="center", fontsize=7, color="#8b0000", fontweight="bold")
            if read_start < horizon:
                ax.text(read_start, y + 0.21, f"R{iter_idx}s", ha="right", va="center", fontsize=7, color="#1f77b4", fontweight="bold")
            if read_end < horizon:
                ax.text(read_end, y + 0.21, f"R{iter_idx}e", ha="left", va="center", fontsize=7, color="#08306b", fontweight="bold")

    for t in range(num_iterations + 1):
        ax.axvline(t * ii, color="#bbbbbb", linestyle="--", linewidth=1)

    ax.set_xlim(0, horizon)
    ax.set_yticks(range(len(flows)))
    ax.set_yticklabels(
        [
            f"M{flow['idx']} {flow['memory_name']}.{flow.get('start_bank', flow.get('bank'))} "
            f"W=[{flow['write_time']},{flow['write_end']}) "
            f"R=[{flow['read_time']},{flow['read_end']}) "
            f"F={flow['release_time']}"
            for flow in flows
        ]
    )
    ax.set_xlabel("Absolute Time")
    ax.set_ylabel("Flow")
    ax.set_title(
        "ILP4 Ping/Pong IO Events "
        f"({num_iterations} iterations, II={ii}, "
        f"WSRAM_CAPACITY={_capacity_label(solution, 'wsram')}, "
        f"ASRAM_CAPACITY={_capacity_label(solution, 'asram')})"
    )
    handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor="#d62728", edgecolor="black", label="write/in busy"),
        plt.Rectangle((0, 0), 1, 1, facecolor="#1f77b4", edgecolor="black", label="read/out busy"),
        plt.Rectangle((0, 0), 1, 1, facecolor="#999999", edgecolor="black", alpha=0.18, label="value resident"),
        plt.Line2D([0], [0], marker=">", color="w", markerfacecolor="#d62728", markeredgecolor="#d62728", markersize=8, linestyle="None", label="write start"),
        plt.Line2D([0], [0], marker="<", color="w", markerfacecolor="#1f77b4", markeredgecolor="#1f77b4", markersize=8, linestyle="None", label="read start"),
        plt.Line2D([0], [0], marker="x", color="#222222", markersize=7, linestyle="None", label="release"),
    ]
    ax.legend(handles=handles, loc="upper right")
    plt.tight_layout()
    plt.savefig(save_path, dpi=220, bbox_inches="tight")
    plt.close()


def visualize_solution(
    solution, filename_suffix="", output_dir=Path("final_out"), num_iterations=4
):
    if solution is None:
        print("No feasible solution to visualize.")
        return

    suffix = f"_{filename_suffix}" if filename_suffix else ""
    gantt_name = f"ilp4_gantt{suffix}.png"
    sram_name = f"ilp4_sram_io{suffix}.png"
    sram_flow_name = f"ilp4_sram{suffix}.png"
    pingpong_io_name = f"ilp4_pingpong_io{suffix}.png"
    output_dir.mkdir(parents=True, exist_ok=True)
    plot_pingpong_io(
        solution, num_iterations=num_iterations, save_path=output_dir / pingpong_io_name
    )
    plot_gantt(
        solution, num_iterations=num_iterations, save_path=output_dir / gantt_name
    )
    plot_sram_io(
        solution, num_iterations=num_iterations, save_path=output_dir / sram_name
    )
    plot_sram_flows(
        solution, num_iterations=num_iterations, save_path=output_dir / sram_flow_name
    )
    print(f"Images saved to {output_dir}/")
    print(f"  - {pingpong_io_name}")
    print(f"  - {gantt_name}")
    print(f"  - {sram_name}")
    print(f"  - {sram_flow_name}")


def main():
    parser = argparse.ArgumentParser(
        description="Render an archived SunMMIO ILP solution as four PNG views."
    )
    parser.add_argument("solution", type=Path)
    parser.add_argument("--num-iterations", type=int, default=4)
    parser.add_argument("--output-root", type=Path, default=Path("final_out"))
    parser.add_argument("--flat-output", action="store_true")
    parser.add_argument("--suffix", default="")
    args = parser.parse_args()

    solution = json.loads(args.solution.read_text(encoding="utf-8"))
    output_dir = (
        args.output_root
        if args.flat_output
        else args.output_root / args.solution.stem
    )
    visualize_solution(
        solution,
        filename_suffix=args.suffix,
        output_dir=output_dir,
        num_iterations=args.num_iterations,
    )


if __name__ == "__main__":
    main()
