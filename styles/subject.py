"""Styles that make the subject stand out, both one continuous line:

Silhouette + fill: a clean outline round the subject (the part of the picture that is not
white paper), with stippled dots only inside it. Best after a cut-out, which turns the
background white; without one it falls back to the picture's main edges.

Strong outline + fill: like Outline + fill, but the edges are found at two sizes (the fine
features of a face as well as its outline) and drawn with points closer together, so the
outline reads more boldly against fewer fill dots.

Both add the outline as closely spaced points to the dots, so the TSP route runs along it
(see outline_fill.py for why)."""
import math

import numpy as np

from engine.types import PathJumps, Points, Polyline
from engine.opencv_support import require_cv2
from engine.style_registry import LineStyle, StyleInputs, register
from styles.outline_fill import EDGE_STEP, edge_polys, resample_polys

SILHOUETTE_FILL = 0.85     # share of the dots for the fill inside the outline
MIN_PART = 0.01            # parts of the subject smaller than this share of the picture are left out
STRONG_FILL = 0.55         # Strong outline: share of dots for the fill (the rest of the ink is edges)
STRONG_STEP = 0.25         # Strong outline: points along an edge, this many dot spacings apart


def silhouette_polys(dens: np.ndarray, spacing: float) -> list[Polyline]:
    """The outline of the subject: closed polylines round the parts of the picture that get
    dots, smoothed to the dot spacing. [] when the subject fills the whole picture."""
    cv2 = require_cv2('Silhouette + fill')
    H, W = dens.shape
    soft = cv2.GaussianBlur((dens > 0.02).astype(np.float32), (0, 0), max(1.0, spacing / 2))
    mask = (soft > 0.5).astype(np.uint8)
    found, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    polys = []
    for c in found:
        area = abs(cv2.contourArea(c))
        if area < MIN_PART * W * H:
            continue
        if area > 0.97 * W * H:       # no background: the outline would be the picture's edge
            return []
        a = cv2.approxPolyDP(c, max(0.6, spacing / 6), True).reshape(-1, 2).astype(float) + 0.5
        if len(a) >= 3:
            polys.append((a, True))
    return polys


def _clip(pts: Points, W: float, H: float) -> Points:
    return np.clip(pts, 0, [W - 1e-6, H - 1e-6])


def make_silhouette(inp: StyleInputs) -> PathJumps:
    H, W = inp.shape
    spacing = math.sqrt(W * H / max(inp.n, 1))
    polys = silhouette_polys(inp.dens, spacing)
    if not polys:                     # no white background: the main edges instead
        polys = edge_polys(inp.gray_px(), spacing)
    dots = inp.stipple(max(100, int(inp.n * SILHOUETTE_FILL)))
    inp.check_cancel()
    pts = np.r_[dots, _clip(resample_polys(polys, EDGE_STEP * spacing), W, H)]
    path = pts[inp.tsp(pts, style='flowing')]
    return path, inp.jump_mask(path)


def make_strong(inp: StyleInputs) -> PathJumps:
    H, W = inp.shape
    spacing = math.sqrt(W * H / max(inp.n, 1))
    dots = inp.stipple(max(100, int(inp.n * STRONG_FILL)))
    inp.check_cancel()
    gray = inp.gray_px()
    polys = edge_polys(gray, spacing) + edge_polys(gray, spacing * 0.5)   # outline and features
    pts = np.r_[dots, _clip(resample_polys(polys, STRONG_STEP * spacing), W, H)]
    path = pts[inp.tsp(pts, style='flowing')]
    return path, inp.jump_mask(path)


register(LineStyle('silhouette_fill', 'Silhouette + fill (subject outlined)', 'tsp', make_silhouette,
                   'A clean outline round the subject, dots only inside it. Best after a cut-out.',
                   order=26))
register(LineStyle('strong_outline', 'Strong outline + fill (bold edges)', 'tsp', make_strong,
                   'Bolder lines along the outline and the features, fewer dots for the shading.',
                   order=27))
