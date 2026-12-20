"""Configuration loading and validation for the vehicle simulator."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

import yaml


# Duration parsing constants used by every simulator timing field.
_DURATION_PATTERN = re.compile(r"^(\d+(?:\.\d+)?)([smhd])$", re.IGNORECASE)
_DURATION_MULTIPLIERS = {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}


def parse_duration(text: str) -> float:
    """Parse an s/m/h/d duration into seconds."""
    if not isinstance(text, str):
        raise ValueError("Duration must be a string")

    match = _DURATION_PATTERN.fullmatch(text.strip())
    if not match:
        raise ValueError(f"Invalid duration {text!r}; expected a number followed by s, m, h, or d")

    amount = float(match.group(1))
    unit = match.group(2).lower()
    return amount * _DURATION_MULTIPLIERS[unit]


# Dataclasses below keep the loaded configuration immutable and type-safe.
@dataclass(frozen=True)
class RunConfig:
    """Settings controlling a simulator run."""

    profile: str
    duration: float
    vehicles: int
    seed: int
    speed_up: float
    tick_seconds: float


@dataclass(frozen=True)
class OutputConfig:
    """Settings controlling landing-zone files."""

    local_dir: str
    file_every_seconds: float
    max_events_per_file: int


@dataclass(frozen=True)
class DefectConfig:
    """Settings for one injected defect type."""

    enabled: bool = False
    rate: float = 0.0
    max_delay: float = 0.0
    fields: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class DefectsConfig:
    """All defect settings for a run."""

    duplicates: DefectConfig
    late_events: DefectConfig
    out_of_order: DefectConfig
    missing_ecu2: DefectConfig
    null_signals: DefectConfig
    malformed: DefectConfig


@dataclass(frozen=True)
class SimConfig:
    """Complete simulator configuration."""

    run: RunConfig
    output: OutputConfig
    samples_dir: str
    sequences_file: str
    defects: DefectsConfig


@dataclass(frozen=True)
class SequenceStep:
    """One event-producing step in a sequence."""

    event: str
    every: float | None = None
    for_seconds: float | None = None


@dataclass(frozen=True)
class Sequence:
    """One weighted vehicle event sequence."""

    name: str
    weight: int
    steps: tuple[SequenceStep, ...]


@dataclass(frozen=True)
class IdleRange:
    """Minimum and maximum time to idle between trips."""

    min_seconds: float
    max_seconds: float


@dataclass(frozen=True)
class SequenceConfig:
    """Loaded sequences and their idle range, usable as a list."""

    sequences: tuple[Sequence, ...]
    idle: IdleRange

    def __iter__(self) -> Iterator[Sequence]:
        return iter(self.sequences)

    def __len__(self) -> int:
        return len(self.sequences)

    def __getitem__(self, index: int) -> Sequence:
        return self.sequences[index]


class ConfigError(ValueError):
    """Raised when configuration data is invalid."""


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigError(f"{name} must be a YAML mapping")
    return value


def _read_yaml(path: str) -> Mapping[str, Any]:
    yaml_path = Path(path)
    if not yaml_path.is_file():
        raise ConfigError(f"Configuration file not found: {path}")
    try:
        with yaml_path.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file)
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {path}: {exc}") from exc
    return _mapping(data or {}, str(yaml_path))


def _as_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be true or false")
    return value


def _as_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{name} must be an integer")
    return value


def _as_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{name} must be numeric")
    return float(value)


def _duration(value: Any, name: str) -> float:
    if not isinstance(value, str):
        raise ConfigError(f"{name} must be a duration string")
    try:
        return parse_duration(value)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc


def _seconds(value: Any, name: str) -> float:
    """Parse a duration string or numeric seconds value."""
    if isinstance(value, str):
        return _duration(value, name)
    return _as_float(value, name)


def _parse_defect(name: str, value: Any) -> DefectConfig:
    data = _mapping(value, f"defects.{name}")
    enabled = _as_bool(data.get("enabled", False), f"defects.{name}.enabled")
    rate = _as_float(data.get("rate", 0.0), f"defects.{name}.rate")
    max_delay = (
        _duration(data["max_delay"], f"defects.{name}.max_delay")
        if "max_delay" in data
        else 0.0
    )
    fields_value = data.get("fields", [])
    if not isinstance(fields_value, list) or not all(isinstance(item, str) for item in fields_value):
        raise ConfigError(f"defects.{name}.fields must be a list of strings")
    return DefectConfig(enabled=enabled, rate=rate, max_delay=max_delay, fields=tuple(fields_value))


def load_config(path: str) -> SimConfig:
    """Load and validate a simulator YAML configuration."""
    # Load raw YAML once, then validate each section as a focused type-safe block.
    data = _read_yaml(path)

    # Profile selection controls which run values override the functional defaults.
    run_data = dict(_mapping(data.get("run"), "run"))
    profile_name = str(run_data.get("profile", "functional"))
    allowed_profiles = {"functional", "load"}
    if profile_name not in allowed_profiles:
        raise ConfigError(f"Unknown profile name: {profile_name}")

    profiles = _mapping(data.get("profiles", {}), "profiles")
    allowed_profile_keys = {"vehicles", "duration", "seed", "speed_up", "tick_seconds", "defects_enabled"}
    for configured_profile, profile_value in profiles.items():
        if configured_profile not in allowed_profiles:
            raise ConfigError(f"Unknown profile name: {configured_profile}")
        profile_data = _mapping(profile_value, f"profiles.{configured_profile}")
        unknown_keys = set(profile_data) - allowed_profile_keys
        if unknown_keys:
            unknown = ", ".join(sorted(str(key) for key in unknown_keys))
            raise ConfigError(f"Unknown key(s) in profiles.{configured_profile}: {unknown}")

    profile = profiles.get(profile_name)
    if profile is not None:
        run_data.update(dict(_mapping(profile, f"profiles.{profile_name}")))

    # Run values are parsed and checked before constructing RunConfig.
    duration_value = run_data.get("duration")
    duration = _duration(duration_value, "run.duration")
    vehicles = _as_int(run_data.get("vehicles"), "run.vehicles")
    seed = _as_int(run_data.get("seed"), "run.seed")
    speed_up = _as_float(run_data.get("speed_up"), "run.speed_up")
    tick_seconds = _as_float(run_data.get("tick_seconds"), "run.tick_seconds")

    if vehicles < 1:
        raise ConfigError("run.vehicles must be at least 1")
    if duration <= 0:
        raise ConfigError("run.duration must be greater than 0")
    if speed_up < 1:
        raise ConfigError("run.speed_up must be at least 1")
    if tick_seconds <= 0:
        raise ConfigError("run.tick_seconds must be greater than 0")
    if tick_seconds > duration:
        raise ConfigError("run.tick_seconds must not be greater than run.duration")

    # Output settings determine the landing directory and file rollover limits.
    output_data = _mapping(data.get("output"), "output")
    file_every = _seconds(output_data.get("file_every_seconds"), "output.file_every_seconds")
    max_events = _as_int(output_data.get("max_events_per_file"), "output.max_events_per_file")
    local_dir = output_data.get("local_dir")
    if not isinstance(local_dir, str):
        raise ConfigError("output.local_dir must be a string")

    if file_every <= 0:
        raise ConfigError("output.file_every_seconds must be greater than 0")
    if max_events < 1:
        raise ConfigError("output.max_events_per_file must be at least 1")

    # Defects are parsed independently so disabled settings cannot hide structural errors.
    defects_data = _mapping(data.get("defects"), "defects")
    defect_names = ("duplicates", "late_events", "out_of_order", "missing_ecu2", "null_signals", "malformed")
    parsed_defects = {
        name: _parse_defect(name, defects_data.get(name, {}))
        for name in defect_names
    }

    defects_enabled = run_data.pop("defects_enabled", None)
    if defects_enabled is not None:
        defects_enabled = _as_bool(defects_enabled, "profiles.defects_enabled")
        if not defects_enabled:
            parsed_defects = {
                name: DefectConfig(
                    enabled=False,
                    rate=defect.rate,
                    max_delay=defect.max_delay,
                    fields=defect.fields,
                )
                for name, defect in parsed_defects.items()
            }

    for name, defect in parsed_defects.items():
        if defect.rate < 0 or defect.rate > 1:
            raise ConfigError(f"defects.{name}.rate must be between 0 and 1")
        if defect.max_delay < 0:
            raise ConfigError(f"defects.{name}.max_delay must not be negative")
        if name == "null_signals" and defect.enabled and not defect.fields:
            raise ConfigError("defects.null_signals.fields must not be empty when enabled")
        if name == "late_events" and defect.enabled and defect.max_delay <= 0:
            raise ConfigError("defects.late_events.max_delay must be greater than 0 when enabled")

    defects = DefectsConfig(**parsed_defects)
    run = RunConfig(
        profile=profile_name,
        duration=duration,
        vehicles=vehicles,
        seed=seed,
        speed_up=speed_up,
        tick_seconds=tick_seconds,
    )
    output = OutputConfig(
        local_dir=local_dir,
        file_every_seconds=file_every,
        max_events_per_file=max_events,
    )

    samples_dir = data.get("samples_dir")
    sequences_file = data.get("sequences_file")
    if not isinstance(samples_dir, str):
        raise ConfigError("samples_dir must be a string")
    if not isinstance(sequences_file, str):
        raise ConfigError("sequences_file must be a string")

    return SimConfig(
        run=run,
        output=output,
        samples_dir=samples_dir,
        sequences_file=sequences_file,
        defects=defects,
    )


def load_sequences(path: str, allowed_events: Iterable[str] | None = None) -> SequenceConfig:
    """Load weighted event sequences and the idle range."""
    # Parse YAML, then enforce a non-empty sequence list and a fixed event allow-list.
    data = _read_yaml(path)
    allowed = set(allowed_events or ("IGNITION_ON", "TELEMETRY", "HARSH_BRAKE", "IGNITION_OFF"))

    sequences_data = data.get("sequences")
    if not isinstance(sequences_data, list):
        raise ConfigError("sequences must be a list")
    if not sequences_data:
        raise ConfigError("sequences list must not be empty")

    sequences: list[Sequence] = []
    sequence_names: set[str] = set()
    for index, raw_sequence in enumerate(sequences_data):
        sequence_data = _mapping(raw_sequence, f"sequences[{index}]")
        name = sequence_data.get("name")
        if not isinstance(name, str) or not name:
            raise ConfigError(f"sequences[{index}].name must be a non-empty string")
        if name in sequence_names:
            raise ConfigError(f"Duplicate sequence name: {name}")
        sequence_names.add(name)

        weight = _as_int(sequence_data.get("weight"), f"sequences[{index}].weight")
        if weight < 1:
            raise ConfigError(f"sequences[{index}].weight must be at least 1")

        raw_steps = sequence_data.get("steps")
        if not isinstance(raw_steps, list):
            raise ConfigError(f"sequences[{index}].steps must be a list")
        if not raw_steps:
            raise ConfigError(f"sequences[{index}].steps must not be empty")

        steps: list[SequenceStep] = []
        for step_index, raw_step in enumerate(raw_steps):
            step_data = _mapping(raw_step, f"sequences[{index}].steps[{step_index}]")
            event = step_data.get("event")
            if not isinstance(event, str):
                raise ConfigError(f"sequences[{index}].steps[{step_index}].event must be a string")
            if event not in allowed:
                raise ConfigError(f"Unknown event name: {event}")

            every = None
            if "every" in step_data:
                every = _duration(step_data["every"], f"sequences[{index}].steps[{step_index}].every")
                if every <= 0:
                    raise ConfigError(f"sequences[{index}].steps[{step_index}].every must be greater than 0")

            for_seconds = None
            if "for" in step_data:
                for_seconds = _duration(step_data["for"], f"sequences[{index}].steps[{step_index}].for")
                if for_seconds <= 0:
                    raise ConfigError(f"sequences[{index}].steps[{step_index}].for must be greater than 0")

            if event == "TELEMETRY":
                if every is None:
                    raise ConfigError(f"TELEMETRY step {step_index} is missing every")
                if for_seconds is None:
                    raise ConfigError(f"TELEMETRY step {step_index} is missing for")

            steps.append(SequenceStep(event=event, every=every, for_seconds=for_seconds))

        sequences.append(Sequence(name=name, weight=weight, steps=tuple(steps)))

    idle_data = _mapping(data.get("idle_between_trips"), "idle_between_trips")
    idle_min = _duration(idle_data.get("min"), "idle_between_trips.min")
    idle_max = _duration(idle_data.get("max"), "idle_between_trips.max")
    if idle_min < 0:
        raise ConfigError("idle_between_trips.min must not be negative")
    if idle_max < idle_min:
        raise ConfigError("idle_between_trips.max must not be less than min")

    return SequenceConfig(sequences=tuple(sequences), idle=IdleRange(idle_min, idle_max))
