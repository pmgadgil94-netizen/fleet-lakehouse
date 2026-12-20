# Copilot prompts for the simulator

Use these in order, one per Copilot chat. After each step run `pytest`, read the code, and only then move on. Keep `docs/simulator-design.md` open in the editor so Copilot can see it.

Review checklist for every step: does it match the design document, are tests included and passing, is there any hidden `datetime.now()` or global random call, and can you explain each function out loud.

## Step 1: config and durations (`simulator/config.py`)

Implement `simulator/config.py` following sections 3 and 4 of `docs/simulator-design.md`.

- `parse_duration(text: str) -> float` returns seconds for values like `1s`, `2m`, `3h`, `1d`. Reject anything else with a clear `ValueError`.
- A frozen dataclass `SimConfig` (with nested dataclasses for run, output and each defect) loaded by `load_config(path: str) -> SimConfig` from YAML.
- Apply the `profiles` section: when `run.profile` is `load`, its values override the base values.
- Validate: vehicles at least 1, rates between 0 and 1, `speed_up` at least 1, duration greater than 0.
- Also implement `load_sequences(path: str)` for `sequences.yaml` returning a list of sequences with name, weight and steps, plus the idle range. Parse `every` and `for` with `parse_duration`.

Tests: durations (valid and invalid), profile override, validation errors, and loading the example configs from the design document.

## Step 2: event ids and sample templates (`simulator/events.py`)

- `make_event_id(seed: int, vehicle_id: str, counter: int) -> str` returns a UUID string using `uuid.uuid5`, deterministic for the same inputs.
- `load_samples(samples_dir: str) -> dict[str, dict]` loads the `.json` templates, keyed by `event_type`. Skip files whose names start with `malformed_` and the `telemetry_*` variants.
- `build_event(template, event_id, vehicle_id, event_ts, ecu1, ecu2) -> dict` returns a new event from a template and does not change the template.
- Timestamps are written as ISO 8601 UTC with milliseconds and a trailing `Z`.

Tests: ids are repeatable and unique across counters; templates are not modified; every built event has exactly the fields of `vehicle_event_schema` (write a small validator that checks field names and Python types against the schema fields, because we do not start Spark in unit tests).

## Step 3: movement model (`simulator/movement.py`)

Implement section 6 of the design document.

- A `Route` is a list of (lat, lon) points loaded from a JSON file in `simulator/routes/`. Create two small example routes near Pune with at least 8 points each.
- `VehicleState` holds route, position along route, speed in m/s, fuel percent and direction.
- `step(state, dt_seconds, rng) -> VehicleState` advances one tick: target speed from the route segment, acceleration limit 2.5 m/s squared up and 4 m/s squared down, distance equals speed times dt, haversine distance along the route, reverse at the route end, fuel falls in proportion to distance, RPM from speed through a simple gear table, and small noise on `speed_kmh`.
- `harsh_brake(state)` forces a large deceleration in one tick.
- Return `ecu1` and `ecu2` dictionaries from a helper `signals(state)`.

Tests: speed never exceeds the limit or changes faster than the acceleration limits; the vehicle moves along the route; fuel never increases; the same seed gives the same path.

## Step 4: sequences and vehicle state machine (`simulator/vehicle.py`)

- A `Vehicle` runs its own state machine: pick a sequence by weight using `rng`, walk its steps (`IGNITION_ON`, `TELEMETRY` every N seconds for a duration, `HARSH_BRAKE`, `IGNITION_OFF`), then idle for a random time in the configured range, and repeat.
- `Vehicle.tick(sim_time) -> list[dict]` returns the events due at this simulated time. It increments its own counter for event ids.
- Both profiles use this same state machine.

Tests: with a fixed seed, a vehicle emits events in the order of its sequence; telemetry spacing matches `every`; ignition off always follows ignition on; two runs give identical events.

## Step 5: defects and manifest (`simulator/defects.py`)

Implement section 5 of the design document.

- `apply_defects(events, config, rng, sim_time) -> (events_out, manifest_rows)` handles duplicates (same `event_id`, same payload), late events (older `event_ts`, up to `max_delay`, same `event_id`), out-of-order shuffling inside a batch, a missing `ecu2` block, and null `fuel_pct`.
- Each injected defect appends a manifest row: defect type, event id, vehicle id, event timestamp, event type, file name (filled in by the writer).
- Malformed events (truncated JSON, wrong types) are produced only when the `malformed` defect is enabled, as raw strings, and are also in the manifest.
- A disabled defect never fires.

Tests: injected counts are close to the configured rates over a large sample; every defect appears in the manifest; disabled defects produce nothing; same seed gives the same result.

## Step 6: atomic file writer (`simulator/writer.py`)

- `LandingWriter` buffers lines and rolls to a new file every `file_every_seconds` or `max_events_per_file`.
- Write to `name.tmp`, flush, close, then rename to `events_<runid>_<UTC time>_<seq>.jsonl`. Names are unique and sortable.
- `close()` writes any remaining buffer.
- Record the file name in the manifest rows for events it wrote.

Tests: no `.tmp` file remains after close; names are unique; every line of every file parses as JSON (except deliberate malformed lines); a reader polling the folder during writing never sees a partial `.jsonl` file.

## Step 7: main loop, statistics and checkpoint (`simulator/generate.py`)

- Command line: `--config path`, with overrides `--vehicles`, `--duration`, `--seed`.
- Main loop: advance simulated time by `tick_seconds`, divided by `speed_up` for sleeping, collect events from all vehicles, apply defects, write, and repeat until the duration ends.
- Write `out/manifest.jsonl` and `out/run_report.json` (fields in section 5 of the design document), and print a short summary.
- Checkpoint every minute to `out/checkpoint.json` (simulated time, per-vehicle state, next file number, counters). On start, resume from it if `--resume` is given.
- Stop gracefully on Ctrl+C: flush the writer, write the report, and write a final checkpoint.

Tests: a 10-second run with a fixed seed twice gives identical files; the report counts match the files and the manifest; a stopped and resumed run produces the same total as an uninterrupted one.

## Later (not now)

The watcher and pusher (Thursday), the load profile at scale, and the realistic route set for Week 3.
