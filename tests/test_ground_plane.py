"""Check the replay calibration against known WILDTRACK ground points."""

import pytest

pytest.importorskip("cv2")
import numpy as np

from producer.ground_plane import GroundPlaneProjector, GroundRegion


@pytest.mark.parametrize(
    ("camera", "feet_at_640"),
    [
        ("CAM01", [(30.3320, 173.6846), (339.9554, 119.7850)]),
        ("CAM03", [(318.0823, 92.0517), (387.9289, 142.9017)]),
    ],
)
@pytest.mark.parametrize("scale", [1, 3])
def test_project_same_ground_points(camera, feet_at_640, scale):
    # Reference pixels were forward-projected with the dataset's original XMLs.
    boxes = np.array([[x - 10, y - 25, x + 10, y] for x, y in feet_at_640]) * scale
    projector = GroundPlaneProjector.for_camera(camera)
    points = projector.project_boxes(boxes, 640 * scale, 360 * scale)

    np.testing.assert_allclose(points, [[0, 0], [2.5, 8]], atol=0.01)
    assert projector.project_boxes(np.empty((0, 4)), 640, 360).shape == (0, 2)


@pytest.mark.parametrize(
    ("camera", "outside_floor_x"),
    [("CAM01", 610), ("CAM03", 20)],
)
def test_shared_boundary_restricts_model_input(camera, outside_floor_x):
    area = GroundRegion.wildtrack()
    projector = GroundPlaneProjector.for_camera(camera)
    region = projector.inference_region(area, 640, 360)
    image = np.full((360, 640, 3), 200, dtype=np.uint8)
    crop = region.crop(image)
    # At this row, the point above the floor edge is in the inference crop
    # even though its ground projection falls outside the acceptance region.
    head = (319, 50)
    feet = (400, 211)
    outside_feet = (outside_floor_x, 320)
    world_points = projector.project_pixels(np.array([head, feet, outside_feet], dtype=float), 640, 360)

    assert area.contains(world_points).tolist() == [False, True, False]
    assert crop[head[1] - region.y, head[0] - region.x].tolist() == [200] * 3
    assert crop[feet[1] - region.y, feet[0] - region.x].tolist() == [200] * 3
    assert (crop == 114).any()
    assert np.count_nonzero(region.draw_outline(image) != image) > 0
