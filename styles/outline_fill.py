"""Outline + fill: the picture's main edges (face outline, eyes, hair) drawn as clean lines,
plus a TSP stipple fill for the tone, as one continuous line. The edges are added to the
stippled dots as closely spaced points, so the TSP route runs along each edge as it passes
(a separate edge-chaining step left short edge pieces for last, with long jumps between)."""
import math
from typing import Sequence

import numpy as np

from engine.types import PathJumps, Points, Polyline
from engine.opencv_support import require_cv2
from engine.style_registry import LineStyle, StyleInputs, register

FILL_SHARE = 0.85        # share of the dots used for the fill (the edges add the rest of the ink)
MIN_EDGE = 4.0           # edges shorter than this many dot spacings are left out
EDGE_STEP = 0.5          # points along an edge, this many dot spacings apart


def edge_polys(gray_px: np.ndarray, spacing: float) -> list[Polyline]:
    """Main edges of the picture as open polylines (pixel points)."""
    cv2 = require_cv2('Outline + fill')
    blur = cv2.GaussianBlur(gray_px, (0, 0), max(1.5, spacing / 3))
    # thresholds from the picture's own edge strength (Canny's L1 gradient), so a big, blurred
    # picture finds its edges as well as a small sharp one
    mag = np.abs(cv2.Sobel(blur, cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(blur, cv2.CV_32F, 0, 1))
    top = float(np.percentile(mag, 99.5))
    edges = cv2.Canny(blur, max(4.0, 0.25 * top), max(8.0, 0.6 * top))
    # a 1-px edge is traced as a there-and-back loop, a closed ring as an outer loop plus a
    # hole: keep outer loops only, and cut there-and-back ones at their far end
    found, hier = cv2.findContours(edges, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    polys = []
    for i, c in enumerate(found):
        if hier[0][i][3] != -1:
            continue
        pts = c.reshape(-1, 2)
        length = cv2.arcLength(c, True)
        closed = abs(cv2.contourArea(c)) > 0.75 * length
        if not closed:
            pts = pts[:int(np.argmax(np.linalg.norm(pts - pts[0], axis=1))) + 1]
            length = cv2.arcLength(pts.reshape(-1, 1, 2), False)
        if length < MIN_EDGE * spacing or len(pts) < 2:
            continue
        a = cv2.approxPolyDP(pts.reshape(-1, 1, 2), max(0.6, spacing / 6), closed)
        a = a.reshape(-1, 2).astype(float) + 0.5
        if len(a) >= 2:
            polys.append((a, closed))
    return polys


def resample_polys(polys: Sequence[Polyline], step: float) -> Points:
    """Points every `step` px along polylines ((points, closed) pairs)."""
    out = []
    for a, closed in polys:
        if closed:
            a = np.r_[a, a[:1]]
        d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(a, axis=0), axis=1))]
        s = np.arange(0, d[-1] + 1e-9, step)
        out.append(np.c_[np.interp(s, d, a[:, 0]), np.interp(s, d, a[:, 1])])
    return np.concatenate(out) if out else np.zeros((0, 2))


def make(inp: StyleInputs) -> PathJumps:
    H, W = inp.shape
    spacing = math.sqrt(W * H / max(inp.n, 1))
    dots = inp.stipple(max(100, int(inp.n * FILL_SHARE)))
    inp.check_cancel()
    edge = resample_polys(edge_polys(inp.gray_px(), spacing), EDGE_STEP * spacing)
    pts = np.r_[dots, np.clip(edge, 0, [W - 1e-6, H - 1e-6])]
    path = pts[inp.tsp(pts, style='flowing')]
    return path, inp.jump_mask(path)


register(LineStyle('outline_fill', 'Outline + fill (drawn look)', 'tsp', make,
                   'Clean lines along the main edges plus stippled tone, as one line.', order=8))
