"""Flow-field hatching: short strokes that follow the shapes in the picture (along the
edges and tone contours, like an engraving), more of them where it is dark. The strokes
are chained into one line by going to the nearest free stroke end each time."""
import math

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates, sobel

from engine.types import PathJumps, Points
from engine.line_styles import chain_polylines, long_joins
from engine.style_registry import LineStyle, StyleInputs, register

STROKE_SHARE = 5        # one stroke per this many stipples
STROKE_LEN = 7.0        # stroke length in dot spacings
STEPS = 14              # points per half stroke
DEFAULT_ANGLE = math.radians(35)   # hatching angle where the picture has no direction


def direction_field(dens: np.ndarray, spacing: float) -> tuple[np.ndarray, np.ndarray]:
    """Unit vectors (H x W x 2) along the tone contours: the structure tensor of the
    smoothed density, rotated 90 degrees. Where the picture is flat the field fades to a
    fixed hatching angle."""
    g = gaussian_filter(dens.astype(np.float32), max(1.0, spacing / 2))
    gx, gy = sobel(g, 1), sobel(g, 0)
    s = max(2.0, 2 * spacing)
    jxx, jyy, jxy = (gaussian_filter(a, s) for a in (gx * gx, gy * gy, gx * gy))
    theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + math.pi / 2      # along the contours
    strength = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2)
    w = np.clip(strength / max(float(np.percentile(strength, 90)), 1e-12), 0, 1)
    vx = w * np.cos(2 * theta) + (1 - w) * math.cos(2 * DEFAULT_ANGLE)
    vy = w * np.sin(2 * theta) + (1 - w) * math.sin(2 * DEFAULT_ANGLE)
    ang = 0.5 * np.arctan2(vy, vx)                                    # blend as doubled angles
    return np.cos(ang), np.sin(ang)


def trace(seeds: Points, fx: np.ndarray, fy: np.ndarray, dens: np.ndarray, step: float,
          steps: int, sign: float) -> tuple[np.ndarray, np.ndarray]:
    """Follow the field from every seed at once (one direction). Returns (S, steps+1, 2)
    and how many points of each stroke are inside dark picture."""
    H, W = dens.shape
    P = np.empty((len(seeds), steps + 1, 2))
    P[:, 0] = seeds
    alive = np.ones(len(seeds), bool)
    n_ok = np.ones(len(seeds), int)
    prev = None
    for k in range(steps):
        p = P[:, k]
        c = [p[:, 1] - 0.5, p[:, 0] - 0.5]
        v = np.c_[map_coordinates(fx, c, order=1, mode='nearest'),
                  map_coordinates(fy, c, order=1, mode='nearest')] * sign
        if prev is not None:                      # a line field: keep going the same way
            v *= np.where((v * prev).sum(1) < 0, -1.0, 1.0)[:, None]
        prev = v
        q = p + v * step
        inside = (q[:, 0] >= 0) & (q[:, 0] < W) & (q[:, 1] >= 0) & (q[:, 1] < H)
        dark = map_coordinates(dens, [q[:, 1] - 0.5, q[:, 0] - 0.5], order=1, mode='constant') > 0
        alive &= inside & dark
        P[:, k + 1] = np.where(alive[:, None], q, P[:, k])
        n_ok += alive
    return P, n_ok


def make(inp: StyleInputs) -> PathJumps:
    H, W = inp.shape
    spacing = math.sqrt(W * H / inp.n)
    seeds = inp.stipple(max(30, inp.n // STROKE_SHARE))
    fx, fy = direction_field(inp.dens, spacing)
    step = STROKE_LEN * spacing / (2 * STEPS)
    fwd, nf = trace(seeds, fx, fy, inp.dens, step, STEPS, 1.0)
    inp.check_cancel()
    back, nb = trace(seeds, fx, fy, inp.dens, step, STEPS, -1.0)
    polys = []
    for i in range(len(seeds)):
        a = np.concatenate([back[i, :nb[i]][::-1], fwd[i, 1:nf[i]]])
        if len(a) >= 2 and np.linalg.norm(a[-1] - a[0]) > spacing:
            polys.append((a, False))
    if not polys:
        raise ValueError('No strokes found. Try more detail or a darker picture.')
    path, joins = chain_polylines(polys, with_joins=True)
    # a join over more than 3 dot spacings crosses paper that should stay white: a jump
    return path, long_joins(path, joins, spacing, 3.0)


register(LineStyle('flowfield', 'Flow-field hatching (engraving)', 'pattern', make,
                   'Short strokes along the shapes of the picture, more where it is dark.',
                   order=23))
