"""Tests for simulator configuration loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from simulator.config import ConfigError, load_config, load_sequences, parse_duration


# Reusable valid configuration fixture; tests replace one value at a time.
VALID_CONFIG = """
run:
  profile: functional
  duration: 1m
  vehicles: 10
  seed: 7
  speed_up: 2
  tick_seconds: 1
output:
  local_dir: ./out
  file_every_seconds: 5
  max_events_per_file: 100
samples_dir: ./samples
sequences_file: ./sequences.yaml
defects:
  duplicates: {enabled: true, rate: 0.02}
  late_events: {enabled: true, rate: 0.05, max_delay: 10m}
  out_of_order: {enabled: true, rate: 0.01}
  missing_ecu2: {enabled: true, rate: 0.01}
  null_signals: {enabled: true, rate: 0.02, fields: [fuel_pct]}
  malformed: {enabled: false, rate: 0.001}
profiles: {}
"""


# Duration parsing tests cover both supported units and rejected text formats.
@pytest.mark.parametrize(
    ("text", "expected"),
    [("1s", 1.0), ("2m", 120.0), ("3h", 10800.0), ("1d", 86400.0)],
)
def test_parse_duration_valid(text: str, expected: float) -> None:
    assert parse_duration(text) == expected


@pytest.mark.parametrize("text", ["", "10", "1second", "1 s", "-1m", "s", "1w"])
def test_parse_duration_rejects_invalid(text: str) -> None:
    with pytest.raises(ValueError):
        parse_duration(text)


def write_yaml(tmp_path: Path, name: str, content: str) -> Path:
    """Write a test YAML file and return its path."""
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


# Profile and run validation tests.
def test_load_config_applies_profile_override(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "config.yaml",
        VALID_CONFIG.replace("profile: functional", "profile: load").replace(
            "profiles: {}",
            "profiles:\n  load:\n    vehicles: 500\n    defects_enabled: false",
        ),
    )

    config = load_config(str(path))

    assert config.run.profile == "load"
    assert config.run.vehicles == 500
    assert config.defects.duplicates.enabled is False


def test_unknown_profile_name_is_rejected(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, "config.yaml", VALID_CONFIG.replace("profile: functional", "profile: benchmark"))

    with pytest.raises(ConfigError, match="Unknown profile name"):
        load_config(str(path))


def test_unknown_profile_key_is_rejected(tmp_path: Path) -> None:
    content = VALID_CONFIG.replace("profiles: {}", "profiles:\n  load:\n    vehicle_count: 500")
    path = write_yaml(tmp_path, "config.yaml", content)

    with pytest.raises(ConfigError, match="Unknown key"):
        load_config(str(path))


@pytest.mark.parametrize(
    ("run_line", "message"),
    [
        ("vehicles: 0", "vehicles"),
        ("speed_up: 0.5", "speed_up"),
        ("duration: 0s", "duration"),
    ],
)
def test_basic_run_validation_errors(tmp_path: Path, run_line: str, message: str) -> None:
    field_name = run_line.split(":", 1)[0]
    replacements = {"vehicles": "  vehicles: 10", "speed_up": "  speed_up: 2", "duration": "  duration: 1m"}
    content = VALID_CONFIG.replace(replacements[field_name], "  " + run_line)
    path = write_yaml(tmp_path, "bad.yaml", content)

    with pytest.raises(ConfigError, match=message):
        load_config(str(path))


def test_tick_seconds_must_not_exceed_duration(tmp_path: Path) -> None:
    content = VALID_CONFIG.replace("  duration: 1m", "  duration: 5s").replace("  tick_seconds: 1", "  tick_seconds: 6")
    path = write_yaml(tmp_path, "bad.yaml", content)

    with pytest.raises(ConfigError, match="tick_seconds"):
        load_config(str(path))


# Defect settings and invalid-file tests.
@pytest.mark.parametrize("rate", [-0.1, 1.1])
def test_defect_rate_must_be_between_zero_and_one(tmp_path: Path, rate: float) -> None:
    content = VALID_CONFIG.replace("rate: 0.02", f"rate: {rate}", 1)
    path = write_yaml(tmp_path, "bad-rate.yaml", content)

    with pytest.raises(ConfigError, match="rate"):
        load_config(str(path))


def test_enabled_null_signals_requires_fields(tmp_path: Path) -> None:
    content = VALID_CONFIG.replace("null_signals: {enabled: true, rate: 0.02, fields: [fuel_pct]}", "null_signals: {enabled: true, rate: 0.02, fields: []}")
    path = write_yaml(tmp_path, "bad-null-signals.yaml", content)

    with pytest.raises(ConfigError, match="null_signals.fields"):
        load_config(str(path))


def test_enabled_late_events_requires_positive_max_delay(tmp_path: Path) -> None:
    content = VALID_CONFIG.replace("late_events: {enabled: true, rate: 0.05, max_delay: 10m}", "late_events: {enabled: true, rate: 0.05, max_delay: 0s}")
    path = write_yaml(tmp_path, "bad-late-events.yaml", content)

    with pytest.raises(ConfigError, match="late_events.max_delay"):
        load_config(str(path))


def test_missing_config_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(str(tmp_path / "missing.yaml"))


def test_invalid_yaml_is_rejected(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, "invalid.yaml", "run: [unterminated")

    with pytest.raises(ConfigError, match="Invalid YAML"):
        load_config(str(path))


# Design-document example loading tests.
def test_load_example_config_from_design() -> None:
    project_root = Path(__file__).resolve().parents[1]
    config = load_config(str(project_root / "simulator" / "config.yaml"))

    assert config.run.duration == 120.0
    assert config.run.vehicles == 50
    assert config.output.file_every_seconds == 5.0
    assert config.defects.late_events.max_delay == 600.0
    assert config.defects.null_signals.fields == ("fuel_pct",)


def test_load_example_sequences_from_design() -> None:
    project_root = Path(__file__).resolve().parents[1]
    sequences = load_sequences(str(project_root / "simulator" / "sequences.yaml"))

    assert len(sequences) == 2
    assert sequences[0].name == "normal_trip"
    assert sequences[0].weight == 8
    assert sequences[0].steps[1].every == 1.0
    assert sequences[0].steps[1].for_seconds == 300.0
    assert (sequences.idle.min_seconds, sequences.idle.max_seconds) == (30.0, 300.0)


# Sequence structure and timing validation tests.
def test_every_must_be_greater_than_zero(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "sequences.yaml",
        "sequences:\n  - name: trip\n    weight: 1\n    steps:\n      - {event: TELEMETRY, every: 0s, for: 1m}\nidle_between_trips: {min: 30s, max: 5m}\n",
    )

    with pytest.raises(ConfigError, match="every.*greater than 0"):
        load_sequences(str(path))


@pytest.mark.parametrize("missing", ["every", "for"])
def test_telemetry_requires_every_and_for(tmp_path: Path, missing: str) -> None:
    if missing == "every":
        fields = "for: 1m"
    else:
        fields = "every: 1s"
    path = write_yaml(
        tmp_path,
        "sequences.yaml",
        f"sequences:\n  - name: trip\n    weight: 1\n    steps:\n      - {{event: TELEMETRY, {fields}}}\nidle_between_trips: {{min: 30s, max: 5m}}\n",
    )

    with pytest.raises(ConfigError, match=missing):
        load_sequences(str(path))


def test_empty_steps_are_rejected(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "sequences.yaml",
        "sequences:\n  - name: trip\n    weight: 1\n    steps: []\nidle_between_trips: {min: 30s, max: 5m}\n",
    )

    with pytest.raises(ConfigError, match="steps must not be empty"):
        load_sequences(str(path))


def test_empty_sequences_are_rejected(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "sequences.yaml",
        "sequences: []\nidle_between_trips: {min: 30s, max: 5m}\n",
    )

    with pytest.raises(ConfigError, match="sequences list must not be empty"):
        load_sequences(str(path))


def test_duplicate_sequence_names_are_rejected(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "sequences.yaml",
        "sequences:\n  - name: trip\n    weight: 1\n    steps: [{event: IGNITION_ON}]\n  - name: trip\n    weight: 1\n    steps: [{event: IGNITION_OFF}]\nidle_between_trips: {min: 30s, max: 5m}\n",
    )

    with pytest.raises(ConfigError, match="Duplicate sequence name"):
        load_sequences(str(path))


def test_unknown_event_name_is_rejected_with_optional_allow_list(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "sequences.yaml",
        "sequences:\n  - name: trip\n    weight: 1\n    steps: [{event: GPS}]\nidle_between_trips: {min: 30s, max: 5m}\n",
    )

    with pytest.raises(ConfigError, match="Unknown event name"):
        load_sequences(str(path), allowed_events={"IGNITION_ON", "IGNITION_OFF"})


def test_missing_sequences_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_sequences(str(tmp_path / "missing.yaml"))


def test_invalid_sequence_yaml_is_rejected(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, "invalid.yaml", "sequences: [unterminated")

    with pytest.raises(ConfigError, match="Invalid YAML"):
        load_sequences(str(path))
