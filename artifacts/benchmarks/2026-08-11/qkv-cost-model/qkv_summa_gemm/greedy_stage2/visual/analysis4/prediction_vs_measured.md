# qkv_summa_gemm greedy stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `18` (first four logical iterations)
- Mapped planned commands: `18`
- Aggregated VC activity records: `0`
- ODMA/TC mapping: per-resource planned prefix.
- VC expression: trace micro-ops are grouped by logical iteration into activity segments; an activity band is not claimed to be one TileLang command.
- Planner time and gem5 cycle are different units; intervals below are not subtracted.

## Gantt

![Planned schedule](planned_greedy_order.png)

![Measured first four iterations](measured_engine_commands.png)

## First Four Iterations

| # | Iter | Resource | Command/activity | Planned interval | Measured cycles | Active cycles | Mapping |
|---:|---:|---|---|---:|---:|---:|---|
| 0 | 0 | odma0 | `cmd_0` | 0.0-71.0 | 335.0-407.0 | 72.0 | greedy_resource_prefix |
| 1 | 0 | odma1 | `cmd_1` | 71.0-94.0 | 435.0-458.0 | 23.0 | greedy_resource_prefix |
| 2 | 0 | odma0 | `cmd_2` | 94.0-195.0 | 493.0-594.0 | 101.0 | greedy_resource_prefix |
| 3 | 0 | odma1 | `cmd_4` | 0.0-23.0 | 547.0-570.0 | 23.0 | greedy_resource_prefix |
| 4 | 1 | odma0 | `cmd_0` | 0.0-71.0 | 617.0-689.0 | 72.0 | greedy_resource_prefix |
| 5 | 0 | tensor_core | `cmd_3` | 0.0-53.0 | 625.0-666.0 | 41.0 | greedy_resource_prefix |
| 6 | 0 | tensor_core | `cmd_5` | 53.0-106.0 | 674.0-715.0 | 41.0 | greedy_resource_prefix |
| 7 | 1 | odma1 | `cmd_1` | 106.0-129.0 | 766.0-789.0 | 23.0 | greedy_resource_prefix |
| 8 | 1 | odma0 | `cmd_2` | 129.0-230.0 | 820.0-921.0 | 101.0 | greedy_resource_prefix |
| 9 | 1 | odma1 | `cmd_4` | 230.0-253.0 | 872.0-895.0 | 23.0 | greedy_resource_prefix |
| 10 | 2 | odma0 | `cmd_0` | 230.0-301.0 | 946.0-1018.0 | 72.0 | greedy_resource_prefix |
| 11 | 1 | tensor_core | `cmd_3` | 230.0-283.0 | 953.0-994.0 | 41.0 | greedy_resource_prefix |
| 12 | 1 | tensor_core | `cmd_5` | 283.0-336.0 | 1003.0-1044.0 | 41.0 | greedy_resource_prefix |
| 13 | 2 | odma1 | `cmd_1` | 336.0-359.0 | 1094.0-1117.0 | 23.0 | greedy_resource_prefix |
| 14 | 2 | odma0 | `cmd_2` | 359.0-460.0 | 1145.0-1246.0 | 101.0 | greedy_resource_prefix |
| 15 | 3 | odma1 | `cmd_4` | 0.0-23.0 | 1195.0-1218.0 | 23.0 | greedy_resource_prefix |
| 16 | 3 | tensor_core | `cmd_3` | 0.0-53.0 | 1281.0-1322.0 | 41.0 | greedy_resource_prefix |
| 17 | 3 | tensor_core | `cmd_5` | 53.0-106.0 | 1328.0-1369.0 | 41.0 | greedy_resource_prefix |
