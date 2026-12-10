"""Scribble: a loopy, hand-drawn line. It follows a TSP route through sparse dots and circles
round it as it goes; dark areas get big, tight loops, light areas a nearly straight line."""
import math

import numpy as np

from engine.types import PathJumps, Points
from engine import line_styles
from engine.style_registry import LineStyle, StyleInputs, register
from styles._trochoid import along_runs, loops_along

DOT_SHARE = 6        # one route dot per this many stipples


def make(inp: StyleInputs) -> PathJumps:
    H, W = inp.shape
    pts = inp.stipple(max(50, inp.n // DOT_SHARE))
    base = pts[inp.tsp(pts, style='flowing')]
    spacing = math.sqrt(W * H / inp.n)
    dark = line_styles.line_darkness(inp.dens, spacing)
    dark = dark / max(float(dark.max()), 1e-9)

    def run(poly: Points) -> Points:
        return loops_along(poly, dark,
                           radius=lambda d: 1.3 * spacing * np.clip(d * 1.2, 0, 1),
                           wavelength=lambda d: spacing * (0.9 + 3.0 * (1 - d)),
                           step=spacing / 4, wobble=0.25)
    path, jumps = along_runs(base, inp.jump_mask(base), run)
    H1, W1 = H - 0.01, W - 0.01
    return np.clip(path, 0, [W1, H1]), jumps


register(LineStyle('scribble', 'Scribble (loopy, hand-drawn)', 'tsp', make,
                   'Loops round a route through the dots, bigger and tighter where it is dark.',
                   order=20))
