"""Pattern art: line art that does not use the picture at all - spirograph, rose curve,
dragon curve and Koch snowflake, each one continuous line filling the drawing area.
Use them with "Blank page" (top bar) for cards and test pieces. Stipples sets how
intricate the pattern is."""
import math
from typing import Callable

import numpy as np

from engine.types import PathJumps, Points
from engine.style_registry import LineStyle, MakeFn, StyleInputs, register

FILL = 0.96          # the pattern fills this share of the picture's shorter side


def fit(P: Points, W: float, H: float) -> Points:
    """Scale and centre points to fill W x H (keeping their shape)."""
    lo, hi = P.min(0), P.max(0)
    size = np.maximum(hi - lo, 1e-9)
    k = FILL * min(W / size[0], H / size[1])
    return (P - (lo + hi) / 2) * k + [W / 2, H / 2]


def level(n: int, lo: int, hi: int, per: float = 4.0) -> int:
    """An integer complexity from the detail n (about log4 of it), within lo..hi."""
    return int(min(hi, max(lo, round(math.log(max(n, 1)) / math.log(per)) - 2)))


def spirograph(n: int) -> Points:
    """Hypotrochoid (the toy's loops): `petals` loops, closing after k turns of the ring."""
    petals = int(min(72, max(7, round(math.sqrt(n) / 8))))
    k = max(2, petals // 3)
    while math.gcd(k, petals) != 1:
        k += 1
    R, r = 1.0, k / petals
    d = 0.85 * r
    t = np.linspace(0, 2 * math.pi * k, 600 * k + 1)
    return np.c_[(R - r) * np.cos(t) + d * np.cos((R - r) / r * t),
                 (R - r) * np.sin(t) - d * np.sin((R - r) / r * t)]


def rose(n: int) -> Points:
    """Rose curve r = cos(p/q theta): many overlapping petals."""
    p = int(min(41, max(5, round(math.sqrt(n) / 12))))
    q = 7 if p % 7 else 9
    turns = q if (p * q) % 2 else 2 * q
    th = np.linspace(0, math.pi * turns, 900 * turns + 1)
    r = np.cos(p / q * th)
    return np.c_[r * np.cos(th), r * np.sin(th)]


def dragon(n: int) -> Points:
    """Heighway dragon curve, rounded corners left out (straight moves)."""
    order = level(n, 8, 16, per=2.0) + 1
    turns = []
    for _ in range(order):
        turns = turns + [1] + [-t for t in reversed(turns)]
    d = np.cumsum([0] + turns) % 4
    steps = np.array([(1, 0), (0, 1), (-1, 0), (0, -1)], float)[d]
    return np.r_[[[0.0, 0.0]], np.cumsum(steps, axis=0)]


def koch(n: int) -> Points:
    """Koch snowflake (closed)."""
    order = level(n, 2, 7)
    P = np.array([[0, 0], [1, 0], [0.5, -math.sqrt(3) / 2], [0, 0]], float)
    rot = np.array([[0.5, -math.sqrt(3) / 2], [math.sqrt(3) / 2, 0.5]])
    for _ in range(order):
        a, b = P[:-1], P[1:]
        v = (b - a) / 3
        p1, p3 = a + v, a + 2 * v
        p2 = p1 + v @ rot.T
        P = np.r_[np.stack([a, p1, p2, p3], 1).reshape(-1, 2), P[-1:]]
    return P


def _art(fn: Callable[[int], Points]) -> MakeFn:
    def make(inp: StyleInputs) -> PathJumps:
        H, W = inp.shape
        return np.clip(fit(fn(inp.n), W, H), 0, [W, H]), None
    return make


for i, (key, label, fn, text) in enumerate((
        ('art_spirograph', 'Art: spirograph (no picture)', spirograph, 'Spirograph loops.'),
        ('art_rose', 'Art: rose curve (no picture)', rose, 'Overlapping rose petals.'),
        ('art_dragon', 'Art: dragon curve (no picture)', dragon, 'A folded-paper fractal.'),
        ('art_koch', 'Art: Koch snowflake (no picture)', koch, 'A snowflake fractal.'))):
    register(LineStyle(key, label, 'pattern', _art(fn),
                       text + ' Does not use the picture; Stipples sets how intricate it is.',
                       order=60 + i))
