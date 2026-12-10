"""line_styles.py - single-line drawing styles that do not need a TSP path.

Every function takes the dot density map from tsp_core.density (H x W, 0..1, darker = more)
and returns one continuous line as an (N, 2) array of pixel points of that map.

- spiral_path: one Archimedean spiral from the centre, zig-zagging where the picture is dark.
- squiggle_path: back-and-forth rows joined at the ends, zig-zagging where it is dark.
- circles_path: small loops round each dot of a TSP path; loop size follows the dot spacing
  (capped, so the sparse dots of light areas do not get big dark loops).
- cells_path: the same with the dot's Voronoi cell (shrunk) instead of a circle: stained glass.
- hilbert_path: a Hilbert curve on a quadtree that splits finer where the picture is dark.
- contour_path: edges of the picture plus tone contour lines, chained nearest-first.

The zig-zag: each half wave is one straight move, so the line stays short in G-code lines.
Its height grows with the darkness up to half the row spacing (rows just touch), and the
wavelength shrinks so the line gets 1 + MAX_EXTRA times longer in the darkest areas.
"Smooth curves" in the Drawing tab turns the zig-zag into a wave.

Building blocks for style plugins (styles/*.py) are public too: line_darkness,
sample_darkness, zigzag_along, loops_around, chain_polylines, long_joins, skip_white.
Names that start with an underscore are internal to this module.
"""
import math
from typing import Sequence, Union

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial import QhullError, Voronoi, cKDTree

from engine.types import JumpMask, Loops, PathJumps, Points, Polyline
from engine.opencv_support import require_cv2

MAX_EXTRA = 5.0            # the darkest areas get a line this many times longer (plus 1)
MIN_WAVE = 0.3             # shortest wavelength, as a fraction of the row spacing
WHITE = 0.02               # below this darkness the line runs straight
LOOP_SIZE = 0.45           # loop radius as a fraction of the distance to the nearest dot
LINE_SPACING = 1.6         # spiral / squiggle: row spacing = this x the spacing of the same number
                           # of dots spread over the whole picture
CIRCLE_SHARE = 4           # circles / cells: one loop per this many stipples


def line_darkness(dens: np.ndarray, spacing: float) -> np.ndarray:
    """Target line darkness 0..1 from a dot density map. Line length per area grows with the
    square root of the dot density, so take the square root; blurred over half a row."""
    d = np.sqrt(np.clip(dens, 0, None) / max(float(dens.max()), 1e-12))
    return gaussian_filter(d.astype(np.float32), sigma=max(0.5, spacing / 2))


def sample_darkness(dark: np.ndarray, pts: Points) -> np.ndarray:
    """Darkness at pixel points (x, y), bilinear, 0 outside the map."""
    return map_coordinates(dark, [pts[:, 1] - 0.5, pts[:, 0] - 0.5], order=1, mode='constant')


def zigzag_along(base: Points, normals: np.ndarray, dark: np.ndarray, spacing: float) -> Points:
    """Zig-zag along a densely sampled base line. base: (N, 2) pixel points about spacing/20
    apart; normals: unit vectors across the line. Returns the zig-zag points."""
    seg = np.linalg.norm(np.diff(base, axis=0), axis=1)
    dist = np.r_[0.0, np.cumsum(seg)]
    d = sample_darkness(dark, base)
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


def spiral_path(dens: np.ndarray, spacing: float) -> Points:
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
    return zigzag_along(base, normals, dark, spacing)


def squiggle_path(dens: np.ndarray, spacing: float) -> Points:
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
        pieces.append(zigzag_along(base, normals, dark, H / rows))
    return np.concatenate(pieces)


def loops_around(P: Points, shapes: list[np.ndarray]) -> Loops:
    """Join closed shapes (one per dot of the TSP path P, as arrays of corner points round the
    dot) into one line: each loop starts and ends at its corner nearest the previous point.
    Returns (line points, index in the line where each loop starts)."""
    out, starts = [P[0]], []
    for shape in shapes:
        starts.append(len(out) - 1)
        k = int(np.argmin(np.linalg.norm(shape - out[-1], axis=1)))
        ring = np.roll(shape, -k, axis=0)
        out.extend(ring)
        out.append(ring[0])
    return np.array(out[1:]), np.array(starts)


