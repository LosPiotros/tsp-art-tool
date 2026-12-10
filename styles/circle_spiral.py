"""Spiral of circles: one big spiral from the centre with a small circle drawn every step
along it. The circles grow where the picture is dark and shrink to nothing where it is
white, like a halftone printed along a spiral."""
import math

import numpy as np

from engine.types import PathJumps, Points
from engine import line_styles
from engine.style_registry import LineStyle, StyleInputs, register
from styles._trochoid import loops_along


def spiral_base(W: float, H: float, spacing: float) -> Points:
    """Archimedean spiral r = spacing * theta / 2pi from the centre to the largest circle in
    the picture, sampled about spacing/10 apart along the curve."""
    cx, cy, R = W / 2, H / 2, min(W, H) / 2 - spacing / 2
    turns = max(R / spacing, 1.0)
    n = int(math.pi * spacing * turns ** 2 / (spacing / 10)) + 2
    theta = 2 * math.pi * turns * np.sqrt(np.linspace(0, 1, n))
    r = spacing * theta / (2 * math.pi)
    return np.c_[cx + r * np.cos(theta), cy + r * np.sin(theta)]


def make(inp: StyleInputs) -> PathJumps:
    H, W = inp.shape
    spacing = line_styles.LINE_SPACING * math.sqrt(W * H / inp.n)
    dark = line_styles.line_darkness(inp.dens, spacing)
    dark = dark / max(float(dark.max()), 1e-9)
    path = loops_along(spiral_base(W, H, spacing), dark,
                       radius=lambda d: np.where(d > line_styles.WHITE,
                                                 0.8 * spacing * np.clip(d * 1.3, 0, 1), 0.0),
                       wavelength=lambda d: np.full_like(d, 0.7 * spacing),
                       step=spacing / 12)
    return path, None


register(LineStyle('circle_spiral', 'Spiral of circles', 'pattern', make,
                   'A spiral with a circle at every step, bigger where it is dark.', order=21))
