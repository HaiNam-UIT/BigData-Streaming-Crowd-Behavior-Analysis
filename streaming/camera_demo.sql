SET 'pipeline.name' = 'Two-camera frame pairing';
SET 'parallelism.default' = '1';
SET 'pipeline.auto-watermark-interval' = '100ms';
SET 'table.exec.source.idle-timeout' = '2s';
SET 'table.dml-sync' = 'true';

CREATE TEMPORARY TABLE camera_frames (
    site_id STRING,
    session_id STRING,
    camera_id STRING,
    frame_id BIGINT,
    capture_ms BIGINT,
    source_type STRING,
    detector STRING,
    inference_ms DOUBLE,
    detections ARRAY<ROW<bbox_xyxy ARRAY<DOUBLE>, confidence DOUBLE>>,
    jpeg_base64 STRING,
    capture_time AS TO_TIMESTAMP_LTZ(capture_ms, 3),
    WATERMARK FOR capture_time AS capture_time - INTERVAL '0.200' SECOND
) WITH (
    'connector' = 'kafka',
    'topic' = 'camera-demo-01-03-frames',
    'properties.bootstrap.servers' = 'kafka:29092',
    'properties.group.id' = 'camera-demo-flink',
    'scan.startup.mode' = 'earliest-offset',
    'format' = 'json'
);

CREATE TEMPORARY TABLE camera_pairs (
    site_id STRING,
    session_id STRING,
    slot_start TIMESTAMP(3),
    source_type STRING,
    detector STRING,
    cam01_capture_ms BIGINT,
    cam01_frame_id BIGINT,
    cam01_jpeg STRING,
    cam01_person_count INT,
    cam01_inference_ms DOUBLE,
    cam03_capture_ms BIGINT,
    cam03_frame_id BIGINT,
    cam03_jpeg STRING,
    cam03_person_count INT,
    cam03_inference_ms DOUBLE,
    skew_ms BIGINT
) WITH (
    'connector' = 'kafka',
    'topic' = 'camera-demo-01-03-pairs',
    'properties.bootstrap.servers' = 'kafka:29092',
    'format' = 'json'
);

-- A 50 ms shift centers each 100 ms window on a 10 fps sampling tick.
INSERT INTO camera_pairs
SELECT site_id, session_id, window_start, MAX(source_type), MAX(detector),
    MAX(CASE WHEN camera_id = 'CAM01' THEN capture_ms END),
    MAX(CASE WHEN camera_id = 'CAM01' THEN frame_id END),
    MAX(CASE WHEN camera_id = 'CAM01' THEN jpeg_base64 END),
    MAX(CASE WHEN camera_id = 'CAM01' THEN CARDINALITY(detections) END),
    MAX(CASE WHEN camera_id = 'CAM01' THEN inference_ms END),
    MAX(CASE WHEN camera_id = 'CAM03' THEN capture_ms END),
    MAX(CASE WHEN camera_id = 'CAM03' THEN frame_id END),
    MAX(CASE WHEN camera_id = 'CAM03' THEN jpeg_base64 END),
    MAX(CASE WHEN camera_id = 'CAM03' THEN CARDINALITY(detections) END),
    MAX(CASE WHEN camera_id = 'CAM03' THEN inference_ms END),
    ABS(MAX(CASE WHEN camera_id = 'CAM01' THEN capture_ms END)
      - MAX(CASE WHEN camera_id = 'CAM03' THEN capture_ms END))
FROM TABLE(TUMBLE(TABLE camera_frames, DESCRIPTOR(capture_time),
    INTERVAL '0.100' SECOND, INTERVAL '0.050' SECOND))
WHERE jpeg_base64 IS NOT NULL AND detections IS NOT NULL AND detector IS NOT NULL
    AND camera_id IN ('CAM01', 'CAM03')
GROUP BY site_id, session_id, window_start, window_end;