def circles_path(path_dots: Points, loop_size: float = LOOP_SIZE) -> Loops:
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
    shapes = []
    for c, r in zip(P, radius):
        k = min(16, max(8, int(2 * math.pi * r / 5)))         # a corner every ~5 px
        a = np.linspace(0, 2 * math.pi, k, endpoint=False)
        shapes.append(np.c_[c[0] + r * np.cos(a), c[1] + r * np.sin(a)])
    return loops_around(P, shapes)


def cells_path(path_dots: Points, shrink: float = 0.8) -> Loops:
    """The Voronoi cell of each dot, shrunk towards the dot so neighbours do not share edges,
    joined in the order of the TSP path. Cells reaching into the light (or open at the edge)
    are clipped to 1.5 x the usual cell size."""
    P = np.asarray(path_dots, float)
    n = len(P)
    if n < 4:
        return circles_path(P)
    nn = cKDTree(P).query(P, 2)[0][:, 1]
    cap = 1.5 * float(np.median(nn))
    try:
        vor = Voronoi(P)
    except QhullError:
        return circles_path(P)
    shapes = []
    for i in range(n):
        region = vor.regions[vor.point_region[i]]
        c = P[i]
        if region and -1 not in region:
            poly = (vor.vertices[region] - c) * shrink
            r = np.linalg.norm(poly, axis=1)
            poly *= np.minimum(1.0, cap / np.maximum(r, 1e-9))[:, None]
        else:                                     # open cell on the outside: a small hexagon
            a = np.linspace(0, 2 * math.pi, 6, endpoint=False)
            poly = np.c_[np.cos(a), np.sin(a)] * min(cap, shrink * nn[i])
        shapes.append(poly + c)
    return loops_around(P, shapes)


def hilbert_path(dens: np.ndarray, n: int, min_cell: int = 2) -> Points:
    """Hilbert curve through the cells of a quadtree. A cell splits while it would hold
    more than about one of n dots spread by the density, so dark areas get a fine, dense
    curve and light areas a coarse one. Cells sticking out of the picture are pulled onto its
    edge."""
    H, W = dens.shape
    m = max(1, math.ceil(math.log2(max(H, W))))
    S = 2 ** m
    pad = np.zeros((S + 1, S + 1))
    pad[1:H + 1, 1:W + 1] = np.cumsum(np.cumsum(dens, 0), 1)
    pad[H + 1:, 1:] = pad[H:H + 1, 1:]
    pad[:, W + 1:] = pad[:, W:W + 1]
    per_dot = max(float(pad[-1, -1]) / max(n, 1), 1e-12)
    top = S // 16 if S >= 64 else S                # light areas: cells at most 1/16 of the side
    leaves = []
    stack = [(0, 0, S)]
    while stack:
        x, y, size = stack.pop()
        if x >= W or y >= H:
            continue
        mass = pad[y + size, x + size] - pad[y, x + size] - pad[y + size, x] + pad[y, x]
        if size > min_cell and (size > top or mass > per_dot):
            h = size // 2
            stack += [(x, y, h), (x + h, y, h), (x, y + h, h), (x + h, y + h, h)]
        else:
            leaves.append((x + size / 2, y + size / 2))
    pts = np.array(leaves)
    pts = pts[np.argsort(_hilbert_index(pts, S))]
    # cells that stick out of the picture: their centre moves onto the edge
    pts = np.minimum(pts, [W - 0.5, H - 0.5])
    keep = np.r_[True, np.any(np.diff(pts, axis=0) != 0, axis=1)]
    return pts[keep]


def _hilbert_index(pts: np.ndarray, S: int) -> np.ndarray:
    """Hilbert-curve index of each point on an S x S grid (S a power of 2)."""
    x = np.clip(pts[:, 0].astype(np.int64), 0, S - 1)
    y = np.clip(pts[:, 1].astype(np.int64), 0, S - 1)
    d = np.zeros(len(pts), np.int64)
    s = S // 2
    while s > 0:
        rx = (x & s) > 0
        ry = (y & s) > 0
        d += s * s * ((3 * rx) ^ ry)
        swap = ~ry
        flip = swap & rx
        x[flip] = s - 1 - x[flip]
        y[flip] = s - 1 - y[flip]
        x[swap], y[swap] = y[swap].copy(), x[swap].copy()
        s >>= 1
    return d


