"""PySpark schema for fleet vehicle event data."""

from pyspark.sql.types import (
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)


ecu1_schema = StructType(
    [
        StructField("lat", DoubleType(), nullable=True),
        StructField("lon", DoubleType(), nullable=True),
        StructField("speed_kmh", DoubleType(), nullable=True),
    ]
)

ecu2_schema = StructType(
    [
        StructField("fuel_pct", DoubleType(), nullable=True),
        StructField("engine_rpm", IntegerType(), nullable=True),
    ]
)

ucd_schema = StructType(
    [
        StructField("ecu1", ecu1_schema, nullable=True),
        StructField("ecu2", ecu2_schema, nullable=True),
    ]
)

vehicle_event_schema = StructType(
    [
        StructField("event_id", StringType(), nullable=False),
        StructField("vehicle_id", StringType(), nullable=False),
        StructField("event_ts", TimestampType(), nullable=False),
        StructField("event_type", StringType(), nullable=False),
        StructField("UCD", ucd_schema, nullable=True),
    ]
)


# Convenience aliases for consumers using shorter names.
fleet_schema = vehicle_event_schema
schema = vehicle_event_schema