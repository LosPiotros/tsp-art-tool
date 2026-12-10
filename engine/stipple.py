"""engine/stipple.py - the dot density map and weighted-Voronoi stippling.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
from typing import Callable, Optional

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from engine.defaults import COARSE_MIN_SIDE, STIPPLE_STAGES, Cancelled, noop
from engine.paper import fit_params
from engine.image import apply_detail
from engine.types import CancelToken, LogFn, Points, ProgressFn, Settings
from engine.opencv_support import cv2

INK_MAX = 0.995            # ink-aware tone: never ask for more than this ink cover
INK_SEARCH_STEPS = 40      # bisection steps when looking for the reachable ink cover
CLAHE_CLIP, CLAHE_TILES = 2.5, (8, 8)   # the detail boost (local contrast)
WHITE_KEPT = 250           # grey levels from this up stay white through the detail boost


# =========================================================================== density
def ink_level(dark: np.ndarray, n: int, pen_mm: float, mm_per_px: float) -> float:
    """Ink-aware tone: the darkest point c (0..1) that n dots can reach with this pen.
    A TSP line through dots spaced d mm apart covers about 1 - exp(-pen/d) of the paper, and
    d = 1/sqrt(dots per mm2). Asking for coverage c*dark everywhere needs dot density
    (-ln(1 - c*dark))^2 / pen^2; c is chosen so that these add up to n dots."""
    area = mm_per_px ** 2
    need = n * pen_mm ** 2

    def dots_for(c: float) -> float:
        return float((np.log1p(-c * dark) ** 2).sum()) * area

    if dots_for(INK_MAX) <= need:
        return INK_MAX
    lo, hi = 0.0, INK_MAX
    for _ in range(INK_SEARCH_STEPS):
        mid = (lo + hi) / 2
        if dots_for(mid) < need:
            lo = mid
        else:
            hi = mid
    return lo


def density(gray: Image.Image, res: int, s: Settings, log: LogFn = noop,
            mm_per_px: Optional[float] = None) -> np.ndarray:
    """Grey PIL image -> dot density 0..1 (darker = more dots). The ink-aware tone model needs
    mm_per_px (paper mm per pixel at this resolution); without it gamma is used."""
    h = max(1, round(res * gray.height / gray.width))
    g = np.asarray(gray.resize((res, h), Image.Resampling.LANCZOS), np.uint8)
    if s['detail']:
        if cv2 is None:
            log('opencv-python is not installed, so the detail boost is skipped')
        else:
            # local contrast boost so features like eyes stand out from fur of
            # similar brightness; the white background stays white
            cl = cv2.createCLAHE(clipLimit=CLAHE_CLIP, tileGridSize=CLAHE_TILES).apply(g)
            g = np.where(g >= WHITE_KEPT, 255, cl).astype(np.uint8)
    light = g.astype(np.float32) / 255
    cut = float(s['white_cutoff'])
    dark = np.clip(((1 - light) - cut) / (1 - cut), 0, 1)
    dark = np.minimum(dark, float(s['max_dark']))
    if s.get('tone_model') == 'ink' and mm_per_px:
        c = ink_level(dark, int(s['stipples']), float(s['pen_mm']), mm_per_px)
        log(f'Ink-aware tone: the darkest areas reach about {c * 100:.0f} % ink cover')
        d = np.log1p(-c * dark) ** 2
        return d / max(float(d.max()), 1e-12)
    # darkness on paper grows with the square root of the dot density,
    # so the tone curve (gamma) needs to be well above 1 for real contrast
    return dark ** float(s['gamma'])


def mm_per_px_at(gray: Image.Image, res: int, s: Settings) -> float:
    """Paper mm per pixel when gray is worked on at width res (for the ink-aware tone)."""
    h = max(1, round(res * gray.height / gray.width))
    return fit_params(res, h, s)[0]


def density_view(gray: Image.Image, s: Settings, size: int = 700,
                 detail_map: Optional[np.ndarray] = None) -> Image.Image:
    """What the dots see, as a picture (black = most dots)."""
    d = apply_detail(density(gray, size, s, mm_per_px=mm_per_px_at(gray, size, s)), detail_map)
    d = d / max(d.max(), 1e-6)
    return Image.fromarray((255 - d * 255).astype(np.uint8), 'L')

# =========================================================================== stippling
BLOCK = 3                  # corner spacing of the exact block labelling below
BLOCK_MIN_CELL = 40        # pixels per dot needed before blocks pay off


class _Blocks:
    """Nearest dot for every pixel, faster but exact. Voronoi cells are convex, so when the four
    corner pixels of a BLOCK x BLOCK patch have the same nearest dot, every pixel in the patch
    has it too; only corners and mixed patches are looked up in the k-d tree."""

    def __init__(self, xs: np.ndarray, ys: np.ndarray, W: int, H: int, k: int = BLOCK):
        cx = np.arange(0, W, k)
        cx = cx if cx[-1] == W - 1 else np.r_[cx, W - 1]
        cy = np.arange(0, H, k)
        cy = cy if cy[-1] == H - 1 else np.r_[cy, H - 1]
        gx, gy = np.meshgrid(cx + 0.5, cy + 0.5)
        self.corners = np.c_[gx.ravel(), gy.ravel()]
        self.shape = (len(cy), len(cx))
        bi = np.minimum(ys // k, len(cy) - 2)
        bj = np.minimum(xs // k, len(cx) - 2)
        self.block = (bi * (len(cx) - 1) + bj).astype(np.intp)

    def labels(self, tree: cKDTree, pix: Points) -> np.ndarray:
        """Index of the nearest dot for every pixel in pix."""
        L = tree.query(self.corners, workers=-1)[1].reshape(self.shape)
        tl = L[:-1, :-1]
        same = (tl == L[:-1, 1:]) & (tl == L[1:, :-1]) & (tl == L[1:, 1:])
        lab = tl.ravel()[self.block]
        mixed = np.flatnonzero(~same.ravel()[self.block])
        if len(mixed):
            lab[mixed] = tree.query(pix[mixed], workers=-1)[1]
        return lab


def _lloyd(dens: np.ndarray, pts: Points, iters: int, cancel: Optional[CancelToken],
           after_round: Callable[[int], None],
           on_dots: Optional[Callable[[Points], None]] = None) -> Points:
    """Lloyd iterations of weighted Voronoi stippling on one density grid. on_dots(pts), if
    given, sees the dots after every round (in this grid's pixels); then after_round(i) is
    called with the round just done (from 0). Stops early once no dot moves."""
    n = len(pts)
    ys, xs = np.nonzero(dens > 0)
    w = dens[ys, xs].astype(np.float64)
    pix = np.c_[xs + 0.5, ys + 0.5]
    wx, wy = w * pix[:, 0], w * pix[:, 1]
    H, W = dens.shape
    blocks = (_Blocks(xs, ys, W, H) if len(pix) >= BLOCK_MIN_CELL * n and min(H, W) > 2 * BLOCK
              else None)
    for it in range(iters):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        tree = cKDTree(pts)
        lab = blocks.labels(tree, pix) if blocks is not None else tree.query(pix, workers=-1)[1]
        sw = np.bincount(lab, w, n)
        ok = sw > 0
        new = pts.copy()
        new[ok, 0] = np.bincount(lab, wx, n)[ok] / sw[ok]
        new[ok, 1] = np.bincount(lab, wy, n)[ok] / sw[ok]
        settled = np.array_equal(new, pts)      # no dot moved: every later round is the same
        pts = new
        if on_dots is not None:
            on_dots(pts)
        after_round(it)
        if settled:
            break
    return pts


def _stages(H: int, W: int, iters: int, coarse_share: Optional[float]) -> list[tuple[float, int]]:
    """[(size divisor, iterations), ...] coarse to fine, adding up to iters. A stage whose
    picture would be smaller than COARSE_MIN_SIDE gives its iterations to the next one."""
    if coarse_share is None:
        plan = list(STIPPLE_STAGES)
    else:                       # the older two-stage plan: half size, then full size
        plan = [(2, coarse_share), (1, 1 - coarse_share)]
    out, carry, used = [], 0.0, 0
    for k, (f, share) in enumerate(plan):
        last = k == len(plan) - 1
        if not last and min(H, W) / f < COARSE_MIN_SIDE:
            carry += share
            continue
        n = iters - used if last else int(round(iters * (share + carry) + used)) - used
        n = max(0, min(n, iters - used))
        carry = 0.0
        if n:
            out.append((f, n))
            used += n
    return out


def stipple(dens: np.ndarray, n: int, iters: int, progress: ProgressFn = noop,
            cancel: Optional[CancelToken] = None, seed: int = 1, coarse_share: Optional[float] = None,
            on_dots: Optional[Callable[[Points], None]] = None) -> Points:
    """Weighted Voronoi stippling (Secord 2002) by Lloyd relaxation on the pixel grid.
    Coarse-to-fine (STIPPLE_STAGES): most iterations run on shrunk copies of the density, where
    a round is far cheaper; the last ones refine at full size. coarse_share (a number) uses the
    older plan instead: that share at half size, the rest at full size (0 = all at full size).
    on_dots(pts), if given, is called after every round with the dots in full-size pixels, so a
    screen can show them settling (it should be quick, or throttle itself)."""
    H, W = dens.shape
    rng = np.random.default_rng(seed)
    p = dens.ravel() / dens.sum()
    idx = rng.choice(dens.size, n, replace=False, p=p)
    pts = np.c_[idx % W, idx // W].astype(np.float64) + rng.random((n, 2))
    grids = []
    for f, it in _stages(H, W, iters, coarse_share):
        d = dens if f == 1 else np.asarray(Image.fromarray(dens.astype(np.float32)).resize(
            (max(1, int(round(W / f))), max(1, int(round(H / f)))), Image.Resampling.BOX), np.float64)
        grids.append((d, it))
    total = sum(it * int((d > 0).sum()) for d, it in grids)
    done, gen = 0, 0
    for d, it in grids:
        scale = np.array([d.shape[1] / W, d.shape[0] / H])
        cells = int((d > 0).sum())          # the work of one round on this grid
        cb = None if on_dots is None else (lambda q, scale=scale: on_dots(q / scale))

        def after_round(i: int, done: int = done, gen: int = gen, cells: int = cells) -> None:
            progress((done + (i + 1) * cells) / total, f'generation {gen + i + 1} of {iters}')
        pts = _lloyd(d, pts * scale, it, cancel, after_round, cb) / scale
        done += it * cells
        gen += it
    return pts
