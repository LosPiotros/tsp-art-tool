"""Harmonograph: one endless pendulum curve (two swings at slightly different speeds that slowly
die down) that covers the picture, zig-zagging where the picture is dark - the same tone
trick as the spiral, on a curve that crosses itself like a real harmonograph drawing."""
import math

import numpy as np

from engine.types import Points
from engine import line_styles
from engine.style_registry import LineStyle, register
from styles.builtin import pattern_maker

F1, F2 = 2.0, 3.0          # the two swings (a 2:3 figure) ...
PRECESS = 6.0              # ... detuned so the figure turns over this many times while it shrinks
ROTATE = 2.5               # the paper turns this many times under the pendulums (rotary harmonograph)
PHASE = math.pi / 3
END_SIZE = 0.06            # the swing dies down to this share of its start size
COVER = 1.1                # line length = COVER x (picture area / row spacing): crossing lines need more


def curve(W: float, H: float, length: float, step: float) -> Points:
    """The harmonograph curve inside W x H, about `length` px long, sampled every `step` px.
    The swing shrinks like sqrt(time left), so every ring of the figure gets the same line
    length per area (no dark knot in the middle)."""
    cx, cy = W / 2, H / 2
    R = (min(W, H) / 2 - step) / math.sqrt(2)          # the turned figure reaches sqrt(2) x R

    def points(T: float, n: int) -> Points:
        t = np.linspace(0, T, n)
        a = np.sqrt(1 - (1 - END_SIZE ** 2) * t / T)
        f2 = F2 + PRECESS * 2 * math.pi / T / 2
        x, y = np.sin(F1 * t + PHASE), np.sin(f2 * t)
        rot = ROTATE * 2 * math.pi * t / T
        c, s = np.cos(rot), np.sin(rot)
        return np.c_[cx + R * a * (c * x - s * y), cy + R * a * (s * x + c * y)]

    T = 200.0
    for _ in range(3):                                 # length grows with T (shape stays)
        P = points(T, 40000)
        L = float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())
        T *= length / max(L, 1e-9)
    n = int(min(4e6, max(1000, 8 * length / step)))
    P = points(T, n)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    dist = np.r_[0.0, np.cumsum(seg)]
    s = np.arange(0, dist[-1], step)                   # even steps along the curve
    return np.c_[np.interp(s, dist, P[:, 0]), np.interp(s, dist, P[:, 1])]


def harmonograph_path(dens: np.ndarray, n: int) -> Points:
    H, W = dens.shape
    spacing = line_styles.LINE_SPACING * math.sqrt(W * H / max(n, 1))
    dark = line_styles.line_darkness(dens, spacing)
    base = curve(W, H, COVER * W * H / spacing, spacing / 20)
    tang = np.gradient(base, axis=0)
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-12)
    normals = np.c_[-tang[:, 1], tang[:, 0]]
    out = line_styles.zigzag_along(base, normals, dark, spacing)
    return np.clip(out, 0, [W, H])


register(LineStyle('harmonograph', 'Harmonograph (pendulum curve)', 'pattern',
                   pattern_maker(lambda inp: harmonograph_path(inp.dens, inp.n)),
                   'One slowly turning pendulum curve, zig-zagging where it is dark.', order=24))
