# flash_attention ilp stage2

## Mapping

- Case/run relation: `run_manifest.json`
- Displayed records: `66` (first four logical iterations)
- Mapped planned commands: `66`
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
| 0 | 0 | vector_core | `cmd_2` | - | 255.0-431.0 | 82.0 | vector_pc_block_and_planned_occurrence |
| 1 | 0 | odma0 | `cmd_15` | 0-1 | 258.0-336.0 | 78.0 | ilp_resource_prefix |
| 2 | 0 | vector_core | `cmd_7` | - | 461.0-880.0 | 217.0 | vector_pc_block_and_planned_occurrence |
| 3 | 0 | odma0 | `cmd_16` | 1-2 | 464.0-542.0 | 78.0 | ilp_resource_prefix |
| 4 | 0 | odma0 | `cmd_0` | 4-5 | 548.0-569.0 | 21.0 | ilp_resource_prefix |
| 5 | 0 | odma1 | `cmd_3` | 3-4 | 903.0-924.0 | 21.0 | ilp_resource_prefix |
| 6 | 0 | tensor_core | `cmd_4` | 7-8 | 928.0-989.0 | 61.0 | ilp_resource_prefix |
| 7 | 0 | vector_core | `cmd_8` | - | 992.0-5470.0 | 3116.0 | vector_pc_block_and_planned_occurrence |
| 8 | 0 | odma1 | `cmd_5` | 7-8 | 997.0-1018.0 | 21.0 | ilp_resource_prefix |
| 9 | 0 | tensor_core | `cmd_6` | 8-9 | 1023.0-1084.0 | 61.0 | ilp_resource_prefix |
| 10 | 0 | odma1 | `cmd_13` | 44-45 | 5484.0-5505.0 | 21.0 | ilp_resource_prefix |
| 11 | 0 | vector_core | `cmd_9` | - | 5499.0-6631.0 | 757.0 | vector_pc_block_and_planned_occurrence |
| 12 | 0 | odma0 | `cmd_1` | 6-7 | 6651.0-6729.0 | 78.0 | ilp_resource_prefix |
| 13 | 1 | odma0 | `cmd_15` | 0-1 | 6739.0-6760.0 | 21.0 | ilp_resource_prefix |
| 14 | 0 | tensor_core | `cmd_17` | 54-55 | 6764.0-6825.0 | 61.0 | ilp_resource_prefix |
| 15 | 0 | odma1 | `cmd_18` | 45-46 | 6839.0-6860.0 | 21.0 | ilp_resource_prefix |
| 16 | 0 | tensor_core | `cmd_19` | 55-56 | 6869.0-6930.0 | 61.0 | ilp_resource_prefix |
| 17 | 0 | vector_core | `cmd_10` | - | 6870.0-9120.0 | 1596.0 | vector_pc_block_and_planned_occurrence |
| 18 | 1 | odma0 | `cmd_16` | 1-2 | 9142.0-9160.0 | 18.0 | ilp_resource_prefix |
| 19 | 1 | vector_core | `cmd_2` | - | 9185.0-9489.0 | 133.0 | vector_pc_block_and_planned_occurrence |
| 20 | 1 | odma0 | `cmd_0` | 4-5 | 9188.0-9266.0 | 78.0 | ilp_resource_prefix |
| 21 | 1 | odma0 | `cmd_1` | 6-7 | 9378.0-9456.0 | 78.0 | ilp_resource_prefix |
| 22 | 2 | odma0 | `cmd_15` | 0-1 | 9495.0-9516.0 | 21.0 | ilp_resource_prefix |
| 23 | 1 | odma1 | `cmd_3` | 3-4 | 9529.0-9550.0 | 21.0 | ilp_resource_prefix |
| 24 | 2 | odma0 | `cmd_16` | 1-2 | 9540.0-9618.0 | 78.0 | ilp_resource_prefix |
| 25 | 2 | odma0 | `cmd_0` | 4-5 | 9622.0-9643.0 | 21.0 | ilp_resource_prefix |
| 26 | 0 | vector_core | `cmd_11` | - | 9633.0-14129.0 | 3101.0 | vector_pc_block_and_planned_occurrence |
| 27 | 1 | odma1 | `cmd_5` | 7-8 | 9639.0-9660.0 | 21.0 | ilp_resource_prefix |
| 28 | 1 | tensor_core | `cmd_4` | 7-8 | 9646.0-9707.0 | 61.0 | ilp_resource_prefix |
| 29 | 1 | tensor_core | `cmd_6` | 8-9 | 9714.0-9775.0 | 61.0 | ilp_resource_prefix |
| 30 | 1 | odma1 | `cmd_13` | 44-45 | 14154.0-14175.0 | 21.0 | ilp_resource_prefix |
| 31 | 0 | vector_core | `cmd_14` | - | 14168.0-15318.0 | 745.0 | vector_pc_block_and_planned_occurrence |
| 32 | 1 | odma1 | `cmd_18` | 45-46 | 15345.0-15366.0 | 21.0 | ilp_resource_prefix |
| 33 | 1 | tensor_core | `cmd_17` | 54-55 | 15358.0-15419.0 | 61.0 | ilp_resource_prefix |
| 34 | 0 | vector_core | `cmd_12` | - | 15358.0-15384.0 | 26.0 | vector_pc_block_and_planned_occurrence |
| 35 | 2 | odma0 | `cmd_1` | 6-7 | 15445.0-15523.0 | 78.0 | ilp_resource_prefix |
| 36 | - | vector_core | `vc_pc_block_5` | - | 15463.0-30408.0 | 278.0 | unmapped_pc_block |
| 37 | 1 | tensor_core | `cmd_19` | 55-56 | 15481.0-15542.0 | 61.0 | ilp_resource_prefix |
| 38 | 3 | odma0 | `cmd_15` | 0-1 | 15844.0-15865.0 | 21.0 | ilp_resource_prefix |
| 39 | 2 | odma1 | `cmd_3` | 3-4 | 15865.0-15886.0 | 21.0 | ilp_resource_prefix |
| 40 | 3 | odma0 | `cmd_16` | 1-2 | 15878.0-15956.0 | 78.0 | ilp_resource_prefix |
| 41 | 3 | odma0 | `cmd_0` | 4-5 | 15964.0-15985.0 | 21.0 | ilp_resource_prefix |
| 42 | 2 | odma1 | `cmd_5` | 7-8 | 15979.0-16000.0 | 21.0 | ilp_resource_prefix |
| 43 | 2 | tensor_core | `cmd_4` | 7-8 | 15988.0-16049.0 | 61.0 | ilp_resource_prefix |
| 44 | - | vector_core | `vc_pc_block_6` | - | 15988.0-20426.0 | 3101.0 | unmapped_pc_block |
| 45 | 2 | tensor_core | `cmd_6` | 8-9 | 16057.0-16118.0 | 61.0 | ilp_resource_prefix |
| 46 | 2 | odma1 | `cmd_13` | 44-45 | 20454.0-20475.0 | 21.0 | ilp_resource_prefix |
| 47 | 1 | vector_core | `cmd_10` | - | 20470.0-21586.0 | 757.0 | vector_pc_block_and_planned_occurrence |
| 48 | 2 | odma1 | `cmd_18` | 45-46 | 21613.0-21634.0 | 21.0 | ilp_resource_prefix |
| 49 | 2 | tensor_core | `cmd_17` | 54-55 | 21626.0-21687.0 | 61.0 | ilp_resource_prefix |
| 50 | - | vector_core | `vc_pc_block_4` | - | 21626.0-21652.0 | 26.0 | unmapped_pc_block |
| 51 | 2 | tensor_core | `cmd_19` | 55-56 | 21697.0-21758.0 | 61.0 | ilp_resource_prefix |
| 52 | 2 | vector_core | `cmd_10` | - | 21697.0-23945.0 | 1597.0 | vector_pc_block_and_planned_occurrence |
| 53 | 3 | odma0 | `cmd_1` | 6-7 | 23967.0-23985.0 | 18.0 | ilp_resource_prefix |
| 54 | 2 | vector_core | `cmd_2` | - | 24010.0-24314.0 | 133.0 | vector_pc_block_and_planned_occurrence |
| 55 | 3 | odma1 | `cmd_3` | 3-4 | 24354.0-24375.0 | 21.0 | ilp_resource_prefix |
| 56 | 1 | vector_core | `cmd_11` | - | 24458.0-28986.0 | 3107.0 | vector_pc_block_and_planned_occurrence |
| 57 | 3 | odma1 | `cmd_5` | 7-8 | 24464.0-24485.0 | 21.0 | ilp_resource_prefix |
| 58 | 3 | tensor_core | `cmd_4` | 7-8 | 24471.0-24532.0 | 61.0 | ilp_resource_prefix |
| 59 | 3 | tensor_core | `cmd_6` | 8-9 | 24539.0-24600.0 | 61.0 | ilp_resource_prefix |
| 60 | 3 | odma1 | `cmd_13` | 44-45 | 29011.0-29032.0 | 21.0 | ilp_resource_prefix |
| 61 | 1 | vector_core | `cmd_14` | - | 29025.0-30183.0 | 748.0 | vector_pc_block_and_planned_occurrence |
| 62 | 3 | odma1 | `cmd_18` | 45-46 | 30210.0-30231.0 | 21.0 | ilp_resource_prefix |
| 63 | 3 | tensor_core | `cmd_17` | 54-55 | 30223.0-30284.0 | 61.0 | ilp_resource_prefix |
| 64 | 1 | vector_core | `cmd_12` | - | 30223.0-30249.0 | 26.0 | vector_pc_block_and_planned_occurrence |
| 65 | 3 | tensor_core | `cmd_19` | 55-56 | 30346.0-30407.0 | 61.0 | ilp_resource_prefix |
