"""core_stipple.py - the dot density map and weighted-Voronoi stippling.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
try:
    import cv2
except ImportError:
    cv2 = None

from core_defaults import COARSE_MIN_SIDE, COARSE_SHARE, Cancelled, _noop
from core_paper import fit_params
from core_image import apply_detail


# =========================================================================== density
def ink_level(dark, n, pen_mm, mm_per_px):
    """Ink-aware tone: the darkest point c (0..1) that n dots can reach with this pen.
    A TSP line through dots spaced d mm apart covers about 1 - exp(-pen/d) of the paper, and
    d = 1/sqrt(dots per mm2). Asking for coverage c*dark everywhere needs dot density
    (-ln(1 - c*dark))^2 / pen^2; c is chosen so that these add up to n dots."""
    area = mm_per_px ** 2
    need = n * pen_mm ** 2

    def dots_for(c):
        return float((np.log1p(-c * dark) ** 2).sum()) * area

    if dots_for(0.995) <= need:
        return 0.995
    lo, hi = 0.0, 0.995
    for _ in range(40):
        mid = (lo + hi) / 2
        if dots_for(mid) < need:
            lo = mid
        else:
            hi = mid
    return lo


def density(gray, res, s, log=_noop, mm_per_px=None):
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
            cl = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(g)
            g = np.where(g >= 250, 255, cl).astype(np.uint8)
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


def mm_per_px_at(gray, res, s):
    """Paper mm per pixel when gray is worked on at width res (for the ink-aware tone)."""
    h = max(1, round(res * gray.height / gray.width))
    return fit_params(res, h, s)[0]


def density_view(gray, s, size=700, detail_map=None):
    """What the dots see, as a picture (black = most dots)."""
    d = apply_detail(density(gray, size, s, mm_per_px=mm_per_px_at(gray, size, s)), detail_map)
    d = d / max(d.max(), 1e-6)
    return Image.fromarray((255 - d * 255).astype(np.uint8), 'L')

# =========================================================================== stippling
def _lloyd(dens, pts, iters, progress, cancel, cost_done, cost_total, gen0, gens):
    """Lloyd iterations of weighted Voronoi stippling on one density grid."""
    n = len(pts)
    ys, xs = np.nonzero(dens > 0)
    w = dens[ys, xs].astype(np.float64)
    pix = np.c_[xs + 0.5, ys + 0.5]
    wx, wy = w * pix[:, 0], w * pix[:, 1]
    for it in range(iters):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        _, lab = cKDTree(pts).query(pix, workers=-1)
        sw = np.bincount(lab, w, n)
        ok = sw > 0
        new = pts.copy()
        new[ok, 0] = np.bincount(lab, wx, n)[ok] / sw[ok]
        new[ok, 1] = np.bincount(lab, wy, n)[ok] / sw[ok]
        pts = new
        progress((cost_done + (it + 1) * len(pix)) / cost_total,
                 f'generation {gen0 + it + 1} of {gens}')
    return pts


def stipple(dens, n, iters, progress=_noop, cancel=None, seed=1, coarse_share=COARSE_SHARE):
    """Weighted Voronoi stippling (Secord 2002) by Lloyd relaxation on the pixel grid.
    Coarse-to-fine: the first coarse_share of the iterations run on a half-size density
    (4x fewer pixels, about 2.5x faster overall); the rest refine at full size. Tested on the
    cat at 50,000 dots: same density fidelity and evenness as all iterations at full size."""
    H, W = dens.shape
    rng = np.random.default_rng(seed)
    p = dens.ravel() / dens.sum()
    idx = rng.choice(dens.size, n, replace=False, p=p)
    pts = np.c_[idx % W, idx // W].astype(np.float64) + rng.random((n, 2))
    n_coarse = int(round(iters * coarse_share)) if min(H, W) >= 2 * COARSE_MIN_SIDE else 0
    full_px = int((dens > 0).sum())
    if n_coarse:
        h2, w2 = H // 2, W // 2
        small = np.asarray(Image.fromarray(dens.astype(np.float32)).resize(
            (w2, h2), Image.Resampling.BOX), np.float64)
        scale = np.array([w2 / W, h2 / H])
        small_px = int((small > 0).sum())
        total = n_coarse * small_px + (iters - n_coarse) * full_px
        pts = _lloyd(small, pts * scale, n_coarse, progress, cancel, 0, total, 0, iters) / scale
        done = n_coarse * small_px
    else:
        total, done = iters * full_px, 0
    return _lloyd(dens, pts, iters - n_coarse, progress, cancel, done, total, n_coarse, iters)
