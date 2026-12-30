"""Build a standalone blind player. No labels or predictions are embedded."""
import argparse
import base64
import json
from pathlib import Path

import cv2
import numpy as np
import yaml

from evaluation.manual_forecast import CAMS, SOURCE, grid
from evaluation.human_review import ROOT
from spatial.overlap import PlazaMap, inside
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS


def review_outline(world, owner, cam):
    """Reproject the assigned floor cells at the player's native resolution."""
    camera = world.cameras[cam]
    width, height = camera.size
    y, x = np.indices((height, width))
    pixels = np.column_stack((x.ravel(), y.ravel()))
    local = inside(pixels, world.polygons[cam])
    mask = np.zeros(len(pixels), dtype=np.uint8)
    mask[local] = owner.select(cam, camera.to_ground(pixels[local]))
    mask = mask.reshape(height, width)
    # Keep the inner edge of every component, including narrow islands and holes.
    kernel = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    interior = cv2.erode(mask, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
    return (mask - interior) * 255


def settings_for_review():
    geometry = yaml.safe_load((ROOT / "configs/geometry.yaml").read_text(encoding="utf8"))
    world = PlazaMap()
    priority = json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())["priority"]
    owner = Ownership(world, priority)
    zones = {z["camera_id"]: z["zone_id"] for z in geometry["zones"]}
    cfg = yaml.safe_load(SOURCE.read_text(encoding="utf8"))
    settings = {}
    for row in cfg["cameras"]:
        cam = row["camera_id"]
        if zones[cam] != row["zone_id"]:
            raise ValueError(f"Unexpected review zone for {cam}")
        line, = [x for x in geometry["lines"] if x["camera_id"] == cam and x["line_type"] == "flow"]
        cells = np.count_nonzero(owner.grid == CAMERAS.index(cam) + 1)
        outline = review_outline(world, owner, cam)
        ok, png = cv2.imencode(".png", outline)
        if not ok or not outline.any():
            raise ValueError(f"Missing review outline for {cam}")
        settings[cam] = dict(video=Path(row["file"]).name, zone=row["zone_id"],
            area=round(cells * world.step**2, 4), line=line,
            mask=base64.b64encode(png).decode("ascii"),
            windows=list(grid([cam])))
    if sorted(settings) != list(CAMS):
        raise ValueError("Missing camera")
    return settings


def build(out):
    settings = settings_for_review()
    template = Path(__file__).with_name("review_video.html").read_text(encoding="utf8")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf8") as f:
        f.write(template.replace("/*SETTINGS*/null", json.dumps(settings).replace("</", "<\\/")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    build(parser.parse_args().out)
