from streaming.camera_pairing import paired_frame, slot_end_ms


def frame(camera, capture_ms, points):
    return {
        "site_id": "plaza",
        "session_id": "replay",
        "source_type": "recorded",
        "detector": "yolo11n.pt",
        "camera_id": camera,
        "frame_id": 10,
        "capture_ms": capture_ms,
        "jpeg_base64": "image",
        "detections": [{}] * len(points),
        "ground_points": points,
    }


def test_centered_slots_on_event_time_boundary():
    assert slot_end_ms(950) == slot_end_ms(1000) == slot_end_ms(1049) == 1049
    assert slot_end_ms(1050) == 1149


def test_pair_preserves_skew_and_missing_camera():
    points = [{"x_m": 2.0, "y_m": 5.0}]
    left = frame("CAM01", 1000, points)
    right = frame("CAM03", 1049, [])
    pair = paired_frame({"CAM01": left, "CAM03": right}, 1049)
    assert pair["slot_start_ms"] == 950
    assert pair["skew_ms"] == 49
    assert pair["cam01_person_count"] == 1
    assert pair["cam01_ground_points"] == points
    assert pair["cam03_person_count"] == 0
    assert pair["cam03_ground_points"] == []

    partial = paired_frame({"CAM01": left}, 1049)
    assert partial["skew_ms"] is None
    assert partial["cam03_jpeg"] is None
    assert partial["cam03_ground_points"] is None
