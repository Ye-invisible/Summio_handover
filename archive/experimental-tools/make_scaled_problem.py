import argparse
import copy
import json
import math
from pathlib import Path


def ceil_div(x, factor):
    return max(1, math.ceil(x / factor))


def scale_problem(problem, factor):
    scaled = copy.deepcopy(problem)

    for key, cmd in scaled["commands"].items():
        cmd["latency"] = ceil_div(problem["commands"][key]["latency"], factor)

    for key, cmd in scaled["P"].items():
        cmd["latency"] = ceil_div(problem["P"][key]["latency"], factor)

    for flow, src_flow in zip(scaled.get("flows", []), problem.get("flows", [])):
        flow["w_dur"] = ceil_div(src_flow["w_dur"], factor)
        flow["r_dur"] = ceil_div(src_flow["r_dur"], factor)

    scaled["Tmax"] = sum(cmd["latency"] for cmd in scaled["P"].values()) + 10
    return scaled


def main():
    parser = argparse.ArgumentParser(description="Create a ceil-div scaled ILP problem JSON.")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--factor", type=int, required=True)
    args = parser.parse_args()

    problem = json.loads(args.input.read_text())
    scaled = scale_problem(problem, args.factor)
    args.output.write_text(json.dumps(scaled, indent=2))
    print(args.output)


if __name__ == "__main__":
    main()
