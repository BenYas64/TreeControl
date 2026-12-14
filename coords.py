"""3D positions of the lights, so effects follow the shape of the tree instead of the wire.

coords.csv comes from the camera mapping (analyze_tree.py in Tree Scripts). Units are
normalized, the same as the Tree Scripts' load_coords():
  x: left (-) to right (+) as seen from the front, 0 at the trunk
  y: front (-) to back (+), 0 at the trunk
  z: 0 at the lowest light up to 1 at the top light
"""
import csv
import logging
import math
from functools import lru_cache
from pathlib import Path

COORDS_FILE = Path(__file__).parent / "coords.csv"
log = logging.getLogger("treecontrol")


@lru_cache(maxsize=None)  # read the file once, not every time an effect starts
def tree_points(n):
    """Return (points, mapped): one (x, y, z) per light, and whether they came from coords.csv.

    Falls back to an even spiral if the file is missing or doesn't cover all n lights
    (for example when testing with a different TREE_LED_COUNT), so the app still runs.
    """
    try:
        points = [None] * n
        with open(COORDS_FILE, newline="") as f:
            for row in csv.DictReader(f):
                i = int(row["index"])
                if 0 <= i < n:
                    points[i] = (float(row["x_norm"]), float(row["y_norm"]), float(row["z_norm"]))
        if None not in points:
            return tuple(points), True
        log.warning("coords.csv doesn't cover all %d lights - using a spiral instead", n)
    except (OSError, KeyError, ValueError) as e:
        log.warning("Can't read coords.csv (%s) - using a spiral instead", e)
    return spiral_points(n), False


def spiral_points(n, turns=9):
    """A cone-shaped spiral, roughly how the wire is wrapped. Same as spiralPoints() in index.html."""
    points = []
    for i in range(n):
        z = i / max(n - 1, 1)
        a = z * turns * 2 * math.pi
        r = (1 - z) * 0.25 + 0.01
        points.append((math.sin(a) * r, -math.cos(a) * r, z))
    return tuple(points)


def angle_turns(x, y):
    """Angle around the trunk in turns (0 to 1), counterclockwise seen from above."""
    return (math.atan2(y, x) / (2 * math.pi)) % 1.0
