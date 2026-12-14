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

-- By was added to measurement-v1 later (#44). Adding it here, and not in CREATE TABLE above,
-- gives a new database and one created before the change the same column and check.
-- When the column already exists, the statement changes nothing. Older rows keep NULL.
ALTER TABLE measurements ADD COLUMN IF NOT EXISTS by_gsm_nt double precision
    CHECK (kind = 'mag' OR by_gsm_nt IS NULL);

-- The API reads one kind over a time range.
CREATE INDEX IF NOT EXISTS measurements_kind_time ON measurements (kind, measurement_time_utc);

-- One row per forecast-v1 message. A forecast is a model output, not an observation.
CREATE TABLE IF NOT EXISTS forecasts (
    event_id            text PRIMARY KEY,
    schema_version      text NOT NULL,
    forecast_time_utc   timestamptz NOT NULL,
    target_end_utc      timestamptz NOT NULL,
    issued_at_utc       timestamptz NOT NULL,
    status              text NOT NULL CHECK (status IN ('forecast', 'insufficient_data')),
    probability_g1_plus double precision,
    threshold           double precision NOT NULL,
    above_threshold     boolean,
    model_version       text NOT NULL,
    feature_version     text NOT NULL,
    features            jsonb NOT NULL,  -- the model inputs of feature_version, as in the message
    sources             text[] NOT NULL,
    is_simulated        boolean NOT NULL,
    run_id              text,
    -- Without a forecast there is no probability, never a zero in its place.
    CHECK ((status = 'forecast') = (probability_g1_plus IS NOT NULL)),
    CHECK ((probability_g1_plus IS NULL) = (above_threshold IS NULL)),
    CHECK (is_simulated = (run_id IS NOT NULL))
);
