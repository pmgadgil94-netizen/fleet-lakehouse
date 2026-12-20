# Project notes

Running log of facts, decisions and gotchas. Newest entries at the bottom of each section.

## Environment (verified 2026-12-20)

- Pavilion (Ubuntu, 4 GB): Spark 4.2.0 (Scala 2.13.18, Java 17), Hadoop 3.4.3, Delta 4.4.0 (`io.delta:delta-spark_4.2_2.13:4.4.0`).
- Delta write and read verified locally and on HDFS.
- `/opt/spark/conf/spark-defaults.conf` sets 1 GB driver and executor memory and loads Delta by default.
- Environment variables live at the top of `~/.bashrc` on the Pavilion, so non-interactive SSH commands see them. The `dsh` helper function is at the end of the file.
- Spark standalone Master and Worker are not needed for local mode. Stop them with `$SPARK_HOME/sbin/stop-all.sh` to save memory.
- Legion: Python virtualenv in the project folder, `pyspark==4.2.0`, `delta-spark==4.4.0`, `pytest`. Project is on the D drive, outside OneDrive. The path contains spaces, so quote it in scripts.

## Decisions

- 2026-12-20: Default source is files in a landing folder, read with Spark file streaming. Kafka is an optional swap.
- 2026-12-20: Event shape is an envelope (`vehicle_id`, `event_ts`, `event_type`) plus a `UCD` payload grouped by ECU (`ecu1`, `ecu2`). Signal names follow COVESA VSS where possible. Check names against the VSS catalog before freezing the schema.
- 2026-12-20: Schema is in `simulator/schema.py`. `vehicle_event_schema` is the single name to use. Do not add aliases.
- 2026-12-20: Added `event_id` (string, not null) as the first field of `vehicle_event_schema`. It is a deterministic UUID (`uuid5` of seed, vehicle id and per-vehicle counter). Duplicates repeat the same `event_id`; silver deduplicates on it. Samples updated.
- 2026-12-20: Load and functional runs both follow the configured event sequences. A benchmark run is real time (`1d` means one day).

## Gotchas

- Spark file sources make every column nullable on read, so `nullable=False` in the schema is not enforced. Use quality checks.
- **Malformed lines (needs action in Week 1, Thursday):** to keep bad JSON lines instead of silently turning them into nulls, the bronze reader must use `mode=PERMISSIVE` and the schema must include a string column `_corrupt_record`. Add that column to the schema used for reading (not to the clean event schema), and route those rows to a bad-records table.
- Git ignores empty folders. A `.gitkeep` file keeps them. There is a stray `simulator/.gitkeepgit` file to remove.
- Do not put a virtualenv in a OneDrive folder.

## Open items

- Remove `simulator/.gitkeepgit` and the alias lines at the bottom of `schema.py`.
- Decide where the 1-day benchmark runs.
- Write ADR-001 (file-based landing zone).
- Day 0 leftovers: WSL2 memory cap (`.wslconfig`, needed before Week 4).
