#!/usr/bin/env python3
"""
tsp_core.py - photo -> single-line TSP drawing -> G-code for the polargraph.

The engine behind tsp_gui.py. It can also run on its own for an image that is
already cropped and on a white background:

    python tsp_core.py "cat cutout.png" --stipples 40000 --paper A4

Needs: pip install numpy scipy pillow opencv-python
Optional: pip install rembg   (automatic AI background removal in the window)
"""
import argparse
import datetime
import json
import math
import os
import re
import time
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageOps

import borders
import colour
import line_styles
import style_registry
from machine import MachineConfig
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree

try:
    import cv2
except ImportError:
    cv2 = None

PAPERS = {  # portrait width, height in mm
    'A5': (148, 210),
    'A4': (210, 297),
    'A3': (297, 420),
    'Letter': (216, 279),
}

# Line styles: key -> Or-opt pruning factor (classic needs a looser limit to stay as short as before)
TSP_STYLES = {'flowing': 1.0, 'classic': 1.5}     # TSP start route -> Or-opt reach
# Line styles are plugins (style_registry.py, styles/). These lists are built from them.
_STYLE_LIST = style_registry.all_styles()
LINE_STYLES = tuple(st.key for st in _STYLE_LIST)
LINE_STYLE_LABELS = {st.label: st.key for st in _STYLE_LIST}
LINE_STYLE2_LABELS = {'(none - one style)': 'none', **LINE_STYLE_LABELS}   # the region brush's style
LOOP_STYLES = tuple(st.key for st in _STYLE_LIST if st.kind == 'loop')
PATTERN_STYLES = tuple(st.key for st in _STYLE_LIST if st.kind == 'pattern')   # count is "detail"
LINE_SPACING = line_styles.LINE_SPACING
CIRCLE_SHARE = line_styles.CIRCLE_SHARE
SMOOTH_LABELS = {'Off': 'off', 'Light': 'light', 'Strong': 'strong'}
TONE_LABELS = {'Gamma (set by hand)': 'gamma', 'Ink-aware (pen width and dots)': 'ink'}
FEED_STEP = 50.0       # speed by area: F values are rounded to this many mm/min
JUMP_FACTOR = 5.0      # a move longer than this many local dot spacings is a "jump"
COARSE_SHARE = 0.7          # share of stippling iterations done at half size
COARSE_MIN_SIDE = 200       # no coarse phase below this half-size side (quick preview etc.)

ENDPOINTS = {  # label -> key
    'Anywhere (shortest line)': 'auto',
    'Bottom of the drawing': 'bottom',
    'Top of the drawing': 'top',
    'Left side': 'left',
    'Right side': 'right',
    'Closest to home': 'home',
}

DEFAULTS: dict[str, Any] = {
    'image': '',
    # drawing
    'stipples': 30000,
    'generations': 50,
    'gamma': 2.5,
    'tone_model': 'gamma',    # 'gamma' or 'ink' (from pen width, dots and paper size)
    'white_cutoff': 0.02,
    'detail': True,
    'max_dark': 1.0,          # 1 = no limit; lower keeps texture in black areas
    'pen_mm': 0.1,
    'start_at': 'auto',
    'line_style': 'flowing',
    'line_style2': 'none',    # style for the area painted with the second-style brush
    'end_at': 'auto',
    'smooth': 'off',          # round the corners of the line: off / light / strong
    'skip_white': True,       # spiral / squiggle / Hilbert: leave out white background
    'pens': '',               # colour layers: 'black, red, blue' = one drawing per pen; '' = one pen
    # paper
    'paper': 'A4',
    'orientation': 'portrait',
    'custom_w': 210.0,
    'custom_h': 297.0,
    'margin': 0.0,
    'border': 'off',          # frame round the drawing: off / plain / double / wavy / meander
    'border_gap': 5.0,        # mm between the frame and the drawing
    # placement (G-code coordinates, home = 0,0)
    'paper_center_x': 0.0,
    'paper_top_y': -37.0,
    # machine
    'm28': 645.0,
    'm29': 174.4,
    'area_x_margin': 60.0,    # firmware: X allowed from 60 to $28-60 (machine coords)
    'area_y_min': 80.0,       # firmware Y_MIN (machine coords)
    'tension_y': 150.0,       # above this machine Y the belts get very steep
    'area_y_max': 500.0,      # firmware Y_MAX (machine coords)
    'feed': 1200.0,
    'feed_dark': 1200.0,      # speed by area: F in the darkest parts (= feed: one speed)
    'accel': 100.0,
    'jdev': 0.010,
    'pause_before': True,
    'home_at_end': False,
    # output
    'name': '',
    'out_dir': '',
    'gcode_dir': '',
}

PREP_DEFAULTS: dict[str, Any] = {
    'rotate': 0,          # 0, 90, 180, 270 (counter-clockwise)
    'flip': False,
    'crop': None,         # (x0, y0, x1, y1) as fractions of the turned image
    'box': None,          # subject box for background removal, fractions
    'strokes': [],        # [(kind, radius_fraction, [(x, y), ...]), ...]; kinds: 'keep',
                          # 'remove' (cut-out), 'more', 'less', 'none' (detail), 'style2' (region)
    'cutout': False,      # use the background mask
    'soft': 0,            # soft edge 0-100
    'brightness': 0,      # -50..50
    'contrast': 0,        # -50..50
    'sharpen': 0,         # 0..100 unsharp mask (crisper edges, eyes, hair)
    'black': 0,           # levels: this % of grey and darker becomes black (0..50)
    'white': 100,         # levels: this % of grey and lighter becomes white (50..100)
    'face_detail': False, # more dots on the faces in 'faces'
    'faces': [],          # face boxes (x0, y0, x1, y1) as fractions of the turned image
}

# Detail brushes (strokes of these kinds) and face boxes scale the dot density.
DETAIL_FACTORS = {'more': 3.0, 'less': 1 / 3, 'none': 0.0}
FACE_BOOST = 2.5

REF_STIPPLES, REF_AREA, REF_PEN = 30000, 210.0 * 211.0, 0.1   # the cat on A4 with a 0.1 mm pen

# quick=True in compute(): the live preview in the window
QUICK_RES = 700                          # working width in px
QUICK_MIN_DOTS, QUICK_MAX_DOTS = 2000, 6000
QUICK_GENERATIONS = 12
# quick='draft': the live preview while a setting is being changed
DRAFT_RES = 350
DRAFT_MIN_DOTS, DRAFT_MAX_DOTS = 800, 1500
DRAFT_GENERATIONS = 4


class Cancelled(Exception):
    pass


def _noop(*_a, **_k):
    pass


def rembg_available():
    try:
        import rembg  # noqa: F401
        return True
    except (Exception, SystemExit):   # a broken install can raise SystemExit; Ctrl+C still stops
        return False


# =========================================================================== image prep
def shrink(im, max_side):
    """im scaled down (never up) so its longer side is at most max_side px (LANCZOS)."""
    k = min(1.0, max_side / max(im.size))
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS)


def mask_image(mask, size):
    """0..1 float mask -> greyscale PIL image of the given size (bilinear)."""
    return Image.fromarray((mask * 255).astype(np.uint8)).resize(size, Image.Resampling.BILINEAR)


