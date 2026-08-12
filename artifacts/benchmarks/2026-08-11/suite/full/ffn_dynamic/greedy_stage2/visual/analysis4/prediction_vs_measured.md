# ffn_dynamic greedy stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `21` (first four logical iterations)
- Mapped planned commands: `21`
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
| 0 | 0 | odma0 | `cmd_0` | 0.0-71.0 | 581.0-653.0 | 72.0 | greedy_resource_prefix |
| 1 | 0 | odma1 | `cmd_2` | 71.0-127.0 | 676.0-699.0 | 23.0 | greedy_resource_prefix |
| 2 | 0 | odma0 | `cmd_1` | 71.0-142.0 | 685.0-759.0 | 74.0 | greedy_resource_prefix |
| 3 | 0 | odma0 | `cmd_3` | 142.0-198.0 | 823.0-849.0 | 26.0 | greedy_resource_prefix |
| 4 | 0 | odma1 | `cmd_5` | 0.0-56.0 | 931.0-954.0 | 23.0 | greedy_resource_prefix |
| 5 | 1 | odma0 | `cmd_0` | 0.0-71.0 | 940.0-1012.0 | 72.0 | greedy_resource_prefix |
| 6 | 0 | tensor_core | `cmd_4` | 0.0-41.0 | 950.0-999.0 | 49.0 | greedy_resource_prefix |
| 7 | 0 | tensor_core | `cmd_6` | 56.0-97.0 | 1008.0-1057.0 | 49.0 | greedy_resource_prefix |
| 8 | 1 | odma0 | `cmd_1` | 71.0-142.0 | 1062.0-1136.0 | 74.0 | greedy_resource_prefix |
| 9 | 1 | odma1 | `cmd_2` | 97.0-153.0 | 1081.0-1104.0 | 23.0 | greedy_resource_prefix |
| 10 | 1 | odma0 | `cmd_3` | 153.0-209.0 | 1200.0-1226.0 | 26.0 | greedy_resource_prefix |
| 11 | 1 | odma1 | `cmd_5` | 209.0-265.0 | 1249.0-1272.0 | 23.0 | greedy_resource_prefix |
| 12 | 2 | odma0 | `cmd_0` | 209.0-280.0 | 1254.0-1326.0 | 72.0 | greedy_resource_prefix |
| 13 | 1 | tensor_core | `cmd_4` | 209.0-250.0 | 1265.0-1314.0 | 49.0 | greedy_resource_prefix |
| 14 | 1 | tensor_core | `cmd_6` | 265.0-306.0 | 1323.0-1372.0 | 49.0 | greedy_resource_prefix |
| 15 | 2 | odma0 | `cmd_1` | 280.0-351.0 | 1376.0-1450.0 | 74.0 | greedy_resource_prefix |
| 16 | 2 | odma1 | `cmd_2` | 306.0-362.0 | 1409.0-1432.0 | 23.0 | greedy_resource_prefix |
| 17 | 2 | odma0 | `cmd_3` | 362.0-418.0 | 1524.0-1550.0 | 26.0 | greedy_resource_prefix |
| 18 | 3 | odma1 | `cmd_5` | 0.0-56.0 | 1581.0-1604.0 | 23.0 | greedy_resource_prefix |
| 19 | 3 | tensor_core | `cmd_4` | 0.0-41.0 | 1602.0-1651.0 | 49.0 | greedy_resource_prefix |
| 20 | 3 | tensor_core | `cmd_6` | 56.0-97.0 | 1660.0-1709.0 | 49.0 | greedy_resource_prefix |
