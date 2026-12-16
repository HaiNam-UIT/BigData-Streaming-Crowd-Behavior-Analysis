from streaming.fusion import Observation, assign_tracks, merge_views, pair_observations


def make_pair(time_ms, cam01, cam03, *, skew_ms=0, session="replay"):
    return {
        "site_id": "plaza",
        "session_id": session,
        "cam01_capture_ms": time_ms,
        "cam03_capture_ms": time_ms + skew_ms,
        "skew_ms": skew_ms,
        "cam01_ground_points": None if cam01 is None else [
            {"x_m": x, "y_m": y} for x, y in cam01
        ],
        "cam03_ground_points": None if cam03 is None else [
            {"x_m": x, "y_m": y} for x, y in cam03
        ],
    }


def test_merge_views_keeps_people_seen_by_only_one_camera():
    observations = merge_views([(0, 2), (6, 4)], [(0.4, 2), (6, 8)], 0)
    assert observations == [
        Observation((0.2, 2), "Both cameras"),
        Observation((6, 4), "CAM01"),
        Observation((6, 8), "CAM03"),
    ]


def test_close_alternatives_and_large_time_skew_stay_separate():
    ambiguous = merge_views([(0, 2)], [(0.20, 2), (-0.24, 2)], 0)
    delayed = merge_views([(0, 2)], [(0.20, 2)], 75)
    assert len(ambiguous) == 3
    assert len(delayed) == 2
    assert all(point.source != "Both cameras" for point in ambiguous + delayed)


def test_map_id_persists_through_single_camera():
    bounds = {"x_m": [-3, 9], "y_m": [-9, 27]}
    merged = pair_observations(make_pair(100, [(0, 2)], [(0.4, 2), (40, 50)]), bounds)
    people, tracks, next_id = assign_tracks(merged, {}, 1, 100)
    single_view = pair_observations(make_pair(200, None, [(0.5, 2)]), bounds)
    updated_people, updates, updated_next_id = assign_tracks(single_view, tracks, next_id, 200)

    assert people == [{"track_id": 1, "x_m": 0.2, "y_m": 2.0, "source": "Both cameras"}]
    assert updated_people == [{"track_id": 1, "x_m": 0.5, "y_m": 2, "source": "CAM03"}]
    assert updates[1].last_seen_ms == 200
    assert updated_next_id == next_id == 2
    assert pair_observations(make_pair(300, [], []), bounds) == []
    assert pair_observations(make_pair(400, None, None), bounds) is None
