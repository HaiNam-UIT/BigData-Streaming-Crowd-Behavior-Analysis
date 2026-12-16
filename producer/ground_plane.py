"""Project WILDTRACK detections and restrict inference to the ground region."""

import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


GROUND_FILE = Path(__file__).resolve().parents[1] / "configs" / "wildtrack_ground.json"
PERSON_HEIGHT_M = 2.2

# EPFL WILDTRACK CVLab1 and CVLab3, from intrinsic_original and extrinsic.
# https://www.epfl.ch/labs/cvlab/data/data-wildtrack/
CALIBRATION_SIZE = (1920, 1080)
CALIBRATIONS = {
    "CAM01": (
        (1743.4478759765625, 1735.1566162109375, 934.5202026367188, 444.3987731933594),
        (-0.43248599767684937, 0.6106230020523071, 0.008233999833464622,
         0.0018599999602884054, -0.6923710107803345),
        (1.759099006652832, 0.46710100769996643, -0.331699013710022),
        (-525.8941650390625, 45.40763473510742, 986.7235107421875),
    ),
    "CAM03": (
        (1738.7144775390625, 1752.8876953125, 906.56689453125, 462.0346374511719),
        (-0.2952420115470886, -0.9262599945068359, 0.015855999663472176,
         -0.0010989999864250422, 4.333065986633301),
        (0.5511789917945862, 2.229501962661743, -1.7721869945526123),
        (55.07157897949219, -213.2444610595703, 1992.845703125),
    ),
}


@dataclass
class GroundRegion:
    lower_m: np.ndarray
    upper_m: np.ndarray

    @classmethod
    def wildtrack(cls) -> "GroundRegion":
        bounds = json.loads(GROUND_FILE.read_text())
        return cls(*np.array([bounds["x_m"], bounds["y_m"]], dtype=float).T)

    def contains(self, points: np.ndarray) -> np.ndarray:
        return ((self.lower_m <= points) & (points <= self.upper_m)).all(axis=1)


@dataclass
class InferenceRegion:
    x: int
    y: int
    mask: np.ndarray
    outline: tuple[np.ndarray, ...]

    def crop(self, image: np.ndarray) -> np.ndarray:
        height, width = self.mask.shape
        crop = image[self.y:self.y + height, self.x:self.x + width]
        return np.where(self.mask[:, :, None], crop, np.uint8(114))

    def draw_outline(self, image: np.ndarray) -> np.ndarray:
        annotated = image.copy()
        cv2.drawContours(annotated, self.outline, -1, (20, 20, 20), 4, cv2.LINE_AA)
        cv2.drawContours(annotated, self.outline, -1, (0, 218, 255), 2, cv2.LINE_AA)
        return annotated


@dataclass
class GroundPlaneProjector:
    camera_matrix: np.ndarray
    distortion: np.ndarray
    image_to_ground: np.ndarray
    camera_position_m: np.ndarray

    @classmethod
    def for_camera(cls, camera_id: str) -> "GroundPlaneProjector":
        (fx, fy, cx, cy), distortion, rotation_vector, translation_cm = CALIBRATIONS[camera_id]
        camera_matrix = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1]])
        rotation, _ = cv2.Rodrigues(np.array(rotation_vector))
        # At world Z = 0, the normalized projection is [r1 r2 t] · [X Y 1].
        translation_m = np.array(translation_cm) / 100
        ground_to_image = np.column_stack((rotation[:, :2], translation_m))
        return cls(
            camera_matrix, np.array(distortion), np.linalg.inv(ground_to_image),
            -rotation.T @ translation_m,
        )

    def project_pixels(self, pixels: np.ndarray, width: int, height: int) -> np.ndarray:
        if len(pixels) == 0:
            return np.empty((0, 2))
        camera_matrix = self.camera_matrix.copy()
        camera_matrix[0] *= width / CALIBRATION_SIZE[0]
        camera_matrix[1] *= height / CALIBRATION_SIZE[1]
        rays = cv2.undistortPoints(pixels.reshape(-1, 1, 2), camera_matrix, self.distortion)
        normalized = np.column_stack((rays.reshape(-1, 2), np.ones(len(rays))))
        intersections = normalized @ self.image_to_ground.T
        # Positive homogeneous depth places the intersection in front of the camera.
        visible = np.isfinite(intersections).all(axis=1) & (intersections[:, 2] > 1e-9)
        ground_xy = np.full((len(pixels), 2), np.nan)
        valid = intersections[visible]
        ground_xy[visible] = valid[:, :2] / valid[:, 2:3]
        return ground_xy

    def project_boxes(
        self, boxes: np.ndarray, width: int, height: int
    ) -> np.ndarray:
        footpoints = np.column_stack(((boxes[:, 0] + boxes[:, 2]) / 2, boxes[:, 3]))
        return self.project_pixels(footpoints, width, height)

    def inference_region(self, area: GroundRegion, width: int, height: int) -> InferenceRegion:
        y, x = np.mgrid[:height, :width]
        pixels = np.column_stack((x.ravel(), y.ravel())).astype(float)
        ground_xy = self.project_pixels(pixels, width, height)
        ground_mask = area.contains(ground_xy).reshape(height, width).astype(np.uint8)
        outline, _ = cv2.findContours(ground_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        # Keep pixels that look through the volume above the outlined floor,
        # so the model can still see a person whose feet are near an edge.
        to_head_height = (self.camera_position_m[:2] - ground_xy) * (
            PERSON_HEIGHT_M / self.camera_position_m[2]
        )
        moving = np.abs(to_head_height) > 1e-9
        start = np.full_like(ground_xy, -np.inf)
        end = np.full_like(ground_xy, np.inf)
        np.divide(area.lower_m - ground_xy, to_head_height, out=start, where=moving)
        np.divide(area.upper_m - ground_xy, to_head_height, out=end, where=moving)
        enter = np.maximum(np.minimum(start, end).max(axis=1), 0)
        leave = np.minimum(np.maximum(start, end).min(axis=1), 1)
        inside_axis = (area.lower_m <= ground_xy) & (ground_xy <= area.upper_m)
        mask = ((enter <= leave) & (moving | inside_axis).all(axis=1)).reshape(height, width)
        x0, y0, crop_width, crop_height = cv2.boundingRect(mask.astype(np.uint8))
        if not outline or not crop_width or not crop_height:
            raise ValueError("The WILDTRACK ground region does not intersect the camera frame")
        return InferenceRegion(x0, y0, mask[y0:y0 + crop_height, x0:x0 + crop_width], outline)
