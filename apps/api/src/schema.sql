-- One row per measurement-v1 message. Safe to run again: existing objects are kept.
CREATE TABLE IF NOT EXISTS measurements (
    event_id             text PRIMARY KEY,
    schema_version       text NOT NULL,
    kind                 text NOT NULL CHECK (kind IN ('mag', 'plasma')),
    measurement_time_utc timestamptz NOT NULL,
    received_at_utc      timestamptz NOT NULL,
    source               text NOT NULL,
    quality              integer,
    bz_gsm_nt            double precision,
    speed_km_s           double precision,
    density_cm3          double precision,
    is_simulated         boolean NOT NULL,
    run_id               text,
    -- A magnetic field row has no plasma values, and the other way round.
    CHECK (kind = 'mag' OR bz_gsm_nt IS NULL),
    CHECK (kind = 'plasma' OR (speed_km_s IS NULL AND density_cm3 IS NULL)),
    -- Simulated rows always name their run; real rows never do.
    CHECK (is_simulated = (run_id IS NOT NULL))
);

-- The API reads one kind over a time range.
CREATE INDEX IF NOT EXISTS measurements_kind_time ON measurements (kind, measurement_time_utc);
