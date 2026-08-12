import argparse
import math
import json
from pathlib import Path


RESOURCE_NAME_FROM_ID = {
    0: "tensor_core",
    1: "vector_core",
    2: "odma0",
    3: "odma1",
    6: "wsram.in",
    7: "wsram.out",
    8: "asram.in",
    9: "asram.out",
    10: "rsram",
}

MEM_NAME_FROM_ID = {
    0: "wsram",
    1: "asram",
}

BANK_NAME_FROM_IDX = {
    0: "ping",
    1: "pong",
}


def load_json(path: Path):
    return json.loads(path.read_text())


def build_node_meta(solution, real_problem, factor):
    node_meta = {}
    for key, node in solution["nodes"].items():
        idx = int(key)
        latency = real_problem["P"][str(idx)]["latency"]
        node_meta[idx] = {
            "latency": latency,
            "slot_group": node["slot"],
            "iteration": node["iteration"],
            "name": real_problem["P"][str(idx)].get("name", node.get("name", f"cmd_{idx}")),
            "resources": real_problem["P"][str(idx)]["resources"],
        }
    return node_meta


def slot_is_occupied(node_positions, ii_slots, slot):
    for data in node_positions.values():
        latency = data["latency"]
        rel = (slot - data["slot"]) % ii_slots
        if rel < latency:
            return True
    return False


def compute_group_trailing_empty(node_positions, ii_slots, quantum):
    group_count = ii_slots // quantum
    trailing_empty = [0] * group_count
    for group_idx in range(group_count):
        group_start = group_idx * quantum
        group_end = group_start + quantum
        empty = 0
        for slot in range(group_end - 1, group_start - 1, -1):
            if slot_is_occupied(node_positions, ii_slots, slot):
                break
            empty += 1
        trailing_empty[group_idx] = empty
    return trailing_empty


def absolute_slot_is_occupied(node_positions, slot,ii):
    for data in node_positions.values():
        s=data["start"]%ii
        e=(data["start"] + data["latency"])%ii
        if (s<e and slot>=s and slot<e) or (s>=e and (slot>=s or slot<e)):
            return True
    return False


def bank_name(flow):
    if "start_bank" in flow:
        return flow["start_bank"]
    if "bank" in flow:
        return flow["bank"]
    return BANK_NAME_FROM_IDX.get(flow.get("z_bank", 0), "ping")


