# qkv_summa_gemm ilp stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `24` (first four logical iterations)
- Mapped planned commands: `24`
- Aggregated VC activity records: `0`
- ODMA/TC mapping: per-resource planned prefix.
- VC expression: trace micro-ops are grouped by logical iteration into activity segments; an activity band is not claimed to be one TileLang command.
- Planner time and gem5 cycle are different units; intervals below are not subtracted.

## Gantt

![Planned schedule](planned_ilp.png)

![Measured first four iterations](measured_engine_commands.png)

## First Four Iterations

| # | Iter | Resource | Command/activity | Planned interval | Measured cycles | Active cycles | Mapping |
|---:|---:|---|---|---:|---:|---:|---|
| 0 | 0 | odma0 | `cmd_0` | 0-9 | 328.0-400.0 | 72.0 | ilp_resource_prefix |
| 1 | 0 | odma1 | `cmd_1` | 9-16 | 430.0-453.0 | 23.0 | ilp_resource_prefix |
| 2 | 0 | odma0 | `cmd_2` | 16-23 | 484.0-585.0 | 101.0 | ilp_resource_prefix |
| 3 | 1 | odma0 | `cmd_0` | 0-9 | 608.0-680.0 | 72.0 | ilp_resource_prefix |
| 4 | 0 | odma1 | `cmd_4` | 25-32 | 666.0-689.0 | 23.0 | ilp_resource_prefix |
| 5 | 0 | tensor_core | `cmd_3` | 25-32 | 674.0-715.0 | 41.0 | ilp_resource_prefix |
| 6 | 1 | odma1 | `cmd_1` | 9-16 | 744.0-767.0 | 23.0 | ilp_resource_prefix |
| 7 | 0 | tensor_core | `cmd_5` | 32-39 | 755.0-796.0 | 41.0 | ilp_resource_prefix |
| 8 | 1 | odma0 | `cmd_2` | 16-23 | 861.0-962.0 | 101.0 | ilp_resource_prefix |
| 9 | 2 | odma0 | `cmd_0` | 0-9 | 986.0-1058.0 | 72.0 | ilp_resource_prefix |
| 10 | 1 | odma1 | `cmd_4` | 25-32 | 1015.0-1038.0 | 23.0 | ilp_resource_prefix |
| 11 | 1 | tensor_core | `cmd_3` | 25-32 | 1023.0-1064.0 | 41.0 | ilp_resource_prefix |
| 12 | 2 | odma1 | `cmd_1` | 9-16 | 1093.0-1116.0 | 23.0 | ilp_resource_prefix |
| 13 | 1 | tensor_core | `cmd_5` | 32-39 | 1104.0-1145.0 | 41.0 | ilp_resource_prefix |
| 14 | 2 | odma0 | `cmd_2` | 16-23 | 1209.0-1310.0 | 101.0 | ilp_resource_prefix |
| 15 | 3 | odma0 | `cmd_0` | 0-9 | 1336.0-1408.0 | 72.0 | ilp_resource_prefix |
| 16 | 2 | odma1 | `cmd_4` | 25-32 | 1364.0-1387.0 | 23.0 | ilp_resource_prefix |
| 17 | 2 | tensor_core | `cmd_3` | 25-32 | 1372.0-1413.0 | 41.0 | ilp_resource_prefix |
| 18 | 3 | odma1 | `cmd_1` | 9-16 | 1442.0-1465.0 | 23.0 | ilp_resource_prefix |
| 19 | 2 | tensor_core | `cmd_5` | 32-39 | 1453.0-1494.0 | 41.0 | ilp_resource_prefix |
| 20 | 3 | odma0 | `cmd_2` | 16-23 | 1561.0-1662.0 | 101.0 | ilp_resource_prefix |
| 21 | 3 | odma1 | `cmd_4` | 25-32 | 1585.0-1608.0 | 23.0 | ilp_resource_prefix |
| 22 | 3 | tensor_core | `cmd_3` | 25-32 | 1689.0-1730.0 | 41.0 | ilp_resource_prefix |
| 23 | 3 | tensor_core | `cmd_5` | 32-39 | 1739.0-1780.0 | 41.0 | ilp_resource_prefix |
