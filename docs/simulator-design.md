# Simulator design (v0.1, 2026-12-20)

Status: draft for review. Owner: Prasanna. Implementation: GitHub Copilot, reviewed against this document.

## 1. Purpose

A test harness that pretends to be a fleet of vehicles and writes their events as JSON Lines files into a landing folder. It serves two uses:

- **Functional testing:** repeatable runs with known defects, so every pipeline layer can be checked against a ground-truth manifest.
- **Load testing and benchmarking:** many vehicles and high event rates, including a real-time 1-day run.

In both uses vehicles follow the configured event sequences. Only the volume, the speed and the defect settings differ.

## 2. Decisions

| # | Decision | Detail |
| --- | --- | --- |
| 1 | Vehicle count is an input | `run.vehicles` in config, overridable on the command line |
| 2 | Defects are toggled in config | Each defect has `enabled` and `rate` |
| 3 | Load and functional are two profiles | Both follow sequences. Load raises vehicles and rate. Functional uses a fixed seed and known defect counts |
| 4 | Sample events live in a folder | `simulator/samples/`, one template per `event_type`. A test checks every sample against `schema.py` |
| 5 | Sequences are a second config file | `simulator/sequences.yaml`, for example IGNITION_ON, TELEMETRY, IGNITION_OFF |
| 6 | Malformed events can be injected | Off by default. Needs a `_corrupt_record` column in the bronze reader (see NOTES.md) |
| 7 | Output is a local folder | A separate watcher and pusher moves finished files to HDFS |
| 8 | Run time is a config value | `1s`, `2m`, `3h`, `1d` |
| 9 | Movement is realistic | Kinematic model, section 6 |
| 10 | Every event has an `event_id` | String, unique per logical event, first field of the schema. It is the duplicate key (section 5) |

## 3. Time model

- Default is real time: `speed_up: 1`. A benchmark run of `1d` really takes one day.
- `speed_up` greater than 1 exists only for quick development runs. Simulated time advances faster than the wall clock, and `event_ts` uses simulated time.
- A 1-day run must survive problems: write a checkpoint (current simulated time, per-vehicle state, next file number) every minute so a stopped run can resume, stop gracefully on Ctrl+C, and warn if free disk space is too low for the expected output.

## 4. Configuration

`simulator/config.yaml` (example):

```yaml
run:
  profile: functional        # functional | load
  duration: 2m               # 1s, 2m, 3h, 1d
  vehicles: 50
  seed: 42
  speed_up: 1
  tick_seconds: 1
output:
  local_dir: ./out/landing
  file_every_seconds: 5
  max_events_per_file: 1000
samples_dir: ./simulator/samples
sequences_file: ./simulator/sequences.yaml
defects:
  duplicates:   {enabled: true,  rate: 0.02}
  late_events:  {enabled: true,  rate: 0.05, max_delay: 10m}
  out_of_order: {enabled: true,  rate: 0.01}
  missing_ecu2: {enabled: true,  rate: 0.01}
  null_signals: {enabled: true,  rate: 0.02, fields: [fuel_pct]}
  malformed:    {enabled: false, rate: 0.001}
profiles:
  load:
    vehicles: 5000
    defects_enabled: false
```

`simulator/sequences.yaml` (example):

```yaml
sequences:
  - name: normal_trip
    weight: 8
    steps:
      - {event: IGNITION_ON}
      - {event: TELEMETRY, every: 1s, for: 5m}
      - {event: IGNITION_OFF}
  - name: trip_with_harsh_brake
    weight: 2
    steps:
      - {event: IGNITION_ON}
      - {event: TELEMETRY, every: 1s, for: 2m}
      - {event: HARSH_BRAKE}
      - {event: TELEMETRY, every: 1s, for: 2m}
      - {event: IGNITION_OFF}
idle_between_trips: {min: 30s, max: 5m}
```

Each vehicle runs its own state machine: pick a sequence by weight, walk its steps, idle, repeat.

## 5. Defects and ground truth

**Event identity.** Every event has an `event_id`: a UUID string made deterministically from the run seed, the vehicle id and a per-vehicle counter (`uuid5`), so the same seed gives the same ids. An exact duplicate repeats the same `event_id` and payload. A late event keeps its `event_id`. The silver layer removes duplicates on `event_id`.

Every injected defect is written to `out/manifest.jsonl`, one line per defect: defect type, event id, vehicle id, event timestamp, event type, file name. The silver layer is correct when it removes exactly the duplicates listed there.

Run statistics report (`out/run_report.json`, also printed at the end):

- run id, profile, seed, config hash, start and end time (wall clock and simulated)
- vehicles, sequences started and completed, events written, files written, bytes written
- events per second (average, peak)
- defects injected, by type, and defects skipped because they were disabled
- errors and retries

## 6. Movement model

The aim is data that makes trips and driver scores meaningful in Week 3.

- Each vehicle follows a route: an ordered list of latitude and longitude points inside a bounding box (stored in `simulator/routes/`). Start with 3 to 5 hand-made routes, for example around Pune.
- Each tick: pick a target speed from the route segment (for example 30 to 60 km/h, lower near turns). Change speed by at most a set acceleration (for example 2.5 m/s squared up, 4 m/s squared down). Advance along the route by speed multiplied by tick length, using the haversine distance. At the end of the route, reverse or pick another route.
- Derived signals: fuel falls in proportion to distance (a fixed litres per 100 km), engine RPM follows speed through a simple gear table, `speed_kmh` has a little noise.
- A `HARSH_BRAKE` step forces a large deceleration in one tick.
- No AI agent is needed. A small deterministic model is easier to test and repeat. AI belongs in the AI layer (Weeks 5 and 6).

## 7. Output and file protocol

- Format: JSON Lines, one event per line, matching `vehicle_event_schema`.
- Write each file as `name.tmp`, then rename to `events_<runid>_<UTC time>_<seq>.jsonl` when complete. A file is never changed after the rename.
- Names are unique and sortable.

## 8. Watcher and pusher

- Watcher (Python, `watchdog` library) watches the local landing folder for finished `.jsonl` files and ignores `.tmp`.
- Transfer: copy to a staging folder on the Pavilion over SSH (`scp`), then a script there runs `hdfs dfs -put` to a temporary name and renames inside HDFS to `hdfs:///landing/telemetry`.
- A pushed-files record prevents double pushes after a restart. Failures are retried with a delay, and repeated failures are logged and counted in the run report.

## 9. Acceptance criteria

- A one-minute run produces uniquely named files, and no half-written file is ever visible in the landing folder.
- With the same seed and config, two runs produce identical events.
- Manifest counts equal the defects actually present in the files.
- Every line of a run with no malformed defect parses against `vehicle_event_schema`.
- Every sample passes the schema check.
- The run report matches the files on disk.
- A 1-day run can be stopped and resumed from its checkpoint.

## 10. Open questions

1. Where to run the simulator for the 1-day benchmark: the Legion must stay on for a day, so consider running it on the Pavilion.
2. Which routes to use first.

## 11. Design document versus ADR

This is a design document: it describes how the whole simulator works. An ADR (architecture decision record) records one decision and why, for example "ADR-001: file-based landing zone instead of Kafka for the default source". Write ADRs in `docs/adr/` for the decisions that could be questioned later, and link them from here.
