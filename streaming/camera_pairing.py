"""Event-time slot and output fields for the two-camera stream."""

from datetime import datetime, timezone


CAMERAS = ("CAM01", "CAM03")
SLOT_MS = 100


def slot_end_ms(capture_ms: int) -> int:
    # Center a 100 ms window on each 10 fps tick. Flink fires at its last millisecond.
    tick = (capture_ms + SLOT_MS // 2) // SLOT_MS * SLOT_MS
    return tick + SLOT_MS // 2 - 1


def paired_frame(frames: dict[str, dict], end_ms: int) -> dict:
    first = next(iter(frames.values()))
    start_ms = end_ms - SLOT_MS + 1
    pair = {
        "site_id": first["site_id"],
        "session_id": first["session_id"],
        "slot_start": datetime.fromtimestamp(start_ms / 1000, timezone.utc)
        .isoformat(sep=" ", timespec="milliseconds").removesuffix("+00:00"),
        "slot_start_ms": start_ms,
        "source_type": first["source_type"],
        "detector": first["detector"],
    }
    for camera in CAMERAS:
        frame = frames.get(camera, {})
        detections = frame.get("detections")
        field = camera.lower()
        pair[f"{field}_capture_ms"] = frame.get("capture_ms")
        pair[f"{field}_frame_id"] = frame.get("frame_id")
        pair[f"{field}_jpeg"] = frame.get("jpeg_base64")
        pair[f"{field}_person_count"] = len(detections) if detections is not None else None
        pair[f"{field}_inference_ms"] = frame.get("inference_ms")
        pair[f"{field}_ground_points"] = frame.get("ground_points")
    cam01_ms, cam03_ms = pair["cam01_capture_ms"], pair["cam03_capture_ms"]
    pair["skew_ms"] = abs(cam01_ms - cam03_ms) if cam01_ms is not None and cam03_ms is not None else None
    return pair
