"""borders.py - a decorative frame round the drawing, drawn in the same single line.

border_line(box, style, near) gives the frame as points in paper mm: closed loops that start
and end at the frame point nearest `near` (the drawing's first point), so the pen goes round
the frame and then makes one short move into the drawing. No GUI.

Styles: 'plain' (one rectangle), 'double' (two, DOUBLE_GAP apart), 'wavy' (a wave that only
swings inwards, flat at the corners) and 'meander' (a square-wave Greek-key band)."""
import math
from typing import Any, Optional

import numpy as np

from engine.types import Box, Points

LABELS = {'No border': 'off', 'Plain frame': 'plain', 'Double frame': 'double',
          'Wavy frame': 'wavy', 'Meander (Greek key)': 'meander'}
MIN_INSET = 5.0          # mm: the frame never sits closer than this to the paper edge
DOUBLE_GAP = 2.0         # mm between the two lines of a double frame
WAVE_LEN, WAVE_AMP = 8.0, 2.0     # mm
MEANDER_UNIT, MEANDER_DEPTH = 6.0, 3.0
DEPTH = {'off': 0.0, 'plain': 0.0, 'double': DOUBLE_GAP, 'wavy': WAVE_AMP, 'meander': MEANDER_DEPTH}
WAVE_POINTS = 12         # points per wavelength of the wavy frame


def _check_style(style: Optional[str]) -> bool:
    """True when the frame is on; ValueError for a style that is not in DEPTH."""
    if style in (None, 'off'):
        return False
    if style not in DEPTH:
        raise ValueError(f'Unknown border style {style!r}')
    return True


def inset(margin: float) -> float:
    """Distance of the frame from the paper edge."""
    return max(float(margin), MIN_INSET)


def content_margin(style: Optional[str], margin: float, gap: float) -> float:
    """Margin the drawing keeps on each side so it stays clear of the frame."""
    if not _check_style(style):
        return float(margin)
    return inset(margin) + DEPTH[style] + float(gap)


def _corners(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    """Clockwise on paper (Y down), from the top-left corner."""
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _side(a: Any, b: Any, style: str) -> Points:
    """Points from a to b (b left out), the pattern swinging inwards (to the right of a->b)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    L = float(np.hypot(*d))
    u = d / max(L, 1e-9)
    n_in = np.array([-u[1], u[0]])              # Y down + clockwise: inwards is this way
    if style == 'wavy':
        k = max(1, round(L / WAVE_LEN))
        t = np.linspace(0, 1, WAVE_POINTS * k, endpoint=False)
        off = WAVE_AMP * (1 - np.cos(2 * math.pi * k * t)) / 2
        return a + np.outer(t * L, u) + np.outer(off, n_in)
    if style == 'meander':
        k = max(1, round(L / MEANDER_UNIT))
        w = L / k
        pts = []
        for i in range(k):
            s = a + u * (i * w)
            for along, depth in ((0, 0), (w / 3, 0), (w / 3, 1), (2 * w / 3, 1), (2 * w / 3, 0)):
                pts.append(s + u * along + n_in * depth * MEANDER_DEPTH)
        return np.array(pts)
    return a[None, :]


def loop(box: Box, style: str) -> Points:
    """One closed frame loop (first point repeated at the end)."""
    c = _corners(*box)
    pts = np.concatenate([_side(c[i], c[(i + 1) % 4], style) for i in range(4)])
    return np.r_[pts, pts[:1]]


def start_near(closed: Points, p: Any) -> Points:
    """The same closed loop, starting and ending at its point nearest p (on a side, not only
    at a corner: the nearest point of the nearest side is added)."""
    ring = closed[:-1]
    a, b = ring, np.roll(ring, -1, axis=0)
    ab = b - a
    t = np.clip(((p - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
    q = a + ab * t[:, None]
    k = int(np.argmin(np.linalg.norm(q - p, axis=1)))
    if 0 < t[k] < 1:        # on side k: the new point, then corner k+1 and on round to corner k
        ring = np.r_[q[k:k + 1], b[k:k + 1], np.roll(ring, -(k + 2), axis=0)[:len(ring) - 1]]
    else:                   # at a corner
        ring = np.roll(ring, -(k + (t[k] >= 1)), axis=0)
    return np.r_[ring, ring[:1]]


def border_line(box: Box, style: Optional[str], near: Any) -> Optional[Points]:
    """The whole frame as one line (paper mm), ending next to `near`. None for 'off';
    ValueError for an unknown style."""
    if not _check_style(style):
        return None
    if style == 'double':
        x0, y0, x1, y1 = box
        outer = start_near(loop(box, 'plain'), near)
        inner = start_near(loop((x0 + DOUBLE_GAP, y0 + DOUBLE_GAP, x1 - DOUBLE_GAP, y1 - DOUBLE_GAP),
                                'plain'), outer[-1])
        return np.r_[outer, inner]
    return start_near(loop(box, style), near)
