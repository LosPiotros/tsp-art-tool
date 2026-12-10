"""Helper for styles that draw loops while travelling along a base line."""
from typing import Callable, Optional

import numpy as np

from engine.types import JumpMask, Points
from engine.line_styles import sample_darkness


def resample_line(base: Points, step: float) -> tuple[Points, np.ndarray]:
    """Points along the polyline `base` about `step` apart (keeps the first and last point).
    Returns (points, index of the base segment each point lies on)."""
    seg = np.linalg.norm(np.diff(base, axis=0), axis=1)
    dist = np.r_[0.0, np.cumsum(seg)]
    total = float(dist[-1])
    if total <= 0:
        return base[:1].copy(), np.zeros(1, int)
    at = np.r_[np.arange(0.0, total, step), total]
    i = np.clip(np.searchsorted(dist, at, side='right') - 1, 0, len(seg) - 1)
    f = (at - dist[i]) / np.maximum(seg[i], 1e-12)
    return base[i] + (base[i + 1] - base[i]) * f[:, None], i


def loops_along(base: Points, dark: np.ndarray, radius: float, wavelength: float, step: float,
                seed: int = 1, wobble: float = 0.0) -> Points:
    """A line that circles round a point moving along `base`: p = base + r (cos a, sin a).
    radius(d) and wavelength(d) map darkness 0..1 (sampled from the `dark` map) to the loop
    radius and the base distance per full turn. wobble > 0 varies the radius randomly
    (hand-drawn look). Returns the points."""
    P, _ = resample_line(base, step)
    d = sample_darkness(dark, P)
    r = radius(d)
    if wobble:
        rng = np.random.default_rng(seed)
        noise = np.convolve(rng.normal(0, 1, len(P)), np.ones(9) / 9, mode='same')
        r = r * np.clip(1 + wobble * noise * 3, 0.3, 1.7)
    phase = np.r_[0.0, np.cumsum(2 * np.pi * step / np.maximum(wavelength(d[:-1]), 1e-6))]
    out = P + r[:, None] * np.c_[np.cos(phase), np.sin(phase)]
    out[0], out[-1] = P[0], P[-1]                    # start and end on the base line
    return out


def along_runs(base: Points, jumps: Optional[JumpMask],
               make_run: Callable[[Points], Points]) -> tuple[Points, JumpMask]:
    """Apply make_run(polyline) -> points to each run of `base` between long jumps, and
    join the runs. Returns (points, jumps) where the joins are the jumps."""
    cuts = np.flatnonzero(jumps) + 1
    pieces, flags = [], []
    for k, run in enumerate(np.split(base, cuts)):
        pts = make_run(run) if len(run) >= 2 else run
        if k:
            flags.append(True)                  # the move from the last run into this one
        flags.extend([False] * (len(pts) - 1))
        pieces.append(pts)
    return np.concatenate(pieces), np.array(flags, bool)