def contour_path(gray_px: np.ndarray, dens: np.ndarray, n: int, levels: int = 8,
                 with_jumps: bool = False) -> Union[Points, PathJumps]:
    """Line drawing: the picture's edges (Canny) and contour lines of the tone (like a map),
    each simplified, then chained into one line by always going to the nearest unused end.
    gray_px: the picture as a uint8 array at the size of dens. The number of tone levels in
    use follows how dark each area is, so dark areas get more lines."""
    cv2 = require_cv2('The contour style')
    H, W = dens.shape
    spacing = math.sqrt(W * H / max(n, 1))
    blur = cv2.GaussianBlur(gray_px, (0, 0), max(1.0, spacing / 6))
    curves = []
    edges = cv2.Canny(blur, 30, 90)
    found, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    curves += [(c, False) for c in found]
    smooth_d = cv2.GaussianBlur(dens.astype(np.float32), (0, 0), max(1.0, spacing / 3))
    top = max(float(smooth_d.max()), 1e-9)
    for lv in np.linspace(0, 1, levels + 2)[1:-1]:
        mask = (smooth_d >= lv * top).astype(np.uint8)
        found, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        curves += [(c, True) for c in found]
    polys = []
    for c, closed in curves:
        if cv2.arcLength(c, closed) < 3 * spacing:
            continue
        a = cv2.approxPolyDP(c, max(0.6, spacing / 8), closed).reshape(-1, 2).astype(float) + 0.5
        if len(a) >= 2:
            polys.append((a, closed))
    if not polys:
        raise ValueError('No edges or tone lines found. Try a picture with more contrast.')
    path, joins = chain_polylines(polys, with_joins=True)
    return (path, long_joins(path, joins, spacing)) if with_jumps else path


def skip_white(path: Points, dens: np.ndarray, spacing: float) -> PathJumps:
    """Drop the parts of a pattern line that run over white background (no dots there, e.g. a
    cut-out), and join what is left nearest-end first, so the pen does not trace the pattern
    round empty paper. Returns (path, jumps); the path is unchanged when nothing is white."""
    blur = gaussian_filter((dens > 0).astype(np.float32), sigma=max(1.0, spacing / 2))
    ink = sample_darkness(blur, path) > 0.02
    if ink.all() or not ink.any():
        return path, None
    cuts = np.flatnonzero(np.diff(ink.astype(np.int8))) + 1
    runs = [r for r, keep in zip(np.split(path, cuts), np.split(ink, cuts)) if keep[0] and len(r) >= 2]
    if not runs:
        return path, None
    out, joins = chain_polylines([(r, False) for r in runs], with_joins=True)
    return out, long_joins(out, joins, spacing, 3.0)


def long_joins(path: Points, joins: JumpMask, spacing: float, factor: float = 2.0) -> JumpMask:
    """Jump flags: the joins between polylines that are longer than factor x spacing."""
    return joins & (np.linalg.norm(np.diff(path, axis=0), axis=1) > factor * spacing)


