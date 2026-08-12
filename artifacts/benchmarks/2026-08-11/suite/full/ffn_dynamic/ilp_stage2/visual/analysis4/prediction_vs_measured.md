# ffn_dynamic ilp stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `28` (first four logical iterations)
- Mapped planned commands: `28`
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
| 0 | 0 | odma0 | `cmd_0` | 0-9 | 562.0-634.0 | 72.0 | ilp_resource_prefix |
| 1 | 0 | odma1 | `cmd_2` | 9-16 | 658.0-681.0 | 23.0 | ilp_resource_prefix |
| 2 | 0 | odma0 | `cmd_1` | 9-18 | 672.0-746.0 | 74.0 | ilp_resource_prefix |
| 3 | 0 | odma0 | `cmd_3` | 18-25 | 810.0-836.0 | 26.0 | ilp_resource_prefix |
| 4 | 0 | odma1 | `cmd_5` | 26-33 | 926.0-949.0 | 23.0 | ilp_resource_prefix |
| 5 | 1 | odma0 | `cmd_0` | 0-9 | 933.0-1005.0 | 72.0 | ilp_resource_prefix |
| 6 | 0 | tensor_core | `cmd_4` | 26-32 | 937.0-986.0 | 49.0 | ilp_resource_prefix |
| 7 | 1 | odma1 | `cmd_2` | 9-16 | 1025.0-1048.0 | 23.0 | ilp_resource_prefix |
| 8 | 1 | odma0 | `cmd_1` | 9-18 | 1028.0-1102.0 | 74.0 | ilp_resource_prefix |
| 9 | 0 | tensor_core | `cmd_6` | 34-40 | 1032.0-1081.0 | 49.0 | ilp_resource_prefix |
| 10 | 1 | odma0 | `cmd_3` | 18-25 | 1198.0-1224.0 | 26.0 | ilp_resource_prefix |
| 11 | 1 | odma1 | `cmd_5` | 26-33 | 1248.0-1271.0 | 23.0 | ilp_resource_prefix |
| 12 | 2 | odma0 | `cmd_0` | 0-9 | 1253.0-1325.0 | 72.0 | ilp_resource_prefix |
| 13 | 1 | tensor_core | `cmd_4` | 26-32 | 1261.0-1310.0 | 49.0 | ilp_resource_prefix |
| 14 | 2 | odma1 | `cmd_2` | 9-16 | 1360.0-1383.0 | 23.0 | ilp_resource_prefix |
| 15 | 2 | odma0 | `cmd_1` | 9-18 | 1363.0-1437.0 | 74.0 | ilp_resource_prefix |
| 16 | 1 | tensor_core | `cmd_6` | 34-40 | 1371.0-1420.0 | 49.0 | ilp_resource_prefix |
| 17 | 2 | odma0 | `cmd_3` | 18-25 | 1518.0-1544.0 | 26.0 | ilp_resource_prefix |
| 18 | 2 | odma1 | `cmd_5` | 26-33 | 1586.0-1609.0 | 23.0 | ilp_resource_prefix |
| 19 | 3 | odma0 | `cmd_0` | 0-9 | 1595.0-1667.0 | 72.0 | ilp_resource_prefix |
| 20 | 2 | tensor_core | `cmd_4` | 26-32 | 1599.0-1648.0 | 49.0 | ilp_resource_prefix |
| 21 | 3 | odma1 | `cmd_2` | 9-16 | 1691.0-1714.0 | 23.0 | ilp_resource_prefix |
| 22 | 3 | odma0 | `cmd_1` | 9-18 | 1694.0-1768.0 | 74.0 | ilp_resource_prefix |
| 23 | 2 | tensor_core | `cmd_6` | 34-40 | 1698.0-1747.0 | 49.0 | ilp_resource_prefix |
| 24 | 3 | odma0 | `cmd_3` | 18-25 | 1856.0-1882.0 | 26.0 | ilp_resource_prefix |
| 25 | 3 | odma1 | `cmd_5` | 26-33 | 1909.0-1932.0 | 23.0 | ilp_resource_prefix |
| 26 | 3 | tensor_core | `cmd_4` | 26-32 | 1922.0-1971.0 | 49.0 | ilp_resource_prefix |
| 27 | 3 | tensor_core | `cmd_6` | 34-40 | 2032.0-2081.0 | 49.0 | ilp_resource_prefix |
