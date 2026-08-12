# fork_join_gemm greedy stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `27` (first four logical iterations)
- Mapped planned commands: `27`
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
| 0 | 0 | odma0 | `cmd_0` | 0.0-71.0 | 329.0-401.0 | 72.0 | greedy_resource_prefix |
| 1 | 0 | odma1 | `cmd_1` | 71.0-85.0 | 414.0-428.0 | 14.0 | greedy_resource_prefix |
| 2 | 0 | odma0 | `cmd_2` | 71.0-142.0 | 426.0-497.0 | 71.0 | greedy_resource_prefix |
| 3 | 0 | odma0 | `cmd_3` | 142.0-213.0 | 509.0-580.0 | 71.0 | greedy_resource_prefix |
| 4 | 0 | odma1 | `cmd_6` | 0.0-14.0 | 602.0-616.0 | 14.0 | greedy_resource_prefix |
| 5 | 1 | odma0 | `cmd_0` | 0.0-71.0 | 622.0-694.0 | 72.0 | greedy_resource_prefix |
| 6 | 0 | tensor_core | `cmd_4` | 0.0-38.0 | 632.0-670.0 | 38.0 | greedy_resource_prefix |
| 7 | 0 | tensor_core | `cmd_5` | 38.0-76.0 | 684.0-722.0 | 38.0 | greedy_resource_prefix |
| 8 | 1 | odma0 | `cmd_2` | 71.0-142.0 | 741.0-812.0 | 71.0 | greedy_resource_prefix |
| 9 | 1 | odma1 | `cmd_6` | 76.0-90.0 | 752.0-766.0 | 14.0 | greedy_resource_prefix |
| 10 | 0 | tensor_core | `cmd_7` | 76.0-114.0 | 754.0-792.0 | 38.0 | greedy_resource_prefix |
| 11 | 0 | tensor_core | `cmd_8` | 114.0-152.0 | 795.0-833.0 | 38.0 | greedy_resource_prefix |
| 12 | 1 | odma0 | `cmd_3` | 142.0-213.0 | 845.0-916.0 | 71.0 | greedy_resource_prefix |
| 13 | 1 | odma1 | `cmd_1` | 152.0-166.0 | 856.0-870.0 | 14.0 | greedy_resource_prefix |
| 14 | 2 | odma0 | `cmd_0` | 213.0-284.0 | 927.0-999.0 | 72.0 | greedy_resource_prefix |
| 15 | 1 | tensor_core | `cmd_4` | 213.0-251.0 | 930.0-968.0 | 38.0 | greedy_resource_prefix |
| 16 | 1 | tensor_core | `cmd_5` | 251.0-289.0 | 971.0-1009.0 | 38.0 | greedy_resource_prefix |
| 17 | 2 | odma0 | `cmd_2` | 284.0-355.0 | 1017.0-1088.0 | 71.0 | greedy_resource_prefix |
| 18 | 1 | tensor_core | `cmd_7` | 289.0-327.0 | 1019.0-1057.0 | 38.0 | greedy_resource_prefix |
| 19 | 1 | tensor_core | `cmd_8` | 327.0-365.0 | 1060.0-1098.0 | 38.0 | greedy_resource_prefix |
| 20 | 2 | odma0 | `cmd_3` | 355.0-426.0 | 1099.0-1170.0 | 71.0 | greedy_resource_prefix |
| 21 | 2 | odma1 | `cmd_1` | 365.0-379.0 | 1102.0-1116.0 | 14.0 | greedy_resource_prefix |
| 22 | 3 | odma1 | `cmd_6` | 0.0-14.0 | 1127.0-1141.0 | 14.0 | greedy_resource_prefix |
| 23 | 3 | tensor_core | `cmd_4` | 0.0-38.0 | 1204.0-1242.0 | 38.0 | greedy_resource_prefix |
| 24 | 3 | tensor_core | `cmd_5` | 38.0-76.0 | 1256.0-1294.0 | 38.0 | greedy_resource_prefix |
| 25 | 3 | tensor_core | `cmd_7` | 76.0-114.0 | 1326.0-1364.0 | 38.0 | greedy_resource_prefix |
| 26 | 3 | tensor_core | `cmd_8` | 114.0-152.0 | 1367.0-1405.0 | 38.0 | greedy_resource_prefix |
