# flash_attention greedy stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `55` (first four logical iterations)
- Mapped planned commands: `55`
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
| 0 | 0 | vector_core | `cmd_2` | - | 223.0-688.0 | 270.0 | vector_pc_block_and_planned_occurrence |
| 1 | 0 | odma0 | `cmd_0` | 0.0-77.0 | 234.0-312.0 | 78.0 | greedy_resource_prefix |
| 2 | 0 | odma0 | `cmd_15` | 77.0-154.0 | 353.0-431.0 | 78.0 | greedy_resource_prefix |
| 3 | 0 | odma0 | `cmd_1` | 154.0-174.0 | 708.0-786.0 | 78.0 | greedy_resource_prefix |
| 4 | 0 | odma0 | `cmd_16` | 174.0-194.0 | 795.0-816.0 | 21.0 | greedy_resource_prefix |
| 5 | 1 | odma0 | `cmd_0` | 0.0-77.0 | 822.0-843.0 | 21.0 | greedy_resource_prefix |
| 6 | 0 | vector_core | `cmd_7` | - | 853.0-885.0 | 22.0 | vector_pc_block_and_planned_occurrence |
| 7 | 0 | odma1 | `cmd_3` | 0.0-20.0 | 868.0-889.0 | 21.0 | greedy_resource_prefix |
| 8 | 0 | tensor_core | `cmd_4` | 20.0-65.0 | 897.0-958.0 | 61.0 | greedy_resource_prefix |
| 9 | 0 | vector_core | `cmd_8` | - | 963.0-972.0 | 4.0 | vector_pc_block_and_planned_occurrence |
| 10 | 0 | odma1 | `cmd_5` | 65.0-85.0 | 972.0-993.0 | 21.0 | greedy_resource_prefix |
| 11 | 0 | tensor_core | `cmd_6` | 85.0-130.0 | 1002.0-1063.0 | 61.0 | greedy_resource_prefix |
| 12 | 0 | vector_core | `cmd_9` | - | 1070.0-5897.0 | 3684.0 | vector_pc_block_and_planned_occurrence |
| 13 | 1 | odma1 | `cmd_3` | 130.0-150.0 | 5925.0-5946.0 | 21.0 | greedy_resource_prefix |
| 14 | 0 | vector_core | `cmd_10` | - | 5939.0-7050.0 | 745.0 | vector_pc_block_and_planned_occurrence |
| 15 | 1 | tensor_core | `cmd_4` | 1368.0-1413.0 | 7071.0-7132.0 | 61.0 | greedy_resource_prefix |
| 16 | 1 | odma1 | `cmd_5` | 1413.0-1433.0 | 7146.0-7167.0 | 21.0 | greedy_resource_prefix |
| 17 | 1 | tensor_core | `cmd_6` | 1433.0-1478.0 | 7177.0-7238.0 | 61.0 | greedy_resource_prefix |
| 18 | 0 | vector_core | `cmd_11` | - | 7177.0-7207.0 | 26.0 | vector_pc_block_and_planned_occurrence |
| 19 | 0 | vector_core | `cmd_14` | - | 7256.0-9403.0 | 1585.0 | vector_pc_block_and_planned_occurrence |
| 20 | 1 | odma0 | `cmd_1` | 77.0-97.0 | 9428.0-9446.0 | 18.0 | greedy_resource_prefix |
| 21 | 1 | vector_core | `cmd_2` | - | 9471.0-9929.0 | 269.0 | vector_pc_block_and_planned_occurrence |
| 22 | 1 | odma0 | `cmd_15` | 97.0-174.0 | 9482.0-9560.0 | 78.0 | greedy_resource_prefix |
| 23 | 1 | odma0 | `cmd_16` | 174.0-194.0 | 9601.0-9679.0 | 78.0 | greedy_resource_prefix |
| 24 | 2 | odma0 | `cmd_0` | 194.0-271.0 | 9949.0-10027.0 | 78.0 | greedy_resource_prefix |
| 25 | 2 | odma0 | `cmd_15` | 271.0-348.0 | 10036.0-10057.0 | 21.0 | greedy_resource_prefix |
| 26 | 2 | odma0 | `cmd_1` | 348.0-368.0 | 10063.0-10084.0 | 21.0 | greedy_resource_prefix |
| 27 | 1 | vector_core | `cmd_7` | - | 10094.0-10126.0 | 22.0 | vector_pc_block_and_planned_occurrence |
| 28 | 0 | odma1 | `cmd_13` | 8025.0-8045.0 | 10109.0-10130.0 | 21.0 | greedy_resource_prefix |
| 29 | 0 | tensor_core | `cmd_17` | 9913.0-9958.0 | 10138.0-10199.0 | 61.0 | greedy_resource_prefix |
| 30 | 1 | vector_core | `cmd_8` | - | 10204.0-10213.0 | 4.0 | vector_pc_block_and_planned_occurrence |
| 31 | 0 | odma1 | `cmd_18` | 9958.0-9978.0 | 10213.0-10234.0 | 21.0 | greedy_resource_prefix |
| 32 | 0 | tensor_core | `cmd_19` | 9978.0-10023.0 | 10243.0-10304.0 | 61.0 | greedy_resource_prefix |
| 33 | 1 | vector_core | `cmd_9` | - | 10311.0-15226.0 | 3686.0 | vector_pc_block_and_planned_occurrence |
| 34 | 1 | odma1 | `cmd_13` | 16647.0-16667.0 | 15254.0-15275.0 | 21.0 | greedy_resource_prefix |
| 35 | 1 | vector_core | `cmd_10` | - | 15268.0-16384.0 | 748.0 | vector_pc_block_and_planned_occurrence |
| 36 | 1 | tensor_core | `cmd_17` | 18535.0-18580.0 | 16405.0-16466.0 | 61.0 | greedy_resource_prefix |
| 37 | 1 | odma1 | `cmd_18` | 18580.0-18600.0 | 16480.0-16501.0 | 21.0 | greedy_resource_prefix |
| 38 | 1 | tensor_core | `cmd_19` | 18600.0-18645.0 | 16511.0-16572.0 | 61.0 | greedy_resource_prefix |
| 39 | 1 | vector_core | `cmd_11` | - | 16511.0-16919.0 | 247.0 | vector_pc_block_and_planned_occurrence |
| 40 | 2 | odma0 | `cmd_16` | 10023.0-10043.0 | 16577.0-16655.0 | 78.0 | greedy_resource_prefix |
| 41 | 3 | odma1 | `cmd_3` | 0.0-20.0 | 16986.0-17007.0 | 21.0 | greedy_resource_prefix |
| 42 | 3 | tensor_core | `cmd_4` | 20.0-65.0 | 17072.0-17133.0 | 61.0 | greedy_resource_prefix |
| 43 | 3 | odma1 | `cmd_5` | 65.0-85.0 | 17144.0-17165.0 | 21.0 | greedy_resource_prefix |
| 44 | 3 | tensor_core | `cmd_6` | 85.0-130.0 | 17174.0-17235.0 | 61.0 | greedy_resource_prefix |
| 45 | 0 | vector_core | `cmd_12` | - | 17174.0-22115.0 | 3668.0 | vector_pc_block_and_planned_occurrence |
| 46 | - | vector_core | `vc_pc_block_8` | - | 22150.0-23322.0 | 788.0 | unmapped_pc_block |
| 47 | 1 | vector_core | `cmd_14` | - | 23460.0-25591.0 | 1587.0 | vector_pc_block_and_planned_occurrence |
| 48 | 2 | vector_core | `cmd_2` | - | 25659.0-26117.0 | 269.0 | vector_pc_block_and_planned_occurrence |
| 49 | 3 | vector_core | `cmd_7` | - | 26274.0-26277.0 | 3.0 | vector_pc_block_and_planned_occurrence |
| 50 | - | vector_core | `vc_pc_block_1` | - | 26293.0-26678.0 | 240.0 | unmapped_pc_block |
| 51 | 3 | odma1 | `cmd_13` | 8025.0-8045.0 | 26296.0-26317.0 | 21.0 | greedy_resource_prefix |
| 52 | 3 | tensor_core | `cmd_17` | 9913.0-9958.0 | 26337.0-26398.0 | 61.0 | greedy_resource_prefix |
| 53 | 3 | odma1 | `cmd_18` | 9958.0-9978.0 | 26702.0-26723.0 | 21.0 | greedy_resource_prefix |
| 54 | 3 | tensor_core | `cmd_19` | 9978.0-10023.0 | 26731.0-26792.0 | 61.0 | greedy_resource_prefix |
