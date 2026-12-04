"""line_styles.py - single-line drawing styles that do not need a TSP path.

Every function takes the dot density map from tsp_core.density (H x W, 0..1, darker = more)
and returns one continuous line as an (N, 2) array of pixel points of that map.

- spiral_path: one Archimedean spiral from the centre, zig-zagging where the picture is dark.
- squiggle_path: back-and-forth rows joined at the ends, zig-zagging where it is dark.
- circles_path: small loops round each dot of a TSP path; loop size follows the dot spacing
  (capped, so the sparse dots of light areas do not get big dark loops).

The zig-zag: each half wave is one straight move, so the line stays short in G-code lines.
Its height grows with the darkness up to half the row spacing (rows just touch), and the
wavelength shrinks so the line gets 1 + MAX_EXTRA times longer in the darkest areas.
"Smooth curves" in the Drawing tab turns the zig-zag into a wave.
"""
import math

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial import cKDTree

MAX_EXTRA = 5.0            # the darkest areas get a line this many times longer (plus 1)
MIN_WAVE = 0.3             # shortest wavelength, as a fraction of the row spacing
WHITE = 0.02               # below this darkness the line runs straight
LOOP_SIZE = 0.45           # loop radius as a fraction of the distance to the nearest dot


def line_darkness(dens, spacing):
    """Target line darkness 0..1 from a dot density map. Line length per area grows with the
    square root of the dot density, so take the square root; blurred over half a row."""
    d = np.sqrt(np.clip(dens, 0, None) / max(float(dens.max()), 1e-12))
    return gaussian_filter(d.astype(np.float32), sigma=max(0.5, spacing / 2))


def _sample(dark, pts):
    """Darkness at pixel points (x, y), bilinear, 0 outside the map."""
    return map_coordinates(dark, [pts[:, 1] - 0.5, pts[:, 0] - 0.5], order=1, mode='constant')


def _zigzag(base, normals, dark, spacing):
    """Zig-zag along a densely sampled base line. base: (N, 2) pixel points about spacing/20
    apart; normals: unit vectors across the line. Returns the zig-zag points."""
    seg = np.linalg.norm(np.diff(base, axis=0), axis=1)
    dist = np.r_[0.0, np.cumsum(seg)]
    d = _sample(dark, base)
    amp = 0.5 * spacing * np.clip(d * 1.5, 0, 1)
    g = 1.0 + MAX_EXTRA * d                                   # wanted length factor
    with np.errstate(divide='ignore'):
        wave = np.where(d > WHITE, 4 * amp / np.sqrt(np.maximum(g * g - 1, 1e-12)), np.inf)
    wave = np.clip(wave, MIN_WAVE * spacing, 4 * spacing)
    wave = np.where(d > WHITE, wave, 2 * spacing)            # straight parts: a point per row
    out = [base[0]]
    side, pos, i, end = 1.0, 0.0, 0, dist[-1]
    while True:
        pos += wave[i] / 2
        if pos >= end:
            break
        i = int(np.searchsorted(dist, pos, side='right')) - 1
        f = (pos - dist[i]) / max(seg[i], 1e-12)
        p = base[i] + (base[i + 1] - base[i]) * f
        nrm = normals[i] + (normals[i + 1] - normals[i]) * f
        out.append(p + nrm * amp[i] * side if d[i] > WHITE else p)
        side = -side
    out.append(base[-1])
    return np.array(out)


def spiral_path(dens, spacing):
    """One spiral from the centre to the largest circle inside the picture."""
    H, W = dens.shape
    dark = line_darkness(dens, spacing)
    cx, cy, R = W / 2, H / 2, min(W, H) / 2 - spacing / 2
    turns = R / spacing
    step = spacing / 20
    # Archimedean spiral r = spacing * theta / 2pi, sampled about every step along the line
    n = int(math.pi * spacing * turns ** 2 / step) + 2
    s = np.linspace(0, 1, n)
    theta = 2 * math.pi * turns * np.sqrt(s)                 # even spacing along the curve
    r = spacing * theta / (2 * math.pi)
    base = np.c_[cx + r * np.cos(theta), cy + r * np.sin(theta)]
    normals = np.c_[np.cos(theta), np.sin(theta)]
    return _zigzag(base, normals, dark, spacing)


def squiggle_path(dens, spacing):
    """Rows across the picture, left to right then right to left, joined at the ends."""
    H, W = dens.shape
    dark = line_darkness(dens, spacing)
    rows = max(1, int(H / spacing))
    ys = (np.arange(rows) + 0.5) * H / rows
    x0, x1 = spacing / 2, W - spacing / 2
    nx = max(2, int((x1 - x0) / (spacing / 20)))
    pieces = []
    for k, y in enumerate(ys):
        xs = np.linspace(x0, x1, nx) if k % 2 == 0 else np.linspace(x1, x0, nx)
        base = np.c_[xs, np.full(nx, y)]
        normals = np.tile([0.0, 1.0], (nx, 1))
        pieces.append(_zigzag(base, normals, dark, H / rows))
    return np.concatenate(pieces)


def circles_path(path_dots, loop_size=LOOP_SIZE):
    """A small loop round each dot, in the order of a TSP path through the dots. Each loop
    starts and ends at the point facing the previous dot, so the line goes in, round, and on.
    Returns (line points, index in the line where each loop starts)."""
    P = np.asarray(path_dots, float)
    n = len(P)
    if n < 2:
        return P, np.arange(n)
    nn = cKDTree(P).query(P, 2)[0][:, 1]
    # big loops in light areas would darken them: no loop larger than 1.5 x the usual one
    radius = np.clip(loop_size * nn, 0.5, 1.5 * loop_size * float(np.median(nn)))
    out, starts = [P[0]], []
    for i in range(n):
        starts.append(len(out) - 1)
        c, r = P[i], radius[i]
        come = out[-1] - c if i else P[1] - c
        a0 = math.atan2(come[1], come[0]) if np.any(come) else 0.0
        k = min(16, max(8, int(2 * math.pi * r / 5)))         # a corner every ~5 px
        a = a0 + np.linspace(0, 2 * math.pi, k + 1)
        out.extend(np.c_[c[0] + r * np.cos(a), c[1] + r * np.sin(a)])
    return np.array(out[1:]), np.array(starts)
