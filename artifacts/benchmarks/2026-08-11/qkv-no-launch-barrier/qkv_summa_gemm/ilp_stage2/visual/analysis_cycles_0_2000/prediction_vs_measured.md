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
| 0 | - | vector_core | `vc_pc_block_0` | - | 126.0-133.0 | 7.0 | unmapped_pc_block |
| 1 | 0 | odma0 | `cmd_0` | 0-12 | 136.0-208.0 | 72.0 | ilp_resource_prefix |
| 2 | 0 | odma1 | `cmd_1` | 12-16 | 230.0-253.0 | 23.0 | ilp_resource_prefix |
| 3 | 0 | odma0 | `cmd_2` | 16-33 | 236.0-337.0 | 101.0 | ilp_resource_prefix |
| 4 | 0 | odma1 | `cmd_4` | 33-37 | 302.0-325.0 | 23.0 | ilp_resource_prefix |
| 5 | 1 | odma0 | `cmd_0` | 0-12 | 360.0-432.0 | 72.0 | ilp_resource_prefix |
| 6 | 0 | tensor_core | `cmd_3` | 34-43 | 362.0-403.0 | 41.0 | ilp_resource_prefix |
| 7 | 1 | odma1 | `cmd_1` | 12-16 | 439.0-462.0 | 23.0 | ilp_resource_prefix |
| 8 | 1 | odma0 | `cmd_2` | 16-33 | 445.0-546.0 | 101.0 | ilp_resource_prefix |
| 9 | 0 | tensor_core | `cmd_5` | 49-58 | 447.0-488.0 | 41.0 | ilp_resource_prefix |
| 10 | 1 | odma1 | `cmd_4` | 33-37 | 510.0-533.0 | 23.0 | ilp_resource_prefix |
| 11 | 2 | odma0 | `cmd_0` | 0-12 | 566.0-638.0 | 72.0 | ilp_resource_prefix |
| 12 | 1 | tensor_core | `cmd_3` | 34-43 | 567.0-608.0 | 41.0 | ilp_resource_prefix |
| 13 | 2 | odma1 | `cmd_1` | 12-16 | 644.0-667.0 | 23.0 | ilp_resource_prefix |
| 14 | 2 | odma0 | `cmd_2` | 16-33 | 649.0-750.0 | 101.0 | ilp_resource_prefix |
| 15 | 1 | tensor_core | `cmd_5` | 49-58 | 650.0-691.0 | 41.0 | ilp_resource_prefix |
| 16 | 2 | odma1 | `cmd_4` | 33-37 | 711.0-734.0 | 23.0 | ilp_resource_prefix |
| 17 | 3 | odma0 | `cmd_0` | 0-12 | 770.0-842.0 | 72.0 | ilp_resource_prefix |
| 18 | 2 | tensor_core | `cmd_3` | 34-43 | 771.0-812.0 | 41.0 | ilp_resource_prefix |
| 19 | 3 | odma1 | `cmd_1` | 12-16 | 848.0-871.0 | 23.0 | ilp_resource_prefix |
| 20 | 3 | odma0 | `cmd_2` | 16-33 | 853.0-954.0 | 101.0 | ilp_resource_prefix |
| 21 | 2 | tensor_core | `cmd_5` | 49-58 | 854.0-895.0 | 41.0 | ilp_resource_prefix |
| 22 | 3 | odma1 | `cmd_4` | 33-37 | 915.0-938.0 | 23.0 | ilp_resource_prefix |
| 23 | 3 | tensor_core | `cmd_3` | 34-43 | 971.0-1012.0 | 41.0 | ilp_resource_prefix |
| 24 | 3 | tensor_core | `cmd_5` | 49-58 | 1016.0-1057.0 | 41.0 | ilp_resource_prefix |