def build_compressed_slot_solution(div32_solution, real_problem, quantum, node_positions,
                                   new_ii_groups):
    src_verify = div32_solution.get("verify", {})
    new_ii = new_ii_groups * quantum

    adjusted = {
        "ii": new_ii,
        "makespan": 0,
        "memory_capacity_enabled": div32_solution.get("memory_capacity_enabled", True),
        "vector_issue_gap_enabled": div32_solution.get("vector_issue_gap_enabled", True),
        "bank_slot_period": 2 * new_ii,
        "bank_capacity": div32_solution.get("bank_capacity", {"wsram": 1, "asram": 1}),
        "nodes": {},
        "flows": [],
        "verify": {
            "ok": src_verify.get("ok", True),
            "node_time_ok": src_verify.get("node_time_ok", True),
            "dependency_ok": src_verify.get("dependency_ok", True),
            "resource_slot_ok": src_verify.get("resource_slot_ok", True),
            "vector_issue_gap_ok": src_verify.get("vector_issue_gap_ok", True),
            "bank_slot_ok": src_verify.get("bank_slot_ok", True),
            "bank_port_ok": src_verify.get("bank_port_ok", True),
            "errors": src_verify.get("errors", []),
        },
        "bank_load": {},
    }

    node_start = {}
    node_meta = build_node_meta(div32_solution, real_problem, quantum)
    for idx, data in node_meta.items():
        iter_idx = node_positions[idx]["iteration"]
        compressed_slot = node_positions[idx]["slot"]
        start = iter_idx * new_ii + compressed_slot
        latency = data["latency"]

        node_start[idx] = start

        phases = []
        for phase_id, resource_id in enumerate(data["resources"]):
            phases.append(
                {
                    "phase_id": phase_id,
                    "resource_name": RESOURCE_NAME_FROM_ID.get(resource_id, str(resource_id)),
                    "start": start,
                    "end": start + latency,
                    "duration": latency,
                }
            )

        adjusted["nodes"][str(idx)] = {
            "start": start,
            "slot": compressed_slot,
            "iteration": iter_idx,
            "name": data["name"],
            "phases": phases,
        }

        adjusted["makespan"] = max(adjusted["makespan"], start + latency)

    src_flows = div32_solution.get("flows", [])
    src_flow_by_idx = {flow["idx"]: flow for flow in src_flows if "idx" in flow}

    for idx, flow in enumerate(real_problem.get("flows", [])):
        prod = flow["prod"]
        cons = flow["cons"]
        delta = flow.get("delta", real_problem["delta"].get(f"{prod},{cons}", 0))
        write_time = node_start[prod] + flow.get("w_off", 0)
        write_end = write_time + flow["w_dur"]
        read_time = node_start[cons] + delta * new_ii + flow.get("r_off", 0)
        read_end = read_time + flow["r_dur"]

        src_flow = src_flow_by_idx.get(idx, {})
        start_bank = bank_name(src_flow)

        adjusted["flows"].append(
            {
                "idx": idx,
                "prod": prod,
                "cons": cons,
                "delta": delta,
                "memory_name": MEM_NAME_FROM_ID.get(flow["mem"], str(flow["mem"])),
                "start_bank": start_bank,
                "bank": start_bank,
                "write_time": write_time,
                "write_end": write_end,
                "read_time": read_time,
                "read_end": read_end,
                "release_time": read_end,
                "write_resource": flow["write_resource"],
                "read_resource": flow["read_resource"],
            }
        )
        adjusted["makespan"] = max(adjusted["makespan"], read_end)

    return adjusted


def build_expanded_only_solution(div32_solution, real_problem, quantum):
    old_ii = div32_solution["ii"]
    new_ii = old_ii * quantum
    src_verify = div32_solution.get("verify", {})

    adjusted = {
        "ii": new_ii,
        "makespan": 0,
        "memory_capacity_enabled": div32_solution.get("memory_capacity_enabled", True),
        "vector_issue_gap_enabled": div32_solution.get("vector_issue_gap_enabled", True),
        "bank_slot_period": 2 * new_ii,
        "bank_capacity": div32_solution.get("bank_capacity", {"wsram": 1, "asram": 1}),
        "nodes": {},
        "flows": [],
        "verify": {
            "ok": src_verify.get("ok", True),
            "node_time_ok": src_verify.get("node_time_ok", True),
            "dependency_ok": src_verify.get("dependency_ok", True),
            "resource_slot_ok": src_verify.get("resource_slot_ok", True),
            "vector_issue_gap_ok": src_verify.get("vector_issue_gap_ok", True),
            "bank_slot_ok": src_verify.get("bank_slot_ok", True),
            "bank_port_ok": src_verify.get("bank_port_ok", True),
            "errors": src_verify.get("errors", []),
        },
        "bank_load": {},
    }

    node_start = {}
    for key, node in div32_solution["nodes"].items():
        idx = int(key)
        problem_cmd = real_problem["P"][str(idx)]
        start = node["start"] * quantum
        slot = node["slot"] * quantum
        iteration = node["iteration"]
        latency = problem_cmd["latency"]

        node_start[idx] = start

        phases = []
        for phase_id, resource_id in enumerate(problem_cmd["resources"]):
            phases.append(
                {
                    "phase_id": phase_id,
                    "resource_name": RESOURCE_NAME_FROM_ID.get(resource_id, str(resource_id)),
                    "start": start,
                    "end": start + latency,
                    "duration": latency,
                }
            )

        adjusted["nodes"][str(idx)] = {
            "start": start,
            "slot": slot,
            "iteration": iteration,
            "name": problem_cmd.get("name", node.get("name", f"cmd_{idx}")),
            "phases": phases,
        }
        adjusted["makespan"] = max(adjusted["makespan"], start + latency)

    src_flows = div32_solution.get("flows", [])
    src_flow_by_idx = {flow["idx"]: flow for flow in src_flows if "idx" in flow}
    for idx, flow in enumerate(real_problem.get("flows", [])):
        src_flow = src_flow_by_idx.get(idx, {})
        prod = flow["prod"]
        cons = flow["cons"]
        delta = flow.get("delta", real_problem["delta"].get(f"{prod},{cons}", 0))
        write_time = node_start[prod] + flow.get("w_off", 0)
        read_time = node_start[cons] + delta * new_ii + flow.get("r_off", 0)
        write_end = write_time + flow["w_dur"]
        read_end = read_time + flow["r_dur"]
        start_bank = bank_name(src_flow)
        adjusted["flows"].append(
            {
                "idx": idx,
                "prod": prod,
                "cons": cons,
                "delta": delta,
                "memory_name": MEM_NAME_FROM_ID.get(flow["mem"], str(flow["mem"])),
                "start_bank": start_bank,
                "bank": start_bank,
                "write_time": write_time,
                "write_end": write_end,
                "read_time": read_time,
                "read_end": read_end,
                "release_time": read_end,
                "write_resource": flow["write_resource"],
                "read_resource": flow["read_resource"],
            }
        )
        adjusted["makespan"] = max(adjusted["makespan"], read_end)

    return adjusted


