# Sample events

<!-- Describes valid and malformed JSON event templates used by simulator tests. -->

One template per `event_type`. The generator copies a template, then fills in the vehicle id, timestamp and signal values from the movement model.

- The `.json` files are pretty-printed for reading. Real output files hold one event per line (JSON Lines).
- A test must check that every `.json` sample parses against `vehicle_event_schema` in `simulator/schema.py`, and that every `malformed_*` sample does not.
- Every sample carries an `event_id`. The generator replaces it with a fresh deterministic id for each event it writes.
- `schema.py` is the source of truth. If a sample and the schema disagree, fix the sample.
