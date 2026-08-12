# fork_join_gemm ilp stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `37` (first four logical iterations)
- Mapped planned commands: `37`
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
| 0 | - | vector_core | `vc_pc_block_0` | - | 347.0-350.0 | 3.0 | unmapped_pc_block |
| 1 | 0 | odma0 | `cmd_0` | 0-2 | 363.0-435.0 | 72.0 | ilp_resource_prefix |
| 2 | 0 | odma1 | `cmd_1` | 2-3 | 440.0-454.0 | 14.0 | ilp_resource_prefix |
| 3 | 0 | odma0 | `cmd_3` | 2-4 | 449.0-520.0 | 71.0 | ilp_resource_prefix |
| 4 | 0 | odma1 | `cmd_6` | 4-5 | 460.0-474.0 | 14.0 | ilp_resource_prefix |
| 5 | 0 | tensor_core | `cmd_5` | 4-6 | 523.0-561.0 | 38.0 | ilp_resource_prefix |
| 6 | 0 | odma0 | `cmd_2` | 6-8 | 562.0-633.0 | 71.0 | ilp_resource_prefix |
| 7 | 0 | tensor_core | `cmd_8` | 6-8 | 565.0-603.0 | 38.0 | ilp_resource_prefix |
| 8 | 1 | odma0 | `cmd_0` | 0-2 | 684.0-756.0 | 72.0 | ilp_resource_prefix |
| 9 | 0 | tensor_core | `cmd_4` | 8-10 | 685.0-723.0 | 38.0 | ilp_resource_prefix |
| 10 | 1 | odma1 | `cmd_1` | 2-3 | 767.0-781.0 | 14.0 | ilp_resource_prefix |
| 11 | 1 | odma0 | `cmd_3` | 2-4 | 772.0-843.0 | 71.0 | ilp_resource_prefix |
| 12 | 0 | tensor_core | `cmd_7` | 10-12 | 774.0-812.0 | 38.0 | ilp_resource_prefix |
| 13 | 1 | odma1 | `cmd_6` | 4-5 | 817.0-831.0 | 14.0 | ilp_resource_prefix |
| 14 | 1 | tensor_core | `cmd_5` | 4-6 | 846.0-884.0 | 38.0 | ilp_resource_prefix |
| 15 | 1 | odma0 | `cmd_2` | 6-8 | 885.0-956.0 | 71.0 | ilp_resource_prefix |
| 16 | 1 | tensor_core | `cmd_8` | 6-8 | 888.0-926.0 | 38.0 | ilp_resource_prefix |
| 17 | 2 | odma0 | `cmd_0` | 0-2 | 976.0-1048.0 | 72.0 | ilp_resource_prefix |
| 18 | 1 | tensor_core | `cmd_4` | 8-10 | 979.0-1017.0 | 38.0 | ilp_resource_prefix |
| 19 | 2 | odma1 | `cmd_1` | 2-3 | 1059.0-1073.0 | 14.0 | ilp_resource_prefix |
| 20 | 2 | odma0 | `cmd_3` | 2-4 | 1064.0-1135.0 | 71.0 | ilp_resource_prefix |
| 21 | 1 | tensor_core | `cmd_7` | 10-12 | 1066.0-1104.0 | 38.0 | ilp_resource_prefix |
| 22 | 2 | odma1 | `cmd_6` | 4-5 | 1109.0-1123.0 | 14.0 | ilp_resource_prefix |
| 23 | 2 | tensor_core | `cmd_5` | 4-6 | 1138.0-1176.0 | 38.0 | ilp_resource_prefix |
| 24 | 2 | odma0 | `cmd_2` | 6-8 | 1177.0-1248.0 | 71.0 | ilp_resource_prefix |
| 25 | 2 | tensor_core | `cmd_8` | 6-8 | 1180.0-1218.0 | 38.0 | ilp_resource_prefix |
| 26 | 3 | odma0 | `cmd_0` | 0-2 | 1268.0-1340.0 | 72.0 | ilp_resource_prefix |
| 27 | 2 | tensor_core | `cmd_4` | 8-10 | 1271.0-1309.0 | 38.0 | ilp_resource_prefix |
| 28 | 3 | odma1 | `cmd_1` | 2-3 | 1351.0-1365.0 | 14.0 | ilp_resource_prefix |
| 29 | 3 | odma0 | `cmd_3` | 2-4 | 1356.0-1427.0 | 71.0 | ilp_resource_prefix |
| 30 | 2 | tensor_core | `cmd_7` | 10-12 | 1358.0-1396.0 | 38.0 | ilp_resource_prefix |
| 31 | 3 | odma1 | `cmd_6` | 4-5 | 1401.0-1415.0 | 14.0 | ilp_resource_prefix |
| 32 | 3 | tensor_core | `cmd_5` | 4-6 | 1430.0-1468.0 | 38.0 | ilp_resource_prefix |
| 33 | 3 | odma0 | `cmd_2` | 6-8 | 1469.0-1540.0 | 71.0 | ilp_resource_prefix |
| 34 | 3 | tensor_core | `cmd_8` | 6-8 | 1472.0-1510.0 | 38.0 | ilp_resource_prefix |
| 35 | 3 | tensor_core | `cmd_4` | 8-10 | 1563.0-1601.0 | 38.0 | ilp_resource_prefix |
| 36 | 3 | tensor_core | `cmd_7` | 10-12 | 1650.0-1688.0 | 38.0 | ilp_resource_prefix |
