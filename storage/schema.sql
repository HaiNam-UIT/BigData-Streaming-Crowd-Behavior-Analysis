-- Applied on first boot and safe to rerun on the GD3.1 schema.
BEGIN;
CREATE SCHEMA IF NOT EXISTS plaza;
SET LOCAL search_path = plaza, pg_catalog;

CREATE TABLE IF NOT EXISTS sites (
    site_id text PRIMARY KEY,
    name text NOT NULL
);
CREATE TABLE IF NOT EXISTS cameras (
    site_id text REFERENCES sites,
    camera_id text CHECK (camera_id ~ '^CAM[0-9]{2,3}$'),
    PRIMARY KEY (site_id, camera_id)
);
CREATE TABLE IF NOT EXISTS zones (
    site_id text REFERENCES sites,
    zone_id text,
    area_m2 double precision CHECK (area_m2 > 0),
    PRIMARY KEY (site_id, zone_id)
);
CREATE TABLE IF NOT EXISTS edges (
    site_id text,
    edge_id text,
    from_zone text NOT NULL,
    to_zone text NOT NULL,
    PRIMARY KEY (site_id, edge_id),
    FOREIGN KEY (site_id, from_zone) REFERENCES zones,
    FOREIGN KEY (site_id, to_zone) REFERENCES zones,
    CHECK (from_zone <> to_zone)
);

CREATE TABLE IF NOT EXISTS camera_metrics (
    site_id text,
    session_id text,
    camera_id text,
    window_start timestamptz,
    window_end timestamptz,
    frames_observed integer NOT NULL CHECK (frames_observed >= 0),
    frames_missing integer NOT NULL CHECK (frames_missing >= 0),
    person_count_end integer CHECK (person_count_end >= 0),
    person_count_avg double precision CHECK (person_count_avg >= 0),
    person_count_max integer CHECK (person_count_max >= 0),
    PRIMARY KEY (site_id, session_id, camera_id, window_start, window_end),
    FOREIGN KEY (site_id, camera_id) REFERENCES cameras,
    CHECK (window_end > window_start AND frames_observed + frames_missing > 0),
    CHECK ((frames_observed = 0 AND person_count_end IS NULL AND person_count_avg IS NULL AND person_count_max IS NULL)
        OR (frames_observed > 0 AND person_count_end IS NOT NULL AND person_count_avg IS NOT NULL
            AND person_count_max IS NOT NULL AND person_count_max >= person_count_end
            AND person_count_max >= person_count_avg))
);

CREATE TABLE IF NOT EXISTS zone_crossings (
    site_id text,
    session_id text,
    camera_id text,
    line_id text,
    line_type text NOT NULL,
    edge_id text,
    zone_id text,
    track_id bigint CHECK (track_id >= 0),
    frame_id bigint CHECK (frame_id >= 0),
    "timestamp" timestamptz NOT NULL,
    direction text NOT NULL,
    x double precision NOT NULL,
    y double precision NOT NULL,
    PRIMARY KEY (site_id, session_id, camera_id, line_id, track_id, frame_id),
    FOREIGN KEY (site_id, camera_id) REFERENCES cameras,
    FOREIGN KEY (site_id, edge_id) REFERENCES edges,
    FOREIGN KEY (site_id, zone_id) REFERENCES zones,
    CHECK ((line_type = 'boundary' AND direction IN ('IN','OUT') AND zone_id IS NOT NULL)
        OR (line_type = 'flow' AND direction IN ('FORWARD','REVERSE')))
);
CREATE INDEX IF NOT EXISTS crossings_time ON zone_crossings (site_id, session_id, "timestamp");

CREATE TABLE IF NOT EXISTS zone_state (
    site_id text,
    session_id text,
    zone_id text,
    window_start timestamptz,
    window_end timestamptz,
    occupancy integer CHECK (occupancy >= 0),
    inflow integer CHECK (inflow >= 0),
    outflow integer CHECK (outflow >= 0),
    PRIMARY KEY (site_id, session_id, zone_id, window_start, window_end),
    FOREIGN KEY (site_id, zone_id) REFERENCES zones,
    CHECK (window_end > window_start)
);
CREATE TABLE IF NOT EXISTS edge_flow (
    site_id text,
    session_id text,
    edge_id text,
    window_start timestamptz,
    window_end timestamptz,
    flow integer NOT NULL CHECK (flow >= 0),
    PRIMARY KEY (site_id, session_id, edge_id, window_start, window_end),
    FOREIGN KEY (site_id, edge_id) REFERENCES edges,
    CHECK (window_end > window_start)
);
CREATE TABLE IF NOT EXISTS forecasts (
    site_id text REFERENCES sites,
    session_id text,
    target_type text CHECK (target_type IN ('zone','edge','route')),
    target_id text,
    "timestamp" timestamptz,
    horizon_minutes smallint CHECK (horizon_minutes IN (1,3,5)),
    model_version text,
    prediction double precision NOT NULL CHECK (prediction >= 0),
    PRIMARY KEY (site_id, session_id, target_type, target_id, "timestamp", horizon_minutes, model_version)
);
CREATE TABLE IF NOT EXISTS alerts (
    site_id text,
    alert_id text,
    zone_id text NOT NULL,
    edge_id text,
    "timestamp" timestamptz NOT NULL,
    alert_type text NOT NULL,
    severity text NOT NULL CHECK (severity IN ('info','warning','critical')),
    evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence) = 'object'),
    rule_id text,
    message text,
    PRIMARY KEY (site_id, alert_id),
    FOREIGN KEY (site_id, zone_id) REFERENCES zones,
    FOREIGN KEY (site_id, edge_id) REFERENCES edges
);
CREATE INDEX IF NOT EXISTS alerts_time ON alerts (site_id, zone_id, "timestamp" DESC);
COMMIT;
