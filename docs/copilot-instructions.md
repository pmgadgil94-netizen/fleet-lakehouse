# Copilot instructions for fleet-lakehouse

This repo is a telemetry lakehouse project (PySpark, Delta, Airflow). The first component is a vehicle event simulator.

Read `docs/simulator-design.md` before writing any simulator code. It is the specification. `simulator/schema.py` defines the event shape and is the source of truth for field names and types. `simulator/samples/` holds one template per event type.

Rules:

- Python 3.11 or newer, type hints on all functions, short docstrings.
- Standard library plus PyYAML and pytest only, unless a prompt says otherwise. No pandas.
- No global state and no module-level randomness. Take a `random.Random` instance (seeded from config) as an argument.
- Use simulated time passed in as an argument. Do not call `datetime.now()` inside logic, so that tests are repeatable.
- Never edit a file after it has been renamed into the landing folder.
- Every module gets a `tests/test_<module>.py` with pytest tests.
- Keep functions small and name them after what they do. Do not add features that are not in the design document.