def load_photo(path, max_side=3000):
    """Open a photo the right way up (phone EXIF rotation) as RGB, at most max_side px.
    Transparent areas (e.g. a PNG cut-out) become white."""
    im = ImageOps.exif_transpose(Image.open(path))
    if im.mode in ('RGBA', 'LA', 'PA') or (im.mode == 'P' and 'transparency' in im.info):
        im = im.convert('RGBA')
        im = Image.alpha_composite(Image.new('RGBA', im.size, (255, 255, 255, 255)), im)
    im = im.convert('RGB')
    if max(im.size) > max_side:
        k = max_side / max(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
    return im


def orient(im, rotate=0, flip=False):
    if rotate % 360:
        im = im.rotate(rotate % 360, expand=True)
    if flip:
        im = ImageOps.mirror(im)
    return im


def next_rotation(rotate, flip, angle):
    """New rotation after turning the *visible* picture by angle (CCW). orient() rotates
    before it mirrors, so with the mirror on the turn direction is reversed."""
    return (rotate + (-angle if flip else angle)) % 360


def _clamp01(v):
    return min(max(v, 0), 1)


def _box_px(box, w, h):
    """Box in fractions (any corner order, may reach outside 0..1) -> pixel box, at least 1 px."""
    x0, y0, x1, y1 = box
    x0, x1 = sorted((_clamp01(x0), _clamp01(x1)))
    y0, y1 = sorted((_clamp01(y0), _clamp01(y1)))
    left, top = int(x0 * w), int(y0 * h)
    return left, top, max(int(x1 * w), left + 1), max(int(y1 * h), top + 1)


def _tidy_mask(fg):
    """uint8 0/255 mask: drop specks under 0.3 % of the picture and fill holes under
    0.2 % that do not touch the border."""
    h, w = fg.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= 0.003 * w * h
    fg = np.where(keep[labels], 255, 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(255 - fg)
    x, y, bw, bh, area = stats.T
    touches_border = (x == 0) | (y == 0) | (x + bw >= w) | (y + bh >= h)
    fill = ~touches_border & (area < 0.002 * w * h)
    fill[0] = False                                  # label 0 is the subject itself
    fg[fill[labels]] = 255                           # one lookup instead of a pass per hole
    return fg


def compute_mask(im, box, strokes, max_side=600, iters=5):
    """GrabCut cut-out. im: oriented RGB image. Returns a 0..1 float mask (small size)."""
    if cv2 is None:
        raise RuntimeError('Background removal needs opencv-python (pip install opencv-python).')
    a = cv2.cvtColor(np.asarray(shrink(im, max_side)), cv2.COLOR_RGB2BGR)
    h, w = a.shape[:2]
    m = np.full((h, w), cv2.GC_BGD, np.uint8)
    if box is None:
        box = (0.03, 0.03, 0.97, 0.97)     # no subject box: all but a thin border
    x0, y0, x1, y1 = _box_px(box, w, h)
    m[y0:y1, x0:x1] = cv2.GC_PR_FGD
    for kind, rad, pts in strokes:
        if kind not in ('keep', 'remove'):          # detail brushes are not about the cut-out
            continue
        val = cv2.GC_FGD if kind == 'keep' else cv2.GC_BGD
        r = max(1, int(rad * max(w, h)))
        pp = [(int(x * w), int(y * h)) for x, y in pts]
        for p in pp:
            cv2.circle(m, p, r, int(val), -1)
        for p, q in zip(pp, pp[1:]):
            cv2.line(m, p, q, int(val), 2 * r)
    if not ((m == cv2.GC_PR_FGD) | (m == cv2.GC_FGD)).any():
        raise ValueError('The subject box is empty.')
    bgd, fgd = np.zeros((1, 65)), np.zeros((1, 65))   # GrabCut's colour models
    cv2.grabCut(a, m, None, bgd, fgd, iters, cv2.GC_INIT_WITH_MASK)  # type: ignore[arg-type]
    fg = np.where((m == cv2.GC_FGD) | (m == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    return _tidy_mask(fg).astype(np.float32) / 255


def compute_mask_ai(im):
    """Automatic cut-out with rembg (optional install). Returns a 0..1 float mask."""
    from rembg import remove
    k = min(1.0, 1500 / max(im.size))
    small = im.resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
    out = remove(small)
    return np.asarray(out.split()[-1], np.float32) / 255


SHARPEN_SIGMA = 0.004      # unsharp mask radius, as a fraction of the picture's longer side
SHARPEN_MAX = 1.5          # sharpen 100 adds this much of the detail layer


def levels_sharpen(g, black=0, white=100, sharpen=0):
    """Levels and unsharp mask on a grey 0..1 array (light = 1). Black and white are the
    percentages of grey that become pure black / white; sharpen 0..100. The same picture at
    a different size gets the same look (the radius follows the picture size)."""
    lo, hi = float(black) / 100, float(white) / 100
    if lo > 0 or hi < 1:
        g = np.clip((g - lo) / max(hi - lo, 1e-3), 0, 1)
    if sharpen > 0:
        sigma = max(0.7, SHARPEN_SIGMA * max(g.shape))
        g = np.clip(g + float(sharpen) / 100 * SHARPEN_MAX * (g - gaussian_filter(g, sigma)), 0, 1)
    return g.astype(np.float32)


def prepare(im, prep, mask=None):
    """Oriented RGB image -> cropped grey image on white, ready for stippling."""
    p = {**PREP_DEFAULTS, **(prep or {})}
    W, H = im.size
    g = np.asarray(im.convert('L'), np.float32) / 255
    c = p['contrast'] / 50.0
    b = p['brightness'] / 100.0
    g = np.clip((g - 0.5) * (1 + c) + 0.5 + b, 0, 1)
    g = levels_sharpen(g, p['black'], p['white'], p['sharpen'])
    crop = _box_px(p['crop'], W, H) if p['crop'] else (0, 0, W, H)
    if p['cutout'] and mask is not None:
        m = np.asarray(mask_image(mask, (W, H)), np.float32) / 255
        if p['soft'] > 0:
            # soft 100 = blur sigma of 2.5 % of the longer side of the crop
            side = max(crop[2] - crop[0], crop[3] - crop[1])
            sigma = p['soft'] / 100 * 0.025 * side
            if cv2 is not None:
                m = cv2.GaussianBlur(m, (0, 0), sigma)
            else:
                from scipy.ndimage import gaussian_filter
                m = gaussian_filter(m, sigma)
        elif cv2 is not None:   # no soft edge: just smooth the jaggies
            m = cv2.GaussianBlur(m, (0, 0), max(0.6, 0.0015 * max(W, H)))
        g = g * m + (1 - m)    # masked-out areas become white
    out = Image.fromarray((g * 255 + 0.5).astype(np.uint8), 'L')
    return out.crop(crop)


def prepare_rgb(im, prep, mask=None):
    """Like prepare, in colour (for colour layers): each channel gets the same tone,
    levels, sharpening, cut-out and crop."""
    return Image.merge('RGB', [prepare(ch, prep, mask) for ch in im.convert('RGB').split()])


FACE_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models',
                          'face_detection_yunet_2023mar.onnx')


def face_detector_status():
    """'' when faces can be found, otherwise why not (for the window)."""
    if cv2 is None:
        return 'Face-aware detail needs opencv-python.'
    if hasattr(cv2, 'CascadeClassifier') or (hasattr(cv2, 'FaceDetectorYN') and os.path.isfile(FACE_MODEL)):
        return ''
    return ('Face-aware detail needs the face model file ' + os.path.basename(FACE_MODEL)
            + ' in the models folder (OpenCV 5 has no built-in face finder).')


def find_faces(im, max_side=900):
    """Faces in an oriented picture, as boxes (x0, y0, x1, y1) in fractions, largest first.
    OpenCV 4: its built-in Haar face finder. OpenCV 5: the YuNet model in models/.
    [] when there is no detector (see face_detector_status) or no face."""
    if face_detector_status():
        return []
    small = shrink(im.convert('RGB'), max_side)
    w, h = small.size
    if hasattr(cv2, 'CascadeClassifier'):
        det = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades,
                                                 'haarcascade_frontalface_default.xml'))
        g = cv2.equalizeHist(np.asarray(small.convert('L'), np.uint8))
        found = det.detectMultiScale(g, scaleFactor=1.1, minNeighbors=6,
                                     minSize=(max(24, w // 25), max(24, w // 25)))
        found = np.asarray(found, float).reshape(-1, 4)
    else:
        det = cv2.FaceDetectorYN.create(FACE_MODEL, '', (w, h), 0.8, 0.3, 50)
        _, found = det.detect(cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2BGR))
        found = np.zeros((0, 4)) if found is None else np.asarray(found)[:, :4]
    boxes = [(max(0.0, x / w), max(0.0, y / h), min(1.0, (x + bw) / w), min(1.0, (y + bh) / h))
             for x, y, bw, bh in found.tolist()]
    return sorted(boxes, key=lambda b: -(b[2] - b[0]) * (b[3] - b[1]))


FACE_CROP_HEIGHT = 2.6     # auto-crop: crop height in face heights (head and shoulders)
FACE_CROP_EYE = 0.42       # auto-crop: the face centre sits this far down the crop
SUBJECT_PAD = 0.06         # auto-crop to a cut-out: room round the subject, per side


def drawing_aspect(s):
    """Width / height of the area the drawing fills on the paper (paper minus margins)."""
    s = {**DEFAULTS, **s}
    pw, ph = paper_size(s)
    m = content_margin(s)
    return max(pw - 2 * m, 1.0) / max(ph - 2 * m, 1.0)


def mask_box(mask, thresh=0.5):
    """Bounding box (x0, y0, x1, y1) in fractions of the kept part of a cut-out mask, or None."""
    m = np.asarray(mask, np.float32)
    ys, xs = np.nonzero(m > thresh * (255 if m.max() > 1 else 1))
    if not len(xs):
        return None
    H, W = m.shape
    return xs.min() / W, ys.min() / H, (xs.max() + 1) / W, (ys.max() + 1) / H


def auto_crop(box, W, H, aspect, face=True):
    """Crop (fractions) with the shape of the drawing area (aspect = width / height) round a
    subject box (fractions of a W x H picture). face=True frames head and shoulders with the
    face a bit above the middle; face=False fits the whole box with a little room. The crop is
    shrunk and moved as needed to stay inside the picture."""
    x0, y0, x1, y1 = box[0] * W, box[1] * H, box[2] * W, box[3] * H
    bw, bh = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if face:
        h = bh * FACE_CROP_HEIGHT
        w = h * aspect
        top = cy - FACE_CROP_EYE * h
    else:
        w, h = bw * (1 + 2 * SUBJECT_PAD), bh * (1 + 2 * SUBJECT_PAD)
        if w / h > aspect:
            h = w / aspect
        else:
            w = h * aspect
        top = cy - h / 2
    k = min(1.0, W / w, H / h)                     # too big for the picture: shrink, keep the shape
    w, h = w * k, h * k
    top = cy - (cy - top) * k
    left = min(max(cx - w / 2, 0.0), W - w)
    top = min(max(top, 0.0), H - h)
    return left / W, top / H, (left + w) / W, (top + h) / H


def blank_page(s, long_side=2000):
    """A white RGB picture with the shape of the drawing area, for the pattern-art styles."""
    aspect = drawing_aspect(s)
    w, h = (long_side, round(long_side / aspect)) if aspect >= 1 else (round(long_side * aspect), long_side)
    return Image.new('RGB', (max(1, w), max(1, h)), 'white')


def prepare_detail(im, prep, max_side=600):
    """Dot-density factor map for the prepared picture (same crop), from the detail brushes
    ('more' / 'less' / 'none' strokes) and, with face_detail on, the face boxes. 1 = as the
    tone says. Returns a float32 array, or None when nothing changes the detail."""
    p = {**PREP_DEFAULTS, **(prep or {})}
    strokes = [st for st in p['strokes'] if st[0] in DETAIL_FACTORS]
    faces = p['faces'] if p['face_detail'] else []
    if not strokes and not faces:
        return None
    W, H = im.size
    k = min(1.0, max_side / max(W, H))
    w, h = max(1, round(W * k)), max(1, round(H * k))
    side = max(w, h)
    face = np.ones((h, w), np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    for x0, y0, x1, y1 in faces:
        # an ellipse a bit larger than the box (detectors cut off the forehead and chin)
        cx, cy = (x0 + x1) / 2 * w, (y0 + y1) / 2 * h
        rx, ry = (x1 - x0) / 2 * w * 1.15, (y1 - y0) / 2 * h * 1.35
        inside = ((xx - cx) / max(rx, 1)) ** 2 + ((yy - cy) / max(ry, 1)) ** 2 <= 1
        face[inside] = FACE_BOOST
    paint = Image.new('F', (w, h), 1.0)
    d = ImageDraw.Draw(paint)
    for kind, rad, pts in strokes:                  # later strokes paint over earlier ones
        val = DETAIL_FACTORS[kind]
        r = max(1, int(rad * side))
        pp = [(x * w, y * h) for x, y in pts]
        for x, y in pp:
            d.ellipse((x - r, y - r, x + r, y + r), fill=val)
        if len(pp) >= 2:
            d.line(pp, fill=val, width=2 * r)
    paint = np.asarray(paint, np.float32)
    sigma = max(0.8, 0.006 * side)                  # soft edges, no visible seam in the dots
    out = gaussian_filter(face, sigma * 3) * gaussian_filter(paint, sigma)
    out[paint == 0] = 0                             # 'no detail' stays exactly white
    x0, y0, x1, y1 = _box_px(p['crop'], w, h) if p['crop'] else (0, 0, w, h)
    return out[y0:y1, x0:x1]


REGION_KIND = 'style2'      # brush strokes of this kind mark where the second style goes
REGION_MIN_SHARE = 0.02     # a region with less of the picture's ink than this is ignored


def prepare_region(im, prep, max_side=600):
    """Map (same crop as prepare) that is 1 where the second-style brush painted, else 0, or
    None when there are no such strokes."""
    p = {**PREP_DEFAULTS, **(prep or {})}
    strokes = [st for st in p['strokes'] if st[0] == REGION_KIND]
    if not strokes:
        return None
    W, H = im.size
    k = min(1.0, max_side / max(W, H))
    w, h = max(1, round(W * k)), max(1, round(H * k))
    side = max(w, h)
    paint = Image.new('L', (w, h), 0)
    d = ImageDraw.Draw(paint)
    for _, rad, pts in strokes:
        r = max(1, int(rad * side))
        pp = [(x * w, y * h) for x, y in pts]
        for x, y in pp:
            d.ellipse((x - r, y - r, x + r, y + r), fill=255)
        if len(pp) >= 2:
            d.line(pp, fill=255, width=2 * r)
    out = np.asarray(paint, np.float32) / 255
    x0, y0, x1, y1 = _box_px(p['crop'], w, h) if p['crop'] else (0, 0, w, h)
    return out[y0:y1, x0:x1]


def split_region(dens, region):
    """(density outside the region, density inside it): region resized to dens, split at 0.5."""
    H, W = dens.shape
    m = np.asarray(Image.fromarray(np.asarray(region, np.float32), 'F').resize(
        (W, H), Image.Resampling.BILINEAR)) >= 0.5
    return np.where(m, 0, dens), np.where(m, dens, 0)


def join_lines(a, ja, b, jb, spacing):
    """One line: a, then b, each turned round as needed so the move between them is the
    shortest of the four ways. That move is a jump when longer than 3 dot spacings."""
    ja, jb = np.asarray(ja, bool), np.asarray(jb, bool)
    best = None
    for ra in (False, True):
        for rb in (False, True):
            d = float(np.linalg.norm((b[-1] if rb else b[0]) - (a[0] if ra else a[-1])))
            if best is None or d < best[0] - 1e-9:
                best = (d, ra, rb)
    d, ra, rb = best
    if ra:
        a, ja = a[::-1], ja[::-1]
    if rb:
        b, jb = b[::-1], jb[::-1]
    return np.r_[a, b], np.r_[ja, d > 3 * spacing, jb]


def apply_detail(dens, detail):
    """dens scaled by a prepare_detail map (resized to fit), capped at 1."""
    if detail is None:
        return dens
    H, W = dens.shape
    f = np.asarray(Image.fromarray(np.asarray(detail, np.float32), 'F').resize((W, H), Image.Resampling.BILINEAR))
    return np.clip(dens * f, 0, None) / max(1.0, float(f.max()))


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


# =========================================================================== paper & board
def paper_size(s):
    if s['paper'] == 'Custom':
        w, h = float(s['custom_w']), float(s['custom_h'])
    else:
        w, h = PAPERS[s['paper']]
    if s['orientation'] == 'landscape':
        return max(w, h), min(w, h)
    return min(w, h), max(w, h)


def content_margin(s):
    """Margin round the drawing: the paper margin, or more when a border frame is on."""
    return borders.content_margin(s.get('border', 'off'), s['margin'], s.get('border_gap', 5.0))


def border_box(s, rect):
    """Frame rectangle (x0, y0, x1, y1) in paper mm: round the picture's rectangle `rect` on
    the paper, the gap (plus the frame pattern's depth) away, never nearer the paper edge
    than the inset. Hugging the picture keeps the move from the frame into the drawing short."""
    pw, ph = paper_size(s)
    i = borders.inset(s['margin'])
    d = float(s['border_gap']) + borders.DEPTH.get(s['border'], 0.0)
    x0, y0, x1, y1 = rect
    return max(i, x0 - d), max(i, y0 - d), min(pw - i, x1 + d), min(ph - i, y1 + d)


def fit_params(img_w, img_h, s):
    """Scale and offset that fit an image of img_w x img_h px on the paper (centred)."""
    pw, ph = paper_size(s)
    m = content_margin(s)
    aw, ah = pw - 2 * m, ph - 2 * m
    if aw <= 0 or ah <= 0:
        raise ValueError('The margin (and border) is too big for this paper.')
    sc = min(aw / img_w, ah / img_h)
    return sc, (pw - img_w * sc) / 2, (ph - img_h * sc) / 2


def paper_to_work(P, s):
    """Paper mm (origin top-left, Y down) -> G-code coordinates (same as vpype translate)."""
    pw, _ = paper_size(s)
    return P + [float(s['paper_center_x']) - pw / 2, float(s['paper_top_y'])]


def work_to_machine(P, s):
    return MachineConfig.from_settings(s).work_to_machine(P)


def suggest_stipples(s, aspect):
    """Dots for about the same look as the 30k cat on A4 with a 0.1 mm pen.
    aspect = image width / height."""
    pw, ph = paper_size(s)
    m = content_margin({**DEFAULTS, **s})
    aw, ah = max(pw - 2 * m, 1), max(ph - 2 * m, 1)
    w = min(aw, ah * aspect)
    area = w * (w / aspect)
    n = REF_STIPPLES * area / REF_AREA * (REF_PEN / max(float(s['pen_mm']), 0.01)) ** 2
    return int(min(150000, max(3000, round(n / 1000) * 1000)))


def check_area(P_work, s):
    """Compare every point with the firmware's drawing area. Returns (errors, warnings)."""
    return MachineConfig.from_settings(s).check_area(P_work)


def _endpoint(pts, where, W, H, s):
    """Index of the dot to fix as the start or end of the line (an ENDPOINTS key),
    or None for 'auto'. pts are in pixels of a W x H image."""
    target = _endpoint_target(pts, where, W, H, s)
    if target is None:
        return None
    return int(np.argmin(np.linalg.norm(pts - target, axis=1)))


def orient_line(path, jumps, where_start, where_end, W, H, s):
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


def _endpoint_target(pts, where, W, H, s):
    """The pixel point a fixed start / end should be near (an ENDPOINTS key), None for 'auto'."""
    if where in (None, 'auto'):
        return None
    lo, hi = pts.min(0), pts.max(0)
    mid = (lo + hi) / 2
    if where == 'home':
        sc, ox, oy = fit_params(W, H, s)
        pw, _ = paper_size(s)
        home_paper = np.array([pw / 2 - float(s['paper_center_x']), -float(s['paper_top_y'])])
        target = (home_paper - [ox, oy]) / sc
    else:
        target = {'bottom': [mid[0], hi[1]], 'top': [mid[0], lo[1]],
                  'left': [lo[0], mid[1]], 'right': [hi[0], mid[1]]}[where]
    return np.asarray(target, float)


# =========================================================================== compute / export
def style_inputs(gray, dens, n, gens, s, stage, cancel):
    """The StyleInputs a line style plugin gets (see style_registry.py)."""
    H, W = dens.shape

    def stipple_fn(dots):
        if (dens > 0).sum() < dots * 4:
            raise ValueError('The image has too little dark area for that many dots. '
                             'Lower the stipples or the white cutoff.')
        return stipple(dens, dots, gens, stage(0.03, 0.88, 'Step 2 of 3 - placing dots'), cancel)

    def tsp_fn(pts, style='flowing', fixed_ends=True):
        st = _endpoint(pts, s['start_at'], W, H, s) if fixed_ends else None
        en = _endpoint(pts, s['end_at'], W, H, s) if fixed_ends else None
        return tsp_path(pts, stage(0.88, 0.97, 'Step 3 of 3 - finding the line'), cancel, st, en,
                        style=style)

    def check_cancel():
        if cancel is not None and cancel.is_set():
            raise Cancelled()

    return style_registry.StyleInputs(
        dens=dens, n=n, settings=s,
        gray_px=lambda: np.asarray(gray.resize((W, H), Image.Resampling.LANCZOS), np.uint8),
        stipple=stipple_fn, tsp=tsp_fn, jump_mask=jump_mask,
        endpoint=lambda pts, where: _endpoint(pts, where, W, H, s),
        progress=stage(0.5, 0.97, 'Step 2 of 3 - drawing the line'),
        cancel=cancel, check_cancel=check_cancel)


def compute(gray, s, progress=_noop, cancel=None, quick=False, log=_noop, detail_map=None,
            region_map=None):
    """The line for a prepared PIL 'L' image: stipple + TSP (flowing, classic, circles) or a
    line pattern (spiral, squiggle). Returns {'path_px': the line in pixels, 'tone': darkness
    at each point, 'W', 'H': working size, 'stipples': dots (detail) used,
    'compute_settings': the settings that shaped the line}."""
    s = {**DEFAULTS, **s}
    n = int(s['stipples'])
    if quick == 'draft':     # while a slider moves: about a tenth of a second
        res, n, gens = DRAFT_RES, max(DRAFT_MIN_DOTS, min(DRAFT_MAX_DOTS, n // 20)), DRAFT_GENERATIONS
    elif quick:   # a fifth of the dots, within limits
        res, n, gens = QUICK_RES, max(QUICK_MIN_DOTS, min(QUICK_MAX_DOTS, n // 5)), QUICK_GENERATIONS
    else:       # working width grows with the dots, 2000..2800 px
        res, gens = int(min(2800, max(2000, math.sqrt(n * 130)))), int(s['generations'])

    def stage(a, b, label):
        return lambda f, t: progress(a + (b - a) * f, f'{label}: {t}')

    style = style_registry.get(s['line_style'])
    progress(0.0, 'Step 1 of 3 - reading the image')
    dens = apply_detail(density(gray, res, s, log, mm_per_px_at(gray, res, s)), detail_map)
    H, W = dens.shape
    two = region_map is not None and s['line_style2'] not in ('none', s['line_style'])
    parts = [(style, dens, n)]
    if two:
        style2 = style_registry.get(s['line_style2'])
        d1, d2 = split_region(dens, region_map)
        share = float(d2.sum()) / max(float(dens.sum()), 1e-12)
        if REGION_MIN_SHARE <= share <= 1 - REGION_MIN_SHARE:
            n2 = max(100, round(n * share))
            parts = [(style, d1, max(100, n - n2)), (style2, d2, n2)]
        elif share > 1 - REGION_MIN_SHARE:
            parts = [(style2, dens, n)]
    lines = []
    for i, (st, d, k) in enumerate(parts):
        si = {**s, 'skip_white': True} if len(parts) > 1 else s   # stay in its own region
        sub = stage if len(parts) == 1 else (
            lambda a, b, label, i=i: stage(a + (b - a) * i / 2, a + (b - a) * (i + 1) / 2, label))
        inputs = style_inputs(gray, d, k, gens, si, sub, cancel)
        if st.kind == 'pattern':
            progress(0.5 * (1 + i / len(parts)), 'Step 2 of 3 - drawing the line')
        lines.append(style_registry.finish(*st.make(inputs)))
    path, jumps = lines[0]
    if len(lines) > 1:
        path, jumps = join_lines(path, jumps, *lines[1], math.sqrt(W * H / max(n, 1)))
    # the TSP route already fixes its ends; other lines (patterns, chained styles) turn round
    path, jumps = orient_line(path, jumps, s['start_at'], s['end_at'], W, H, s)
    keys = ['stipples', 'generations', 'gamma', 'white_cutoff', 'detail', 'max_dark', 'start_at', 'pens',
            'end_at', 'line_style', 'tone_model'] + (['pen_mm'] if s['tone_model'] == 'ink' else []) \
        + (['skip_white'] if style.kind == 'pattern' else []) + (['line_style2'] if two else [])
    return {'path_px': path, 'tone': point_tone(dens, path, n), 'jumps': jumps, 'W': W, 'H': H,
            'stipples': n, 'compute_settings': {k: s[k] for k in keys},
            'detail_map': detail_map is not None, 'region_map': two}


def point_tone(dens, P, n):
    """Darkness 0..1 around each point of the line: the density map blurred over a few dot
    spacings, so the speed changes gently."""
    spacing = math.sqrt(max(int((dens > 0).sum()), 1) / max(n, 1))
    blur = gaussian_filter(dens.astype(np.float32), sigma=max(1.0, 2 * spacing))
    blur /= max(float(blur.max()), 1e-12)
    H, W = dens.shape
    xi = np.clip(P[:, 0].astype(int), 0, W - 1)
    yi = np.clip(P[:, 1].astype(int), 0, H - 1)
    return blur[yi, xi].astype(np.float64)


def point_feeds(tone, s):
    """F for each point: s['feed'] in white areas down to s['feed_dark'] in the darkest,
    rounded to FEED_STEP. The speed only changes when the target is at least two steps away,
    so the G-code does not flicker between two values. None when both feeds are the same."""
    f0, f1 = float(s['feed']), float(s['feed_dark'])
    if tone is None or abs(f0 - f1) < 1e-9:
        return None
    want = (f0 + (f1 - f0) * np.clip(tone, 0, 1)).tolist()
    out, cur = [], round(want[0] / FEED_STEP) * FEED_STEP
    for w in want:
        if abs(w - cur) >= 2 * FEED_STEP:
            cur = round(w / FEED_STEP) * FEED_STEP
        out.append(max(cur, FEED_STEP))
    return np.array(out)


def render(P_paper, pw, ph, pen_mm=0.1, px_per_mm=10, tone_from=None):
    """Draw the line as the pen would. tone_from=(full dots, quick dots) thickens the
    line of a quick preview so its overall tone matches the full drawing."""
    w = pen_mm * px_per_mm
    if tone_from:
        w *= math.sqrt(tone_from[0] / max(tone_from[1], 1))
    img = Image.new('L', (int(round(pw * px_per_mm)), int(round(ph * px_per_mm))), 255)
    ImageDraw.Draw(img).line([tuple(p) for p in P_paper * px_per_mm], fill=0,
                             width=max(1, int(round(w))))
    return img


def render_true(P_paper, pw, ph, pen_mm=0.1, px_per_mm=4, max_side=9000):
    """The drawing at its real pen width even when the pen is thinner than a pixel: drawn
    several times larger, then shrunk, so thin lines become the right shade of grey."""
    ss = max(2, math.ceil(3 / max(pen_mm * px_per_mm, 1e-6)))       # pen at least 3 px when big
    ss = max(1, min(ss, int(max_side / (max(pw, ph) * px_per_mm))))
    big = render(P_paper, pw, ph, pen_mm, px_per_mm * ss)
    return big.resize((int(round(pw * px_per_mm)), int(round(ph * px_per_mm))), Image.Resampling.BOX)


def picture_on_paper(gray, s, px_per_mm=4):
    """The prepared picture placed on the paper exactly where the drawing goes."""
    s = {**DEFAULTS, **s}
    pw, ph = paper_size(s)
    sc, ox, oy = fit_params(gray.width, gray.height, s)
    out = Image.new('L', (int(round(pw * px_per_mm)), int(round(ph * px_per_mm))), 255)
    size = (max(1, round(gray.width * sc * px_per_mm)), max(1, round(gray.height * sc * px_per_mm)))
    out.paste(gray.convert('L').resize(size, Image.Resampling.LANCZOS),
              (round(ox * px_per_mm), round(oy * px_per_mm)))
    return out


def quick_image(gray, s, cancel=None, level=True, detail_map=None, px_per_mm=4, region_map=None):
    """Rough preview of the drawing on its paper: (image, dots used). level True = quick,
    'draft' = draft (see compute)."""
    comp = compute(gray, s, cancel=cancel, quick=level, detail_map=detail_map, region_map=region_map)
    pl = place(comp, s)
    pw, ph = pl['paper']
    img = render(pl['P_paper'], pw, ph, s['pen_mm'], px_per_mm=px_per_mm,
                 tone_from=(s['stipples'], comp['stipples']))
    return mark_jumps(img, pl['jump_segments'], px_per_mm, s['pen_mm']), comp['stipples']


TUNE_GAMMA = (0.6, 0.8, 1.0, 1.25, 1.6)      # tried around the current gamma
TUNE_CUTOFF = (0.0, 0.05, 0.12)
TUNE_PX_PER_MM = 2
TUNE_BLUR_MM = 1.5          # compare tone, not single lines: both blurred like seen from a step back


def tune_score(gray, comp, s):
    """How badly the drawing's tone pattern matches the picture's: 1 - correlation of their
    darkness (0 = perfect, 1 = unrelated), both blurred by TUNE_BLUR_MM, over the picture area.
    A pen line can rarely get as dark as a photo, so the pattern counts, not the absolute grey.
    The drawing is rendered at the pen width, thickened for a quick preview's fewer dots."""
    pl = place(comp, s)
    pw, ph = pl['paper']
    pen = float(s['pen_mm']) * math.sqrt(int(s['stipples']) / max(comp['stipples'], 1))
    drawn = np.asarray(render_true(pl['P_paper'], pw, ph, pen, TUNE_PX_PER_MM), np.float32) / 255
    want = np.asarray(picture_on_paper(gray, s, TUNE_PX_PER_MM), np.float32) / 255
    sig = TUNE_BLUR_MM * TUNE_PX_PER_MM
    sc, ox, oy = fit_params(gray.width, gray.height, s)
    k = TUNE_PX_PER_MM
    y0, x0 = int(oy * k), int(ox * k)
    y1, x1 = int((oy + gray.height * sc) * k), int((ox + gray.width * sc) * k)
    a = gaussian_filter(1 - drawn, sig)[y0:y1, x0:x1].ravel()
    b = gaussian_filter(1 - want, sig)[y0:y1, x0:x1].ravel()
    if a.std() < 1e-9 or b.std() < 1e-9:
        return 1.0
    return float(1 - np.corrcoef(a, b)[0, 1])


def auto_tune(gray, s, cancel=None, progress=_noop, detail_map=None, region_map=None, workers=4):
    """Try contrast (gamma) and white cutoff values around the current ones as quick previews and
    pick the pair whose drawing matches the picture's tone best (tune_score). Returns
    ({'gamma': g, 'white_cutoff': c}, [(score, gamma, cutoff), ...] best first)."""
    from concurrent.futures import ThreadPoolExecutor
    s = {**DEFAULTS, **s}
    if s['tone_model'] != 'gamma':
        raise ValueError('Auto-tune sets the contrast (gamma): choose the gamma tone curve first.')
    g0 = float(s['gamma'])
    gammas = sorted({round(min(6.0, max(0.8, g0 * f)), 2) for f in TUNE_GAMMA})
    tries = [(g, c) for g in gammas for c in TUNE_CUTOFF]
    done = [0]

    def one(gc):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        t = {**s, 'gamma': gc[0], 'white_cutoff': gc[1]}
        comp = compute(gray, t, cancel=cancel, quick=True, detail_map=detail_map, region_map=region_map)
        score = tune_score(gray, comp, t)
        done[0] += 1
        progress(done[0] / len(tries), f'Auto-tune: {done[0]} of {len(tries)} tried')
        return score, gc[0], gc[1]

    with ThreadPoolExecutor(max_workers=workers) as ex:
        table = sorted(ex.map(one, tries))
    best = table[0]
    return {'gamma': best[1], 'white_cutoff': best[2]}, table


VARIANT_KINDS = {'style': 'Line styles', 'gamma': 'Contrast (gamma)', 'smooth': 'Corner rounding'}


def variants(s, kind):
    """[(field, value, settings)] to compare side by side: every line style, or the current
    gamma / rounding and its neighbours. The current value is always one of them."""
    if kind == 'style':
        field, vals = 'line_style', list(LINE_STYLES)
    elif kind == 'gamma':
        if s.get('tone_model', 'gamma') != 'gamma':
            raise ValueError('Contrast variants need the gamma tone model (Drawing tab).')
        g = float(s['gamma'])
        field = 'gamma'
        vals = sorted({round(max(0.3, min(6.0, g * f)), 2) for f in (0.5, 0.7, 0.85, 1, 1.2, 1.5)})
    elif kind == 'smooth':
        field, vals = 'smooth', list(SMOOTH_LABELS.values())
    else:
        raise ValueError(f'Unknown kind of variants: {kind}')
    return [(field, val, {**s, field: val}) for val in vals]


def mark_jumps(img, segments, px_per_mm, pen_mm=0.1):
    """Copy of a rendered drawing with the long jumps drawn over it in red."""
    out = img.convert('RGB')
    d = ImageDraw.Draw(out)
    w = max(3, int(round(pen_mm * px_per_mm * 3)))
    for a, b in np.asarray(segments) * px_per_mm:
        d.line([tuple(a), tuple(b)], fill=(220, 0, 40), width=w)
    return out


def _gcode_start(P_work, s, feeds=None):
    """The points the G-code draws (rounded to 0.01 mm, repeats dropped), their feeds, which
    input points were kept, and the header lines. Shared by gcode_lines and
    gcode_line_numbers so the plot simulator's line numbers always match the file."""
    R = np.round(P_work, 2)
    keep = np.r_[True, np.any(np.diff(R, axis=0) != 0, axis=1)]
    R = R[keep]
    F = None if feeds is None else np.asarray(feeds)[keep]
    head = ['G21', 'G90', f'G1 F{float(s["feed"] if F is None else F[0]):.0f}']
    if s.get('pause_before', DEFAULTS['pause_before']):
        head += [f'G0 X{R[0, 0]:.2f} Y{R[0, 1]:.2f}', 'M0']
    return R, F, keep, head


def gcode_lines(P_work, s, feeds=None):
    """Same format as the vpype no_lift / no_lift_pause profiles, without comments
    (keeps GRBL 0.9j happy). feeds: optional F per point (speed by area); a line gets an F
    word only where the speed changes."""
    R, F, keep, out = _gcode_start(P_work, s, feeds)
    if F is None:
        out += [f'G1 X{x:.2f} Y{y:.2f}' for x, y in R]
    else:
        last = F[0]
        for (x, y), f in zip(R.tolist(), F.tolist()):
            if f != last:
                out.append(f'G1 X{x:.2f} Y{y:.2f} F{f:.0f}')
                last = f
            else:
                out.append(f'G1 X{x:.2f} Y{y:.2f}')
    if s['home_at_end']:
        out += ['M0', 'G0 X0.00 Y0.00']
    out.append('M2')
    return out


def gcode_line_numbers(P_work, s):
    """For each point of the line, the number (from 1) of the G-code line that draws it, as
    gcode_lines writes the file (points that round to the previous one share its line)."""
    _, _, keep, head = _gcode_start(P_work, s)
    return len(head) + np.cumsum(keep)


def write_text_atomic(path, text):
    """Write a UTF-8 text file so that `path` is either the old file or the whole new one,
    never a half-written file (CNCjs lists whatever is in the G-code folder). The temporary
    file starts with a dot so that it does not look like a drawing while it is written."""
    folder, base = os.path.split(path)
    part = os.path.join(folder, '.' + base + '.part')
    try:
        with open(part, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise


def write_svg(path, P, pw, ph, pen_mm):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{pw:.3f}mm" height="{ph:.3f}mm" '
                f'viewBox="0 0 {pw:.3f} {ph:.3f}">\n'
                f'<polyline fill="none" stroke="black" stroke-width="{pen_mm}" points="')
        f.write(' '.join(f'{x:.3f},{y:.3f}' for x, y in P))
        f.write('"/>\n</svg>\n')


def place(comp, s):
    """Fit a computed path on the paper and board. Fast - use it to re-place without recomputing."""
    s = {**DEFAULTS, **s}
    pw, ph = paper_size(s)
    sc, ox, oy = fit_params(comp['W'], comp['H'], s)
    P_raw = comp['path_px'] * sc + [ox, oy]
    jumps = comp['jumps'] if 'jumps' in comp else jump_mask(P_raw)
    tone = comp.get('tone')
    rect = (ox, oy, ox + comp['W'] * sc, oy + comp['H'] * sc)
    frame = borders.border_line(border_box(s, rect), s['border'], P_raw[0])
    if frame is not None:       # round the frame first, then one move into the drawing
        P_raw = np.r_[frame, P_raw]
        jumps = np.r_[np.zeros(len(frame) - 1, bool), True, np.asarray(jumps, bool)]
        if tone is not None:
            tone = np.r_[np.zeros(len(frame)), tone]
    if tone is not None:
        sm = smooth_line(np.c_[P_raw, tone], s['smooth'])
        P_paper, tone = sm[:, :2], sm[:, 2]
    else:
        P_paper = smooth_line(P_raw, s['smooth'])
    feeds = point_feeds(tone, s)
    P_work = paper_to_work(P_paper, s)
    errors, warns = check_area(P_work, s)
    seg = np.linalg.norm(np.diff(P_paper, axis=0), axis=1)
    size = P_paper.max(0) - P_paper.min(0)
    info = {
        'drawing_size_mm': f'{size[0]:.0f} x {size[1]:.0f}',
        'paper_mm': f'{pw:.0f} x {ph:.0f} ({s["paper"]} {s["orientation"]})',
        'stipples': comp['stipples'],
        'line_length_m': round(float(seg.sum()) / 1000, 1),
        'longest_jump_mm': round(float(seg.max()), 1) if len(seg) else 0,
        'long_jumps': int(jumps.sum()),
        'long_jumps_m': round(float(np.linalg.norm(np.diff(P_raw, axis=0), axis=1)[jumps].sum()) / 1000, 2),
        'estimated_plot_min': round(plot_minutes(P_paper, float(s['feed']) if feeds is None else feeds,
                                                 float(s['accel']), float(s['jdev']))),
        'gcode_x_range': f'{P_work[:, 0].min():.1f} .. {P_work[:, 0].max():.1f}',
        'gcode_y_range': f'{P_work[:, 1].min():.1f} .. {P_work[:, 1].max():.1f}',
        'start_point': f'X{P_work[0, 0]:.1f} Y{P_work[0, 1]:.1f}',
        'end_point': f'X{P_work[-1, 0]:.1f} Y{P_work[-1, 1]:.1f}',
        'area_errors': errors,
        'area_warnings': warns,
    }
    jump_segments = np.stack([P_raw[:-1][jumps], P_raw[1:][jumps]], 1)
    return {'P_paper': P_paper, 'P_work': P_work, 'paper': (pw, ph), 'info': info,
            'jump_segments': jump_segments, 'feeds': feeds}


def output_dirs(s):
    """(other files folder, G-code folder). Raises ValueError if one does not exist."""
    s = {**DEFAULTS, **s}
    src_dir = os.path.dirname(os.path.abspath(s['image'])) if s['image'] else os.getcwd()
    out_dir = s['out_dir'].strip() or src_dir
    gc_dir = s['gcode_dir'].strip() or out_dir
    for folder in (out_dir, gc_dir):
        if not os.path.isdir(folder):
            raise ValueError(f'Folder not found: {folder}')
    return out_dir, gc_dir


def parse_number(raw, kind=float):
    """Number typed by a person: '0,1' and '0.1' both work; for whole numbers '30 000',
    '30,000' and '30.000' all mean 30000. Raises ValueError for empty or non-finite input."""
    t = str(raw).strip().replace('\u00a0', '').replace(' ', '')
    if not t:
        raise ValueError('a number field is empty')
    if kind is int and re.fullmatch(r'\d{1,3}([.,]\d{3})+', t):
        t = t.replace(',', '').replace('.', '')
    try:
        v = float(t.replace(',', '.'))
    except ValueError:
        raise ValueError(f'"{raw}" is not a number') from None
    if not math.isfinite(v):
        raise ValueError(f'"{raw}" is not a usable number')
    return int(round(v)) if kind is int else v


def check_settings(s):
    """Plain-language problems with the settings (empty list = fine)."""
    s = {**DEFAULTS, **s}
    problems = []
    if not 1000 <= s['stipples'] <= 200000:
        problems.append('Stipples must be between 1,000 and 200,000.')
    if not 1 <= s['generations'] <= 500:
        problems.append('Generations must be between 1 and 500.')
    if not 0 < s['pen_mm'] <= 5:
        problems.append('Pen width must be between 0 and 5 mm.')
    if not 0 < s['gamma'] <= 10:
        problems.append('Contrast (gamma) must be between 0 and 10.')
    if not 0 <= s['white_cutoff'] < 1:
        problems.append('White cutoff must be from 0 to just below 1.')
    if not 0 < s['max_dark'] <= 1:
        problems.append('Darkness limit must be above 0 and at most 1.')
    if s['feed'] <= 0 or s['feed_dark'] <= 0:
        problems.append('Feeds must be above 0.')
    if s['tone_model'] not in TONE_LABELS.values():
        problems.append('Tone curve must be gamma or ink.')
    problems += MachineConfig.from_settings(s).problems()
    if s['smooth'] not in SMOOTH_LABELS.values():
        problems.append('Smooth curves must be off, light or strong.')
    if s['line_style'] not in LINE_STYLES:
        problems.append('Line style must be one of: ' + ', '.join(LINE_STYLES) + '.')
    if s['line_style2'] != 'none' and s['line_style2'] not in LINE_STYLES:
        problems.append('Second line style must be none or one of: ' + ', '.join(LINE_STYLES) + '.')
    if s['margin'] < 0:
        problems.append('The margin cannot be negative.')
    try:
        colour.parse_pens(s['pens'])
    except ValueError as e:
        problems.append(str(e))
    if s['border'] not in borders.DEPTH:
        problems.append('Border must be one of: ' + ', '.join(borders.DEPTH) + '.')
    if not 0 <= s['border_gap'] <= 50:
        problems.append('The gap between border and drawing must be 0 to 50 mm.')
    if s['paper'] == 'Custom' and (s['custom_w'] <= 0 or s['custom_h'] <= 0):
        problems.append('Custom paper width and height must be above 0.')
    return problems


# =========================================================================== colour layers
def compute_layers(rgb, s, progress=_noop, cancel=None, quick=False, log=_noop, detail_map=None,
                   region_map=None):
    """One computed line per pen of s['pens'] for a prepared colour picture. The dots are
    shared out by how much ink each pen's layer carries; nearly empty layers are left out.
    Returns [comp, ...], each with 'pen' (name, rgb) and 'layer_gray' (its grey picture)."""
    s = {**DEFAULTS, **s}
    pens = colour.parse_pens(s['pens'])
    if not pens:
        raise ValueError('No pens given for colour layers.')
    greys = colour.layer_images(rgb, pens)
    shares = colour.ink_shares(greys, float(s['gamma']))
    used = [i for i, sh in enumerate(shares) if sh >= colour.MIN_LAYER_SHARE]
    if not used:
        raise ValueError('The picture has no ink in any of these pen colours.')
    out = []
    for j, i in enumerate(used):
        n = max(1000, int(round(int(s['stipples']) * shares[i] / sum(shares[k] for k in used))))
        a, b = j / len(used), (j + 1) / len(used)
        name = pens[i][0]
        comp = compute(greys[i], {**s, 'stipples': n},
                       lambda f, t, a=a, b=b, name=name: progress(a + (b - a) * f, f'Pen {name}: {t}'),
                       cancel, quick, log, detail_map, region_map)
        comp['pen'], comp['layer_gray'] = pens[i], greys[i]
        out.append(comp)
    return out


def layer_name(base, i, pen_name):
    return f'{base}_{i + 1}-{pen_name}'


def mix_render(placed, pens, pw, ph, pen_mm, px_per_mm=10):
    """The placed layers ([P_paper, ...]) drawn in their pen colours, mixed like inks."""
    greys = [render_true(P, pw, ph, pen_mm, px_per_mm) for P in placed]
    return colour.mix(greys, pens)


def export_layers(comps, s, prep=None, prepared=None):
    """Export every pen layer (its own .gcode, .svg, previews) plus NAME_colour.png, the layers
    mixed in their colours. Returns the first layer's result with 'layers' (every result),
    'colour_preview', the total line and time, and every layer's area errors; files has
    'gcode', 'gcode_2', ... in plotting order."""
    s = {**DEFAULTS, **s}
    base = s['name'].strip() or default_name(s, sum(c['stipples'] for c in comps))
    results = []
    for i, comp in enumerate(comps):
        r = export(comp, {**s, 'name': layer_name(base, i, comp['pen'][0])}, prep,
                   prepared if i == 0 else None)
        results.append(r)
    pw, ph = results[0]['paper']
    img = mix_render([r['P_paper'] for r in results], [c['pen'] for c in comps], pw, ph,
                     float(s['pen_mm']))
    out_dir, _ = output_dirs(s)
    files = {}
    for i, r in enumerate(results):
        if 'gcode' in r['files']:
            files['gcode' if i == 0 else f'gcode_{i + 1}'] = r['files']['gcode']
    files['preview'] = os.path.join(out_dir, base + '_colour.png')
    img.save(files['preview'])
    info = dict(results[0]['info'])
    info['area_errors'] = [f'{c["pen"][0]}: {e}' for c, r in zip(comps, results)
                           for e in r['info']['area_errors']]
    info['line_length_m'] = round(sum(r['info']['line_length_m'] for r in results), 1)
    info['estimated_plot_min'] = sum(r['info']['estimated_plot_min'] for r in results)
    info['stipples'] = sum(c['stipples'] for c in comps)
    info['pens'] = ', '.join(c['pen'][0] for c in comps)
    return {**results[0], 'info': info, 'files': files, 'layers': results, 'colour_preview': img,
            'gcode_refused': any(r['gcode_refused'] for r in results)}


def quick_colour_image(rgb, s, cancel=None, level=True, detail_map=None, px_per_mm=4, region_map=None):
    """Rough colour preview of the pen layers on their paper: (RGB image, dots used)."""
    comps = compute_layers(rgb, s, cancel=cancel, quick=level, detail_map=detail_map,
                           region_map=region_map)
    placed = [place(c, s) for c in comps]
    pw, ph = placed[0]['paper']
    greys = [render(pl['P_paper'], pw, ph, s['pen_mm'], px_per_mm,
                    tone_from=(s['stipples'] * 1.0, sum(c['stipples'] for c in comps)))
             for pl in placed]
    return colour.mix(greys, [c['pen'] for c in comps]), sum(c['stipples'] for c in comps)


def default_name(s, comp_stipples):
    base = os.path.splitext(os.path.basename(s['image'] or 'drawing'))[0]
    return f'{base}_tsp{round(comp_stipples / 1000)}k_{s["paper"]}'


def export(comp, s, prep=None, prepared=None):
    """Write svg, preview png, prepared image, settings txt and, last, the G-code. Returns the
    result dict. When the line leaves the firmware drawing area the G-code is NOT written
    (result['gcode_refused'] is True and files has no 'gcode'), so nothing unsafe reaches
    the CNCjs folder."""
    s = {**DEFAULTS, **s}
    pl = place(comp, s)
    name = s['name'].strip() or default_name(s, comp['stipples'])
    out_dir, gc_dir = output_dirs(s)
    pw, ph = pl['paper']
    gcode_path = os.path.join(gc_dir, name + '.gcode')
    files = {
        'svg': os.path.join(out_dir, name + '.svg'),
        'preview': os.path.join(out_dir, name + '_preview.png'),
        'settings': os.path.join(out_dir, name + '_settings.txt'),
    }
    write_svg(files['svg'], pl['P_paper'], pw, ph, float(s['pen_mm']))
    preview = render(pl['P_paper'], pw, ph, float(s['pen_mm']))
    preview.save(files['preview'])
    if prepared is not None:
        files['prepared'] = os.path.join(out_dir, name + '_prepared.png')
        prepared.save(files['prepared'])
    lines = [f'TSP art settings - {datetime.datetime.now():%Y-%m-%d %H:%M}', '', '[settings]']
    lines += [f'{k} = {s[k]}' for k in DEFAULTS]
    lines += ['', '[path computed with]'] + [f'{k} = {v}' for k, v in comp['compute_settings'].items()]
    if prep:
        lines += ['', '[image preparation]'] + [f'{k} = {v}' for k, v in prep.items() if k != 'strokes']
        lines.append(f'strokes = {len(prep.get("strokes", []))}')
    lines += ['', '[result]'] + [f'{k} = {v}' for k, v in pl['info'].items()]
    refused = bool(pl['info']['area_errors'])
    lines += ['', '[g-code]', f'{gcode_path} = ' + ('NOT WRITTEN (outside the drawing area)' if refused
                                                    else 'written')]
    with open(files['settings'], 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    if not refused:
        write_text_atomic(gcode_path, '\n'.join(gcode_lines(pl['P_work'], s, pl['feeds'])) + '\n')
        files = {'gcode': gcode_path, **files}
    return {**pl, 'files': files, 'preview_image': preview, 'gcode_refused': refused,
            'gcode_path': gcode_path}


# =========================================================================== CLI
def main():
    ap = argparse.ArgumentParser(description='Prepared image (white background) -> TSP drawing + G-code.')
    ap.add_argument('image')
    ap.add_argument('--stipples', '-n', type=int, default=DEFAULTS['stipples'])
    ap.add_argument('--paper', default=DEFAULTS['paper'], choices=list(PAPERS) + ['Custom'])
    ap.add_argument('--orientation', default=DEFAULTS['orientation'], choices=['portrait', 'landscape'])
    ap.add_argument('--margin', type=float, default=DEFAULTS['margin'])
    ap.add_argument('--pen', type=float, default=DEFAULTS['pen_mm'], help='pen width mm')
    ap.add_argument('--gamma', type=float, default=DEFAULTS['gamma'])
    ap.add_argument('--white-cutoff', type=float, default=DEFAULTS['white_cutoff'])
    ap.add_argument('--max-dark', type=float, default=DEFAULTS['max_dark'])
    ap.add_argument('--no-detail', action='store_true')
    ap.add_argument('--line-style', default=DEFAULTS['line_style'], choices=LINE_STYLES)
    ap.add_argument('--smooth', default=DEFAULTS['smooth'], choices=list(SMOOTH_LABELS.values()))
    ap.add_argument('--start', default=DEFAULTS['start_at'], choices=sorted(set(ENDPOINTS.values())))
    ap.add_argument('--end', default=DEFAULTS['end_at'], choices=sorted(set(ENDPOINTS.values())))
    ap.add_argument('--out-dir', default='')
    ap.add_argument('--gcode-dir', default='')
    a = ap.parse_args()
    s = {**DEFAULTS, 'image': a.image, 'stipples': a.stipples, 'paper': a.paper,
         'orientation': a.orientation, 'margin': a.margin, 'pen_mm': a.pen, 'gamma': a.gamma,
         'white_cutoff': a.white_cutoff, 'max_dark': a.max_dark, 'detail': not a.no_detail,
         'start_at': a.start, 'end_at': a.end, 'line_style': a.line_style, 'smooth': a.smooth, 'out_dir': a.out_dir, 'gcode_dir': a.gcode_dir}
    t0 = time.time()
    last_print = 0.0

    def prog(f, txt):
        nonlocal last_print
        if time.time() - last_print > 0.5 or f >= 1:
            last_print = time.time()
            print(f'\r[{f * 100:5.1f}%] {txt}'.ljust(90), end='', flush=True)

    gray = prepare(load_photo(a.image), PREP_DEFAULTS)
    comp = compute(gray, s, prog, log=print)
    r = export(comp, s)
    print(f'\nDone in {(time.time() - t0) / 60:.1f} min')
    for k, v in r['info'].items():
        print(f'  {k}: {json.dumps(v) if isinstance(v, list) else v}')
    for v in r['files'].values():
        print('  ' + v)


if __name__ == '__main__':
    main()