def adjust_solution(div32_solution, real_problem, quantum, compress):
    if compress:
        node_meta = build_node_meta(div32_solution, real_problem, quantum)
        node_positions = {
            idx: {
                "start": (data["iteration"] * div32_solution["ii"] + data["slot_group"]) * quantum,
                "iteration": data["iteration"],
                "latency": data["latency"],
            }
            for idx, data in node_meta.items()
        }
        old_ii_groups = div32_solution["ii"]
        current_ii_slots = old_ii_groups * quantum
        debug_groups = []
        for group_idx in range(old_ii_groups - 1, -1, -1):
            group_start = group_idx * quantum
            group_end = group_start + quantum
            trailing_empty = 0
            for slot in range(group_end - 1, group_start - 1, -1):
                if absolute_slot_is_occupied(node_positions, slot,current_ii_slots):
                    break
                trailing_empty += 1
            debug_groups.append(
                {
                    "group_idx": group_idx,
                    "group_start": group_start,
                    "group_end": group_end,
                    "trailing_empty": trailing_empty,
                    "ii_before": current_ii_slots,
                }
            )
            if trailing_empty > 0:
                cut_start = group_end - trailing_empty
                for data in node_positions.values():
                    if data["start"] >= cut_start:
                        data["start"] -= trailing_empty
                current_ii_slots -= trailing_empty
            debug_groups[-1]["ii_after"] = current_ii_slots
        if current_ii_slots <= 0:
            current_ii_slots = old_ii_groups * quantum
        new_ii_groups = max(1, math.ceil(current_ii_slots / quantum))
        compressed_positions = {}
        for idx, data in node_positions.items():
            compressed_positions[idx] = {
                "slot": data["start"] % current_ii_slots,
                "iteration": data["start"] // current_ii_slots,
            }
        adjusted = build_compressed_slot_solution(
            div32_solution, real_problem, quantum, compressed_positions, new_ii_groups
        )
        adjusted["_debug_group_tail_empty"] = list(reversed(debug_groups))
        return adjusted
    else:
        return build_expanded_only_solution(div32_solution, real_problem, quantum)


def main():
    parser = argparse.ArgumentParser(
        description="Expand a scaled ILP solution to real latency and compact empty factor-sized groups."
    )
    parser.add_argument("div32_solution", type=Path)
    parser.add_argument("real_problem", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--factor", type=int, default=32)
    parser.add_argument("--quantum", type=int, default=None)
    parser.add_argument("--no-compress", action="store_true")
    args = parser.parse_args()

    div32_solution = load_json(args.div32_solution)
    real_problem = load_json(args.real_problem)
    factor = args.quantum if args.quantum is not None else args.factor
    adjusted = adjust_solution(
        div32_solution, real_problem, factor, compress=not args.no_compress
    )
    args.output.write_text(json.dumps(adjusted, indent=2))
    print(args.output)


if __name__ == "__main__":
    main()
