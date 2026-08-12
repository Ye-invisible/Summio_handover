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
| 1 | 0 | odma1 | `cmd_1` | 71.0-127.0 | 435.0-458.0 | 23.0 | greedy_resource_prefix |
| 2 | 0 | odma0 | `cmd_2` | 127.0-183.0 | 497.0-598.0 | 101.0 | greedy_resource_prefix |
| 3 | 0 | odma1 | `cmd_4` | 0.0-56.0 | 555.0-578.0 | 23.0 | greedy_resource_prefix |
| 4 | 1 | odma0 | `cmd_0` | 0.0-71.0 | 621.0-693.0 | 72.0 | greedy_resource_prefix |
| 5 | 0 | tensor_core | `cmd_3` | 0.0-53.0 | 629.0-670.0 | 41.0 | greedy_resource_prefix |
| 6 | 0 | tensor_core | `cmd_5` | 56.0-109.0 | 678.0-719.0 | 41.0 | greedy_resource_prefix |
| 7 | 2 | odma0 | `cmd_0` | 71.0-142.0 | 725.0-797.0 | 72.0 | greedy_resource_prefix |
| 8 | 1 | odma1 | `cmd_1` | 109.0-165.0 | 780.0-803.0 | 23.0 | greedy_resource_prefix |
| 9 | 1 | odma0 | `cmd_2` | 165.0-221.0 | 837.0-938.0 | 101.0 | greedy_resource_prefix |
| 10 | 1 | odma1 | `cmd_4` | 221.0-277.0 | 891.0-914.0 | 23.0 | greedy_resource_prefix |
| 11 | 1 | tensor_core | `cmd_3` | 221.0-274.0 | 965.0-1006.0 | 41.0 | greedy_resource_prefix |
| 12 | 1 | tensor_core | `cmd_5` | 277.0-330.0 | 1015.0-1056.0 | 41.0 | greedy_resource_prefix |
| 13 | 2 | odma1 | `cmd_1` | 330.0-386.0 | 1105.0-1128.0 | 23.0 | greedy_resource_prefix |
| 14 | 2 | odma0 | `cmd_2` | 386.0-442.0 | 1159.0-1260.0 | 101.0 | greedy_resource_prefix |
| 15 | 3 | odma1 | `cmd_4` | 0.0-56.0 | 1208.0-1231.0 | 23.0 | greedy_resource_prefix |
| 16 | 3 | tensor_core | `cmd_3` | 0.0-53.0 | 1295.0-1336.0 | 41.0 | greedy_resource_prefix |
| 17 | 3 | tensor_core | `cmd_5` | 56.0-109.0 | 1342.0-1383.0 | 41.0 | greedy_resource_prefix |
