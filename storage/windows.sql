-- Incremental GD3.6 migration for existing Plaza volumes.
CREATE TABLE IF NOT EXISTS plaza.stream_batches (
    site_id text NOT NULL REFERENCES plaza.sites,
    session_id text NOT NULL,
    batch_id bigint NOT NULL CHECK (batch_id >= 0),
    digest text NOT NULL,
    row_count integer NOT NULL CHECK (row_count > 0),
    committed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (site_id, session_id, batch_id)
);

CREATE TABLE IF NOT EXISTS plaza.minute_windows (
    site_id text NOT NULL,
    session_id text NOT NULL,
    camera_id text NOT NULL,
    zone_id text NOT NULL,
    window_start timestamptz NOT NULL,
    window_end timestamptz NOT NULL,
    batch_id bigint NOT NULL,
    camera_windows integer NOT NULL,
    zone_windows integer NOT NULL,
    frames_observed integer NOT NULL,
    frames_missing integer NOT NULL,
    person_count_end integer,
    person_count_max integer,
    person_count_avg double precision,
    occupancy integer,
    reported_inflow integer,
    reported_outflow integer,
    inflow integer NOT NULL,
    outflow integer NOT NULL,
    forward integer NOT NULL,
    reverse integer NOT NULL,
    lines jsonb NOT NULL,
    PRIMARY KEY (site_id, session_id, camera_id, zone_id, window_start, window_end),
    FOREIGN KEY (site_id, camera_id) REFERENCES plaza.cameras,
    FOREIGN KEY (site_id, zone_id) REFERENCES plaza.zones,
    FOREIGN KEY (site_id, session_id, batch_id) REFERENCES plaza.stream_batches,
    CHECK (window_end = window_start + interval '1 minute'),
    CHECK (least(camera_windows, zone_windows, frames_observed, frames_missing,
                 inflow, outflow, forward, reverse) >= 0)
);
CREATE INDEX IF NOT EXISTS minute_windows_time ON plaza.minute_windows(site_id, session_id, window_start);
