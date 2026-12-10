"""engine/paper.py - paper size and placement on the board, work/machine coordinates, the firmware
area check, start/end points.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
from typing import Any, Optional

import numpy as np

from engine import borders
from engine import machine
from engine.machine import MachineConfig

from engine.defaults import DEFAULTS, PAPERS, REF_AREA, REF_PEN, REF_STIPPLES
from engine.types import Box, JumpMask, Points, Settings

SUGGEST_MIN_DOTS, SUGGEST_MAX_DOTS = 3000, 150000   # suggest_stipples stays within these
SUGGEST_ROUND = 1000                                  # ... and rounds to whole thousands


# =========================================================================== paper & board
def paper_size(s: Settings) -> tuple[float, float]:
    """(width, height) of the paper in mm, turned for the orientation. Raises ValueError for a
    paper name that is not in PAPERS (or 'Custom')."""
    if s['paper'] == 'Custom':
        w, h = float(s['custom_w']), float(s['custom_h'])
    elif s['paper'] in PAPERS:
        w, h = PAPERS[s['paper']]
    else:
        raise ValueError(f'Unknown paper {s["paper"]!r}. Known: ' + ', '.join([*PAPERS, 'Custom']))
    if s['orientation'] == 'landscape':
        return max(w, h), min(w, h)
    return min(w, h), max(w, h)


def drawing_margin(s: Settings) -> float:
    """Margin round the drawing in mm: the paper margin, or more when a border frame is on."""
    return borders.content_margin(s.get('border', 'off'), s['margin'], s.get('border_gap', 5.0))


def border_box(s: Settings, rect: Box) -> Box:
    """Frame rectangle (x0, y0, x1, y1) in paper mm: round the picture's rectangle `rect` on
    the paper, the gap (plus the frame pattern's depth) away, never nearer the paper edge
    than the inset. Hugging the picture keeps the move from the frame into the drawing short."""
    pw, ph = paper_size(s)
    i = borders.inset(s['margin'])
    d = float(s['border_gap']) + borders.DEPTH.get(s['border'], 0.0)
    x0, y0, x1, y1 = rect
    return max(i, x0 - d), max(i, y0 - d), min(pw - i, x1 + d), min(ph - i, y1 + d)


def fit_params(img_w: float, img_h: float, s: Settings) -> tuple[float, float, float]:
    """(scale, x offset, y offset) that fit an image of img_w x img_h px on the paper (centred).
    Raises ValueError when the margin leaves no room."""
    pw, ph = paper_size(s)
    m = drawing_margin(s)
    aw, ah = pw - 2 * m, ph - 2 * m
    if aw <= 0 or ah <= 0:
        raise ValueError('The margin (and border) is too big for this paper.')
    sc = min(aw / img_w, ah / img_h)
    return sc, (pw - img_w * sc) / 2, (ph - img_h * sc) / 2


def paper_to_work(P: Points, s: Settings) -> Points:
    """Paper mm (origin top-left, Y down) -> G-code coordinates (same as vpype translate)."""
    pw, _ = paper_size(s)
    return P + [float(s['paper_center_x']) - pw / 2, float(s['paper_top_y'])]


def apply_profile(key: str, s: Settings) -> dict[str, Any]:
    """The settings that change when "My plotter" starts from a machine profile: its machine
    values, and where the paper goes. A polargraph gets the default placement (and orientation) back; on a flatbed
    the paper is centred on the bed, turned sideways if it only fits that way."""
    out = machine.profile_settings(key)
    m = MachineConfig.from_settings(out)
    if not m.xy:
        return {**out, 'paper_center_x': DEFAULTS['paper_center_x'], 'paper_top_y': DEFAULTS['paper_top_y'],
                'orientation': DEFAULTS['orientation']}
    s2 = {**s, **out}
    pw, ph = paper_size(s2)
    if (pw > m.bed_w or ph > m.bed_h) and ph <= m.bed_w and pw <= m.bed_h:
        out['orientation'] = 'landscape' if s2.get('orientation', 'portrait') == 'portrait' else 'portrait'
        pw, ph = ph, pw
    return {**out, **machine.centred_paper(m, (pw, ph))}


def suggest_stipples(s: Settings, aspect: float) -> int:
    """Dots for about the same look as the 30k cat on A4 with a 0.1 mm pen.
    aspect = image width / height."""
    pw, ph = paper_size(s)
    m = drawing_margin({**DEFAULTS, **s})
    aw, ah = max(pw - 2 * m, 1), max(ph - 2 * m, 1)
    w = min(aw, ah * aspect)
    area = w * (w / aspect)
    n = REF_STIPPLES * area / REF_AREA * (REF_PEN / max(float(s['pen_mm']), 0.01)) ** 2
    return int(min(SUGGEST_MAX_DOTS, max(SUGGEST_MIN_DOTS, round(n / SUGGEST_ROUND) * SUGGEST_ROUND)))


def check_area(P_work: Points, s: Settings) -> tuple[list[str], list[str]]:
    """Compare every point with the firmware's drawing area. Returns (errors, warnings).
    The settings-dict form of MachineConfig.check_area."""
    return MachineConfig.from_settings(s).check_area(P_work)


def endpoint_index(pts: Points, where: Optional[str], W: int, H: int, s: Settings) -> Optional[int]:
    """Index of the dot to fix as the start or end of the line (an ENDPOINTS key),
    or None for 'auto'. pts are in pixels of a W x H image."""
    target = _endpoint_target(pts, where, W, H, s)
    if target is None:
        return None
    return int(np.argmin(np.linalg.norm(pts - target, axis=1)))


def orient_line(path: Points, jumps: JumpMask, where_start: Optional[str], where_end: Optional[str],
                W: int, H: int, s: Settings) -> tuple[Points, JumpMask]:
    """A finished line turned round (or, when it is a closed loop, started elsewhere on it) so
    that it starts as near as possible to the chosen start, or else ends near the chosen end.
    For pattern styles, whose line shape is fixed. Returns (path, jumps)."""
    for where, at_start in ((where_start, True), (where_end, False)):
        target = _endpoint_target(path, where, W, H, s)
        if target is None:
            continue
        closed = len(path) > 3 and np.allclose(path[0], path[-1]) and not jumps.any()
        if closed:          # a loop: start (and end) at its point nearest the target
            k = int(np.argmin(np.linalg.norm(path[:-1] - target, axis=1)))
            ring = np.roll(path[:-1], -k, axis=0)
            return np.r_[ring, ring[:1]], jumps
        d0, d1 = (np.linalg.norm(path[[0, -1]] - target, axis=1))
        if (d1 < d0) == at_start:
            return path[::-1].copy(), jumps[::-1].copy()
        return path, jumps
    return path, jumps


def _endpoint_target(pts: Points, where: Optional[str], W: int, H: int, s: Settings) -> Optional[np.ndarray]:
    """The pixel point a fixed start / end should be near (an ENDPOINTS key), None for 'auto'."""
    if where in (None, 'auto'):
        return None
    lo, hi = pts.min(0), pts.max(0)
    mid = (lo + hi) / 2
    if where == 'home':
        sc, ox, oy = fit_params(W, H, s)
        pw, _ = paper_size(s)
        home_paper = (np.array(MachineConfig.from_settings(s).home_work)
                      - [float(s['paper_center_x']) - pw / 2, float(s['paper_top_y'])])
        target = (home_paper - [ox, oy]) / sc
    else:
        target = {'bottom': [mid[0], hi[1]], 'top': [mid[0], lo[1]],
                  'left': [lo[0], mid[1]], 'right': [hi[0], mid[1]]}[where]
    return np.asarray(target, float)