def chain_polylines(polys: Sequence[Polyline], improve: bool = True,
                    with_joins: bool = False) -> Union[Points, PathJumps]:
    """One line through all polylines: from the current point go to the nearest end of an
    unused open polyline (entering from that end) or the nearest corner of an unused closed
    one (going round from there). improve=True then shortens the joins with 2-opt.
    with_joins=True also returns a bool per move: True for the moves between polylines."""
    owner, where, cand = [], [], []
    for i, (a, closed) in enumerate(polys):
        idx = range(len(a)) if closed else (0, len(a) - 1)
        for j in idx:
            owner.append(i)
            where.append(j)
            cand.append(a[j])
    owner, where = np.array(owner), np.array(where)
    tree = cKDTree(np.array(cand))
    used = np.zeros(len(polys), bool)
    seq = []                                  # (polyline, entry corner) in drawing order
    here = polys[0][0][0]
    for _ in range(len(polys)):
        k = 8
        while True:
            _, hits = tree.query(here, min(k, len(cand)))
            hits = np.atleast_1d(hits)
            free = [h for h in hits if not used[owner[h]]]
            if free or k >= len(cand):
                break
            k *= 4
        h = free[0]
        i, j = int(owner[h]), int(where[h])
        a, closed = polys[i]
        used[i] = True
        seq.append((i, j))
        here = a[j] if closed else (a[-1] if j == 0 else a[0])
    if improve:
        seq = _two_opt_chain(polys, seq)
    out, join = [], []
    for i, j in seq:
        a, closed = polys[i]
        if out:
            join.append(len(out) - 1)            # the move from the previous polyline into this one
        if closed:
            ring = np.roll(a, -j, axis=0)
            out.extend(ring)
            out.append(ring[0])
        else:
            out.extend(a if j == 0 else a[::-1])
    out = np.array(out)
    if not with_joins:
        return out
    joins = np.zeros(max(len(out) - 1, 0), bool)
    joins[join] = True
    return out, joins


def join_length(polys: Sequence[Polyline], seq: Sequence[tuple[int, int]]) -> float:
    """Total length of the moves between the polylines, in this order."""
    total, prev = 0.0, None
    for i, j in seq:
        a, closed = polys[i]
        entry = a[j]
        if prev is not None:
            total += float(np.linalg.norm(entry - prev))
        prev = a[j] if closed else (a[-1] if j == 0 else a[0])
    return total


def _two_opt_chain(polys: Sequence[Polyline], seq: list[tuple[int, int]], seconds: float = 3.0,
                   near: int = 8) -> list[tuple[int, int]]:
    """2-opt on the order of the polylines: reverse a run of them (each one then drawn the other
    way) when that makes the two joins at its ends shorter. Candidates come from the nearest
    polyline ends, so it stays fast for thousands of polylines. Closed loops keep their entry
    corner (they start and end there either way)."""
    import time
    n = len(seq)
    if n < 4:
        return seq
    deadline = time.time() + seconds
    item = [i for i, _ in seq]
    # entry / exit point of every polyline when drawn forward (flag False) or reversed (True)
    ends = {}
    for i, j in seq:
        a, closed = polys[i]
        if closed:
            ends[i] = (a[j], a[j])
        else:
            ends[i] = (a[0], a[-1])
    flip = {i: (not polys[i][1] and j != 0) for i, j in seq}

    def entry_of(i: int) -> np.ndarray:
        return ends[i][1] if flip[i] else ends[i][0]

    def exit_of(i: int) -> np.ndarray:
        return ends[i][0] if flip[i] else ends[i][1]

    keys = list(ends)
    pts = np.array([ends[i][0] for i in keys] + [ends[i][1] for i in keys])
    who = keys + keys
    tree = cKDTree(pts)
    pos = {it: p for p, it in enumerate(item)}
    d = np.linalg.norm
    improved = True
    while improved and time.time() < deadline:
        improved = False
        for p in range(1, n):
            prev_exit = exit_of(item[p - 1])
            first_in = entry_of(item[p])
            base = d(prev_exit - first_in)
            if base == 0:
                continue
            _, hits = tree.query(prev_exit, min(near, len(pts)))
            for h in np.atleast_1d(hits):
                q = pos[who[h]]
                if q <= p:
                    continue
                last_out = exit_of(item[q])
                old = base
                new = d(prev_exit - last_out)
                if q + 1 < n:
                    nxt = entry_of(item[q + 1])
                    old += d(last_out - nxt)
                    new += d(first_in - nxt)
                if new < old - 1e-9:
                    seg = item[p:q + 1][::-1]
                    item[p:q + 1] = seg
                    for k, it in enumerate(seg, p):
                        pos[it] = k
                        if not polys[it][1]:
                            flip[it] = not flip[it]
                    improved = True
                    break
            if time.time() > deadline:
                break
    entry = dict(seq)
    out = []
    for it in item:
        a, closed = polys[it]
        out.append((it, entry[it] if closed else (len(a) - 1 if flip[it] else 0)))
    return out
