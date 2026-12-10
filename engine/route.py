"""engine/route.py - the line through the dots (TSP route, Hilbert, greedy), long-jump marks,
smoothing, plot time.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
import math
import time
from typing import Optional, Union

import numpy as np
from scipy.spatial import cKDTree

from engine.defaults import Cancelled, JUMP_FACTOR, TSP_STYLES, noop
from engine.types import CancelToken, JumpMask, Points, ProgressFn, Smooth

GAIN_EPS = 1e-9            # a move must shorten the line by more than this to count
OR_OPT_RUNS = (1, 2, 3)    # Or-opt moves runs of this many points
PROGRESS_EVERY = 1024      # look at the clock (progress, Stop) once per this many points ...
PROGRESS_SECONDS = 0.3     # ... and report at most this often
QUEUE_TRIM = 200000        # drop the processed head of the work queue past this length
NONE = -1                  # "no point" in the tour's neighbour slots


# =========================================================================== TSP
def hilbert_order(pts: Points) -> np.ndarray:
    """Indices of pts in Hilbert-curve order (the starting tour for tsp_path)."""
    q = (pts - pts.min(0)) / max(np.ptp(pts, 0).max(), 1e-9) * 65535
    x, y = q[:, 0].astype(np.int64), q[:, 1].astype(np.int64)
    d = np.zeros(len(x), np.int64)
    s = 1 << 15
    while s > 0:
        rx = (x & s) > 0
        ry = (y & s) > 0
        d += s * s * ((3 * rx) ^ ry)
        m = ~ry
        f = m & rx
        x[f] = s - 1 - x[f]
        y[f] = s - 1 - y[f]
        x[m], y[m] = y[m].copy(), x[m].copy()
        s >>= 1
    return np.argsort(d)


def _pin_ends(order: list[int], start: Optional[int], end: Optional[int]) -> list[int]:
    """Move the start point to the front and the end point to the back of a visiting order."""
    if start is not None:
        order.remove(start)
        order.insert(0, start)
    if end is not None and end != start:
        order.remove(end)
        order.append(end)
    return order


class _Tour:
    """An open tour being improved in place. order[i] is the point visited i-th and
    place[p] is where point p is in the order. Each try_* method looks for one move that
    shortens the line around point a; it makes the move and returns the points whose
    neighbourhood changed, or returns None when no such move exists.

    Neighbour lists are sorted by distance, so a scan stops at the first neighbour farther
    away than the edge it would replace (the usual neighbour-list pruning)."""

    def __init__(self, pts: Points, order: list[int], near: list[list[int]],
                 near_dist: list[list[float]], pin_start: bool, pin_end: bool, or_reach: float):
        self.X = pts[:, 0].tolist()
        self.Y = pts[:, 1].tolist()
        self.order = order
        self.place = [0] * len(order)
        for i, p in enumerate(order):
            self.place[p] = i
        self.near, self.near_dist = near, near_dist
        self.k = len(near[0])
        self.last = len(order) - 1
        self.pin_start, self.pin_end = pin_start, pin_end
        self.or_reach = or_reach

    def dist(self, p: int, q: int) -> float:
        return math.hypot(self.X[p] - self.X[q], self.Y[p] - self.Y[q])

    def reverse(self, i: int, j: int) -> None:
        """Reverse order[i..j] (inclusive)."""
        order, place = self.order, self.place
        seg = order[i:j + 1][::-1]
        order[i:j + 1] = seg
        for o, p in enumerate(seg, i):
            place[p] = o

    def improve(self, a: int) -> Optional[tuple[int, ...]]:
        """One shortening move around point a (2-opt after it, 2-opt before it, then Or-opt)."""
        i = self.place[a]
        touched = self.try_two_opt_after(a, i)
        if touched is None:
            touched = self.try_two_opt_before(a, i)
        if touched is None:
            touched = self.try_or_opt(a, i)
        return touched

    def try_two_opt_after(self, a: int, i: int) -> Optional[tuple[int, ...]]:
        """Drop (a, next) and (c, c's next), add (a, c) and (next, c's next)."""
        if i >= self.last:
            return None
        X, Y, order, place, hyp = self.X, self.Y, self.order, self.place, math.hypot
        xa, ya = X[a], Y[a]
        na = order[i + 1]
        d_next = hyp(xa - X[na], ya - Y[na])
        for c, d_ac in zip(self.near[a], self.near_dist[a]):
            if d_ac >= d_next:
                break
            j = place[c]
            if j == i + 1:
                continue
            if j < self.last:
                nc = order[j + 1]
                gain = d_next + hyp(X[c] - X[nc], Y[c] - Y[nc]) - d_ac - hyp(X[na] - X[nc], Y[na] - Y[nc])
            else:
                if self.pin_end:
                    continue
                nc = NONE
                gain = d_next - d_ac
            if gain > GAIN_EPS:
                if j > i:
                    self.reverse(i + 1, j)
                else:
                    self.reverse(j + 1, i)
                return (a, na, c) if nc == NONE else (a, na, c, nc)
        return None

    def try_two_opt_before(self, a: int, i: int) -> Optional[tuple[int, ...]]:
        """Drop (previous, a) and (c's previous, c), add (a, c) and (previous, c's previous)."""
        if i <= 0:
            return None
        X, Y, order, place, hyp = self.X, self.Y, self.order, self.place, math.hypot
        xa, ya = X[a], Y[a]
        pa = order[i - 1]
        d_prev = hyp(xa - X[pa], ya - Y[pa])
        for c, d_ac in zip(self.near[a], self.near_dist[a]):
            if d_ac >= d_prev:
                break
            j = place[c]
            if j == i - 1:
                continue
            if j > 0:
                pc = order[j - 1]
                gain = d_prev + hyp(X[c] - X[pc], Y[c] - Y[pc]) - d_ac - hyp(X[pa] - X[pc], Y[pa] - Y[pc])
            else:
                if self.pin_start:
                    continue
                pc = NONE
                gain = d_prev - d_ac
            if gain > GAIN_EPS:
                if j < i:
                    self.reverse(j, i - 1)
                else:
                    self.reverse(i, j - 1)
                return (a, pa, c) if pc == NONE else (a, pa, c, pc)
        return None

    def try_or_opt(self, a: int, i: int) -> Optional[tuple[int, ...]]:
        """Move the run of 1..3 points starting at a (possibly turned round) between a near
        neighbour c and the point after c."""
        n = self.last + 1
        for run in OR_OPT_RUNS:
            if i + run > n or (self.pin_start and i == 0) or (self.pin_end and i + run - 1 == self.last):
                return None
            best = self._best_or_move(a, i, run)
            if best is not None:
                return self._move_run(i, run, *best)
        return None

    def _best_or_move(self, a: int, i: int, run: int) -> Optional[tuple[int, bool]]:
        """The neighbour c to put the run order[i:i+run] after, and whether to turn it round:
        the move that saves the most, or None when no move saves anything."""
        X, Y, order, place, hyp = self.X, self.Y, self.order, self.place, math.hypot
        n = self.last + 1
        first, last = order[i], order[i + run - 1]
        before = order[i - 1] if i > 0 else NONE
        after = order[i + run] if i + run < n else NONE
        saved = 0.0                     # length saved by taking the run out
        if before != NONE:
            saved += hyp(X[before] - X[first], Y[before] - Y[first])
        if after != NONE:
            saved += hyp(X[last] - X[after], Y[last] - Y[after])
        if before != NONE and after != NONE:
            saved -= hyp(X[before] - X[after], Y[before] - Y[after])
        reach = self.or_reach * saved
        best_gain, best = 0.0, None
        for c, d_ac in zip(self.near[a], self.near_dist[a]):
            if d_ac >= reach:
                break
            j = place[c]
            if i <= j < i + run:
                continue
            jn = j + 1
            if i <= jn < i + run:
                jn = i + run
            e = order[jn] if jn < n else NONE
            xc, yc = X[c], Y[c]
            if e != NONE:
                ce = hyp(xc - X[e], yc - Y[e])
                cost_kept = hyp(xc - X[first], yc - Y[first]) + hyp(X[last] - X[e], Y[last] - Y[e]) - ce
                cost_turned = hyp(xc - X[last], yc - Y[last]) + hyp(X[first] - X[e], Y[first] - Y[e]) - ce
            else:
                if self.pin_end:
                    continue
                cost_kept, cost_turned = hyp(xc - X[first], yc - Y[first]), hyp(xc - X[last], yc - Y[last])
            cost, turn = (cost_kept, False) if cost_kept <= cost_turned else (cost_turned, True)
            gain = saved - cost
            if gain > GAIN_EPS and (best is None or gain > best_gain):
                best_gain, best = gain, (c, turn)
        return best

    def _move_run(self, i: int, run: int, c: int, turn: bool) -> tuple[int, ...]:
        """Take order[i:i+run] out and put it in after point c (turned round if asked)."""
        order, place = self.order, self.place
        n = self.last + 1
        first, last = order[i], order[i + run - 1]
        before = order[i - 1] if i > 0 else NONE
        after = order[i + run] if i + run < n else NONE
        seg = order[i:i + run]
        del order[i:i + run]
        jc = place[c] - run if place[c] >= i + run else place[c]
        e_old = order[jc + 1] if jc + 1 < len(order) else NONE
        order[jc + 1:jc + 1] = seg[::-1] if turn else seg
        lo, hi = min(i, jc), max(i + run, jc + run + 1)
        for o in range(lo, min(hi + 1, n)):
            place[order[o]] = o
        return tuple(p for p in (before, after, c, e_old, first, last) if p != NONE)


def tsp_path(pts: Points, progress: ProgressFn = noop, cancel: Optional[CancelToken] = None,
             start: Optional[int] = None, end: Optional[int] = None, k: int = 8,
             style: str = 'flowing') -> np.ndarray:
    """Open path through all points, as a visiting order. start/end: point indices to keep as
    the first/last point (or None). style 'flowing': greedy-edge start route (shortest line,
    smooth parallel runs); 'classic': Hilbert-curve start route (the look of earlier versions).
    Then 2-opt (both directions) and Or-opt (moving runs of 1-3 points) on each point's k
    nearest neighbours (see _Tour), repeated from every point whose surroundings changed
    until no move helps."""
    n = len(pts)
    if n < 3:
        return np.array(_pin_ends(list(range(n)), start, end))
    if style not in TSP_STYLES:
        raise ValueError(f'unknown line style {style!r}')
    kk = min(k, n - 1)
    dist, nb = cKDTree(pts).query(pts, kk + 1)
    # drop each point from its own list (with duplicate points it is not always column 0)
    keep = np.argsort(nb == np.arange(n)[:, None], axis=1, kind='stable')[:, :kk]
    near = np.take_along_axis(nb, keep, 1).tolist()
    near_dist = np.take_along_axis(dist, keep, 1).tolist()
    first = (greedy_order(pts, k) if style == 'flowing' else hilbert_order(pts)).tolist()
    if end == start:
        end = None
    tour = _Tour(pts, _pin_ends(first, start, end), near, near_dist,
                 start is not None, end is not None, TSP_STYLES[style])
    moves = _improve_all(tour, progress, cancel)
    progress(1.0, f'{moves} improvements')
    return np.array(tour.order)


def _improve_all(tour: _Tour, progress: ProgressFn, cancel: Optional[CancelToken]) -> int:
    """Work through a queue of points (all of them, then every point a move touched) until no
    move helps. Returns the number of moves made. Raises Cancelled when Stop is pressed."""
    n = len(tour.order)
    queue = list(tour.order)
    queued = [True] * n
    moves = checked = head = 0
    last_report = 0.0
    while head < len(queue):
        a = queue[head]
        head += 1
        checked += 1
        queued[a] = False
        if checked % PROGRESS_EVERY == 0:
            now = time.time()
            if now - last_report > PROGRESS_SECONDS:
                last_report = now
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                todo = len(queue) - head
                progress(min(0.99, checked / (checked + todo + n * 0.2)), f'{moves} improvements')
        while True:
            touched = tour.improve(a)
            if touched is None:
                break
            moves += 1
            for p in touched:
                if not queued[p]:
                    queued[p] = True
                    queue.append(p)
        if head > QUEUE_TRIM and head > len(queue) // 2:
            queue = queue[head:]
            head = 0
    return moves


def greedy_order(pts: Points, k: int = 8) -> np.ndarray:
    """Greedy-edge start route: candidate edges between near neighbours, shortest first; an
    edge is kept if both ends still have a free side and it does not close a loop. Repeated
    on the remaining free ends until everything is one path. Returns a path order."""
    n = len(pts)
    if n < 3:
        return np.arange(n)
    deg = [0] * n
    parent = list(range(n))
    adj = [[-1, -1] for _ in range(n)]

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def add_edges(ids, kq):
        sub = pts[ids]
        kk = min(kq, len(ids) - 1)
        dist, nb = cKDTree(sub).query(sub, kk + 1)
        a = np.repeat(ids, kk)
        b = ids[nb[:, 1:].ravel()]
        dd = dist[:, 1:].ravel()
        keep = a < b
        o = np.argsort(dd[keep], kind='stable')
        added = 0
        for x, y in zip(a[keep][o].tolist(), b[keep][o].tolist()):
            if deg[x] < 2 and deg[y] < 2:
                rx, ry = find(x), find(y)
                if rx != ry:
                    parent[rx] = ry
                    adj[x][deg[x]] = y
                    adj[y][deg[y]] = x
                    deg[x] += 1
                    deg[y] += 1
                    added += 1
        return added

    edges = add_edges(np.arange(n), k)
    kq = k
    while edges < n - 1:
        free = np.array([i for i in range(n) if deg[i] < 2])
        got = add_edges(free, kq)
        edges += got
        if got == 0:
            kq *= 2                       # nothing joinable among the nearest free ends
    # walk the single path from one end
    s0 = next(i for i in range(n) if deg[i] < 2)
    order = [s0]
    prev, cur = -1, s0
    for _ in range(n - 1):
        a0, a1 = adj[cur]
        nxt = a0 if a0 != prev else a1
        order.append(nxt)
        prev, cur = cur, nxt
    return np.array(order)

# =========================================================================== line clean-up
def jump_mask(P: Points, factor: float = JUMP_FACTOR) -> JumpMask:
    """True for each move of the line that is a long jump: much longer than the spacing of the
    dots around both of its ends (light areas have widely spaced dots, which is not a jump)."""
    if len(P) < 3:
        return np.zeros(max(len(P) - 1, 0), bool)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    U, back = np.unique(P, axis=0, return_inverse=True)   # a line may pass a point twice
    if len(U) < 2:
        return np.zeros(len(P) - 1, bool)
    nn = cKDTree(U).query(U, 2)[0][:, 1][back.ravel()]
    local = np.maximum(np.maximum(nn[:-1], nn[1:]), 1e-9)
    return seg > factor * local


def smooth_line(P: Points, strength: Smooth) -> Points:
    """Round the corners of the line by cutting each corner (Chaikin). strength: 'off',
    'light' (one pass, 2x the points) or 'strong' (two passes, 4x). Gentler corners let GRBL
    keep its speed: on the 30k cat, light cut the estimated plot time by about 13 % and strong
    by about 35 %. Both ends stay where they are."""
    passes = {'off': 0, 'light': 1, 'strong': 2}.get(strength, 0)
    for _ in range(passes):
        if len(P) < 3:
            break
        a, b, c = P[:-2], P[1:-1], P[2:]
        q1 = b + 0.25 * (a - b)
        q2 = b + 0.25 * (c - b)
        mid = np.stack([q1, q2], 1).reshape(-1, P.shape[1])
        P = np.concatenate([P[:1], mid, P[-1:]])
    return P

# =========================================================================== plot time
def plot_minutes(P: Points, feed: Union[float, np.ndarray], accel: float, jdev: float) -> float:
    """Rough GRBL-style planner simulation (junction deviation + trapezoids), in minutes.
    feed: mm/min, one value or one per point (the F of the move that ends there)."""
    return float(plot_times(P, feed, accel, jdev)[-1]) / 60 if len(P) else 0.0


def plot_times(P: Points, feed: Union[float, np.ndarray], accel: float, jdev: float) -> np.ndarray:
    """Estimated time in seconds at which the pen reaches each point (0 at the first)."""
    dv = np.diff(P, axis=0)
    L = np.linalg.norm(dv, axis=1)
    m = L > 1e-6
    dv, L = dv[m], L[m]
    if len(L) == 0:
        return np.zeros(len(P))
    u = dv / L[:, None]
    v = np.broadcast_to(np.asarray(feed, np.float64) / 60.0, (len(P),))[1:][m]
    n = len(L)
    vj2 = np.zeros(n + 1)
    cos = -(u[:-1] * u[1:]).sum(1)
    # grbl-polargraph planner.c: every junction uses the junction-deviation formula
    # (cos clamped to -0.999999); a full reversal stops
    s2 = np.sqrt(0.5 * (1 - np.clip(cos, -0.999999, 1)))
    vj = np.where(cos > 0.999999, 0.0, accel * jdev * s2 / np.maximum(1 - s2, 1e-9))
    vj2[1:n] = np.minimum(vj, np.minimum(v[:-1], v[1:]) ** 2)
    for i in range(n - 1, -1, -1):
        vj2[i] = min(vj2[i], vj2[i + 1] + 2 * accel * L[i])
    for i in range(n):
        vj2[i + 1] = min(vj2[i + 1], vj2[i] + 2 * accel * L[i])
    v0, v1 = np.sqrt(vj2[:-1]), np.sqrt(vj2[1:])
    vp2 = np.minimum(v * v, (2 * accel * L + v0 ** 2 + v1 ** 2) / 2)
    vp = np.sqrt(vp2)
    cruise = np.maximum(L - (vp2 - v0 ** 2) / (2 * accel) - (vp2 - v1 ** 2) / (2 * accel), 0)
    seg_t = np.zeros(len(P) - 1)
    seg_t[m] = (vp - v0) / accel + (vp - v1) / accel + cruise / v
    return np.r_[0.0, np.cumsum(seg_t)]
