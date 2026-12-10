"""Spiral dots: every stippled dot becomes a tiny spiral (more turns and a bigger spiral where
the picture is dark), joined by the TSP route - like halftone printing done with one line.
Each spiral starts on its edge facing the previous dot and winds in to its centre."""
import math

import numpy as np
from scipy.spatial import cKDTree

from engine.types import Loops, PathJumps, Points
from engine import line_styles
from engine.style_registry import LineStyle, StyleInputs, register

SHARE = line_styles.CIRCLE_SHARE      # one spiral per this many stipples
SIZE = 0.48                           # biggest spiral radius, as a share of the nearest-dot distance
MIN_SIZE = 0.3                        # lightest dots: this share of the biggest radius
MAX_TURNS = 4.0                       # darkest dots
POINTS_PER_TURN = 20


def spiral_at(c: np.ndarray, r: float, turns: float, start_angle: float) -> Points:
    """Points of a spiral round c from radius r in to the centre."""
    n = max(4, int(POINTS_PER_TURN * turns))
    a = np.linspace(0, 2 * math.pi * turns, n)
    rad = r * (1 - a / a[-1])
    return np.c_[c[0] + rad * np.cos(start_angle + a), c[1] + rad * np.sin(start_angle + a)]


def spirals_path(dots: Points, dark: np.ndarray) -> Loops:
    """One line through spirals at the dots (TSP order), dark 0..1 per dot.
    Returns (line, index in the line where each spiral starts)."""
    if len(dots) > 1:
        nn = cKDTree(dots).query(dots, 2)[0][:, 1]
    else:
        nn = np.ones(1)
    out, starts = [], []
    for i, c in enumerate(dots):
        d = float(np.clip(dark[i], 0, 1))
        r = SIZE * nn[i] * (MIN_SIZE + (1 - MIN_SIZE) * d)
        turns = 1 + (MAX_TURNS - 1) * d
        prev = out[-1] if out else (dots[i - 1] if i else c + [1, 0])
        ang = math.atan2(prev[1] - c[1], prev[0] - c[0])
        starts.append(len(out))
        out.extend(spiral_at(c, r, turns, ang))
    return np.array(out), np.array(starts)


def make(inp: StyleInputs) -> PathJumps:
    H, W = inp.shape
    dots = inp.stipple(max(10, inp.n // SHARE))
    order = inp.tsp(dots, style='flowing')
    dots = dots[order]
    jumps = inp.jump_mask(dots)
    dark = line_styles.sample_darkness(np.sqrt(inp.dens / max(float(inp.dens.max()), 1e-12)), dots)
    path, starts = spirals_path(dots, dark)
    path = np.clip(path, 0, [W, H])
    J = np.zeros(len(path) - 1, bool)
    J[starts[1:][jumps] - 1] = True      # the move into spiral i+1 leaves the centre of spiral i
    return path, J


register(LineStyle('spiral_dots', 'Spiral dots (halftone)', 'loop', make,
                   'A tiny spiral at every 4th dot, bigger and tighter where it is dark.', order=25))
