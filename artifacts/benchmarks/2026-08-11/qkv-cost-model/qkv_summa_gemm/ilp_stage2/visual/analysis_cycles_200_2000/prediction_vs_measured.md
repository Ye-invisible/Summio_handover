# qkv_summa_gemm ilp stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `25` (first four logical iterations)
- Mapped planned commands: `25`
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
| 0 | 0 | odma0 | `cmd_0` | 0-12 | 332.0-404.0 | 72.0 | ilp_resource_prefix |
| 1 | 0 | odma1 | `cmd_1` | 12-16 | 432.0-455.0 | 23.0 | ilp_resource_prefix |
| 2 | 0 | odma0 | `cmd_2` | 16-33 | 488.0-589.0 | 101.0 | ilp_resource_prefix |
| 3 | 0 | odma1 | `cmd_4` | 33-37 | 542.0-565.0 | 23.0 | ilp_resource_prefix |
| 4 | 1 | odma0 | `cmd_0` | 0-12 | 612.0-684.0 | 72.0 | ilp_resource_prefix |
| 5 | 0 | tensor_core | `cmd_3` | 34-43 | 620.0-661.0 | 41.0 | ilp_resource_prefix |
| 6 | 1 | odma1 | `cmd_1` | 12-16 | 738.0-761.0 | 23.0 | ilp_resource_prefix |
| 7 | 1 | odma0 | `cmd_2` | 16-33 | 795.0-896.0 | 101.0 | ilp_resource_prefix |
| 8 | 0 | tensor_core | `cmd_5` | 49-58 | 807.0-848.0 | 41.0 | ilp_resource_prefix |
| 9 | 1 | odma1 | `cmd_4` | 33-37 | 897.0-920.0 | 23.0 | ilp_resource_prefix |
| 10 | 2 | odma0 | `cmd_0` | 0-12 | 921.0-993.0 | 72.0 | ilp_resource_prefix |
| 11 | 1 | tensor_core | `cmd_3` | 34-43 | 928.0-969.0 | 41.0 | ilp_resource_prefix |
| 12 | 2 | odma1 | `cmd_1` | 12-16 | 1042.0-1065.0 | 23.0 | ilp_resource_prefix |
| 13 | 2 | odma0 | `cmd_2` | 16-33 | 1098.0-1199.0 | 101.0 | ilp_resource_prefix |
| 14 | 1 | tensor_core | `cmd_5` | 49-58 | 1110.0-1151.0 | 41.0 | ilp_resource_prefix |
| 15 | 2 | odma1 | `cmd_4` | 33-37 | 1197.0-1220.0 | 23.0 | ilp_resource_prefix |
| 16 | 3 | odma0 | `cmd_0` | 0-12 | 1226.0-1298.0 | 72.0 | ilp_resource_prefix |
| 17 | 2 | tensor_core | `cmd_3` | 34-43 | 1234.0-1275.0 | 41.0 | ilp_resource_prefix |
| 18 | 3 | odma1 | `cmd_1` | 12-16 | 1345.0-1368.0 | 23.0 | ilp_resource_prefix |
| 19 | 3 | odma0 | `cmd_2` | 16-33 | 1401.0-1502.0 | 101.0 | ilp_resource_prefix |
| 20 | 2 | tensor_core | `cmd_5` | 49-58 | 1411.0-1452.0 | 41.0 | ilp_resource_prefix |
| 21 | 3 | odma1 | `cmd_4` | 33-37 | 1501.0-1524.0 | 23.0 | ilp_resource_prefix |
| 22 | 3 | tensor_core | `cmd_3` | 34-43 | 1528.0-1569.0 | 41.0 | ilp_resource_prefix |
| 23 | 3 | tensor_core | `cmd_5` | 49-58 | 1578.0-1619.0 | 41.0 | ilp_resource_prefix |
| 24 | 4 | odma0 | `cmd_0` | 0-12 | 1623.0-1637.0 | 14.0 | ilp_resource_prefix |
