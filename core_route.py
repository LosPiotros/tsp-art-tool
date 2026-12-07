"""core_route.py - the line through the dots (TSP route, Hilbert, greedy), long-jump marks,
smoothing, plot time.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
import math
import time

import numpy as np
from scipy.spatial import cKDTree

from core_defaults import Cancelled, JUMP_FACTOR, TSP_STYLES, _noop


# =========================================================================== TSP
def hilbert_order(pts):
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


def tsp_path(pts, progress=_noop, cancel=None, start=None, end=None, k=8, style='flowing'):
    """Open path through all points. start/end: point indices to keep as the first/last
    point (or None). style 'flowing': greedy-edge start route (shortest line, smooth parallel
    runs); 'classic': Hilbert-curve start route (the look of earlier versions).
    Then 2-opt (both directions) and Or-opt (moving runs of 1-3 points) on each point's k
    nearest neighbours, with the usual neighbour-list pruning: neighbours are sorted by
    distance, so once one is farther away than the edge it would replace the scan stops."""
    n = len(pts)
    if n < 3:
        order = list(range(n))
        if start is not None:
            order.remove(start)
            order.insert(0, start)
        if end is not None and end != start:
            order.remove(end)
            order.append(end)
        return np.array(order)
    kk = min(k, n - 1)
    dist, nb = cKDTree(pts).query(pts, kk + 1)
    # drop each point from its own list (with duplicate points it is not always column 0)
    keep = np.argsort(nb == np.arange(n)[:, None], axis=1, kind='stable')[:, :kk]
    nbr = np.take_along_axis(nb, keep, 1).tolist()
    ndist = np.take_along_axis(dist, keep, 1).tolist()
    X = pts[:, 0].tolist()
    Y = pts[:, 1].tolist()
    if style not in TSP_STYLES:
        raise ValueError(f'unknown line style {style!r}')
    or_factor = TSP_STYLES[style]
    tl = (greedy_order(pts, k) if style == 'flowing' else hilbert_order(pts)).tolist()
    if start is not None:
        tl.remove(start)
        tl.insert(0, start)
    if end is not None and end != start:
        tl.remove(end)
        tl.append(end)
    else:
        end = None
    fs, fe = start is not None, end is not None
    pl = [0] * n
    for o, c in enumerate(tl):
        pl[c] = o
    hyp = math.hypot
    last_pos = n - 1

    def rev(i, j):
        seg = tl[i:j + 1][::-1]
        tl[i:j + 1] = seg
        for o, c in enumerate(seg, i):
            pl[c] = o

    queue = list(tl)
    inq = [True] * n
    moves = checked = qi = 0
    last = 0.0
    while qi < len(queue):
        a = queue[qi]
        qi += 1
        checked += 1
        inq[a] = False
        if checked & 1023 == 0:
            now = time.time()
            if now - last > 0.3:
                last = now
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                todo = len(queue) - qi
                progress(min(0.99, checked / (checked + todo + n * 0.2)), f'{moves} improvements')
        xa, ya = X[a], Y[a]
        nba, nda = nbr[a], ndist[a]
        while True:
            i = pl[a]
            touched = None
            # ---- 2-opt, successor side: drop (a,na) and (c,nc), add (a,c) and (na,nc)
            if i < last_pos:
                na = tl[i + 1]
                d_ana = hyp(xa - X[na], ya - Y[na])
                for t in range(kk):
                    dac = nda[t]
                    if dac >= d_ana:
                        break
                    c = nba[t]
                    j = pl[c]
                    if j == i + 1:
                        continue
                    if j < last_pos:
                        nc = tl[j + 1]
                        g = d_ana + hyp(X[c] - X[nc], Y[c] - Y[nc]) - dac - hyp(X[na] - X[nc], Y[na] - Y[nc])
                    else:
                        if fe:
                            continue
                        nc = -1
                        g = d_ana - dac
                    if g > 1e-9:
                        if j > i:
                            rev(i + 1, j)
                        else:
                            rev(j + 1, i)
                        touched = (a, na, c) if nc < 0 else (a, na, c, nc)
                        break
            # ---- 2-opt, predecessor side: drop (pa,a) and (pc,c), add (a,c) and (pa,pc)
            if touched is None and i > 0:
                pa = tl[i - 1]
                d_apa = hyp(xa - X[pa], ya - Y[pa])
                for t in range(kk):
                    dac = nda[t]
                    if dac >= d_apa:
                        break
                    c = nba[t]
                    j = pl[c]
                    if j == i - 1:
                        continue
                    if j > 0:
                        pc = tl[j - 1]
                        g = d_apa + hyp(X[c] - X[pc], Y[c] - Y[pc]) - dac - hyp(X[pa] - X[pc], Y[pa] - Y[pc])
                    else:
                        if fs:
                            continue
                        pc = -1
                        g = d_apa - dac
                    if g > 1e-9:
                        if j < i:
                            rev(j, i - 1)
                        else:
                            rev(i, j - 1)
                        touched = (a, pa, c) if pc < 0 else (a, pa, c, pc)
                        break
            # ---- Or-opt: move the run of 1..3 points starting at a next to a neighbour
            if touched is None:
                for sl in (1, 2, 3):
                    if i + sl > n or (fs and i == 0) or (fe and i + sl - 1 == last_pos):
                        break
                    s1, s2 = tl[i], tl[i + sl - 1]
                    prv = tl[i - 1] if i > 0 else -1
                    nxt = tl[i + sl] if i + sl < n else -1
                    rem = 0.0
                    if prv >= 0:
                        rem += hyp(X[prv] - X[s1], Y[prv] - Y[s1])
                    if nxt >= 0:
                        rem += hyp(X[s2] - X[nxt], Y[s2] - Y[nxt])
                    if prv >= 0 and nxt >= 0:
                        rem -= hyp(X[prv] - X[nxt], Y[prv] - Y[nxt])
                    best = None
                    for t in range(kk):
                        if nda[t] >= or_factor * rem:
                            break
                        c = nba[t]
                        j = pl[c]
                        if i <= j < i + sl:
                            continue
                        jn = j + 1
                        if i <= jn < i + sl:
                            jn = i + sl
                        e = tl[jn] if jn < n else -1
                        xc, yc = X[c], Y[c]
                        if e >= 0:
                            ce = hyp(xc - X[e], yc - Y[e])
                            fa = hyp(xc - X[s1], yc - Y[s1]) + hyp(X[s2] - X[e], Y[s2] - Y[e]) - ce
                            fb = hyp(xc - X[s2], yc - Y[s2]) + hyp(X[s1] - X[e], Y[s1] - Y[e]) - ce
                        else:
                            if fe:
                                continue
                            fa, fb = hyp(xc - X[s1], yc - Y[s1]), hyp(xc - X[s2], yc - Y[s2])
                        add, flip = (fa, False) if fa <= fb else (fb, True)
                        if rem - add > 1e-9 and (best is None or rem - add > best[0]):
                            best = (rem - add, c, flip)
                    if best:
                        _, c, flip = best
                        seg = tl[i:i + sl]
                        del tl[i:i + sl]
                        jc = pl[c] - sl if pl[c] >= i + sl else pl[c]
                        e_old = tl[jc + 1] if jc + 1 < len(tl) else -1
                        tl[jc + 1:jc + 1] = seg[::-1] if flip else seg
                        lo2, hi2 = min(i, jc), max(i + sl, jc + sl + 1)
                        for o in range(lo2, min(hi2 + 1, n)):
                            pl[tl[o]] = o
                        touched = tuple(x for x in (prv, nxt, c, e_old, s1, s2) if x >= 0)
                        break
            if touched is None:
                break
            moves += 1
            for x in touched:
                if not inq[x]:
                    inq[x] = True
                    queue.append(x)
        if qi > 200000 and qi > len(queue) // 2:
            queue = queue[qi:]
            qi = 0
    progress(1.0, f'{moves} improvements')
    return np.array(tl)


def greedy_order(pts, k=8):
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
def jump_mask(P, factor=JUMP_FACTOR):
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


def smooth_line(P, strength):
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
def plot_minutes(P, feed, accel, jdev):
    """Rough GRBL-style planner simulation (junction deviation + trapezoids), in minutes.
    feed: mm/min, one value or one per point (the F of the move that ends there)."""
    return float(plot_times(P, feed, accel, jdev)[-1]) / 60 if len(P) else 0.0


def plot_times(P, feed, accel, jdev):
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
