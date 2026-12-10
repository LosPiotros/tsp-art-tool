"""engine/image.py - picture preparation: load, orient, cut-out (GrabCut / rembg), levels, faces,
auto-crop, second-style region.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
import os
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageOps
from scipy.ndimage import gaussian_filter

from engine.defaults import DEFAULTS, DETAIL_FACTORS, FACE_BOOST, PREP_DEFAULTS
from engine.paper import drawing_margin, paper_size
from engine.types import Box, JumpMask, Points, PrepSettings, Settings, Stroke
from engine.opencv_support import cv2, require_cv2

SPECK_SHARE = 0.003        # cut-out tidy: drop kept bits under this share of the picture
HOLE_SHARE = 0.002         # ... and fill holes under this share that do not touch the edge


# =========================================================================== image prep
def shrink(im: Image.Image, max_side: float) -> Image.Image:
    """im scaled down (never up) so its longer side is at most max_side px (LANCZOS)."""
    k = min(1.0, max_side / max(im.size))
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS)


def mask_image(mask: np.ndarray, size: tuple[int, int]) -> Image.Image:
    """0..1 float mask -> greyscale PIL image of the given size (bilinear)."""
    return Image.fromarray((mask * 255).astype(np.uint8)).resize(size, Image.Resampling.BILINEAR)


def load_photo(path: str, max_side: int = 3000) -> Image.Image:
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


def orient(im: Image.Image, rotate: int = 0, flip: bool = False) -> Image.Image:
    """The photo turned rotate degrees counter-clockwise, then mirrored if flip."""
    if rotate % 360:
        im = im.rotate(rotate % 360, expand=True)
    if flip:
        im = ImageOps.mirror(im)
    return im


def next_rotation(rotate: int, flip: bool, angle: int) -> int:
    """New rotation after turning the *visible* picture by angle (CCW). orient() rotates
    before it mirrors, so with the mirror on the turn direction is reversed."""
    return (rotate + (-angle if flip else angle)) % 360


def _clamp01(v: float) -> float:
    return min(max(v, 0), 1)


def _box_px(box: Box, w: int, h: int) -> tuple[int, int, int, int]:
    """Box in fractions (any corner order, may reach outside 0..1) -> pixel box, at least 1 px."""
    x0, y0, x1, y1 = box
    x0, x1 = sorted((_clamp01(x0), _clamp01(x1)))
    y0, y1 = sorted((_clamp01(y0), _clamp01(y1)))
    left, top = int(x0 * w), int(y0 * h)
    return left, top, max(int(x1 * w), left + 1), max(int(y1 * h), top + 1)


def _tidy_mask(fg: np.ndarray) -> np.ndarray:
    """uint8 0/255 mask: drop specks under SPECK_SHARE of the picture and fill holes under
    HOLE_SHARE that do not touch the border."""
    cv2 = require_cv2('Background removal')
    h, w = fg.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= SPECK_SHARE * w * h
    fg = np.where(keep[labels], 255, 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(255 - fg)
    x, y, bw, bh, area = stats.T
    touches_border = (x == 0) | (y == 0) | (x + bw >= w) | (y + bh >= h)
    fill = ~touches_border & (area < HOLE_SHARE * w * h)
    fill[0] = False                                  # label 0 is the subject itself
    fg[fill[labels]] = 255                           # one lookup instead of a pass per hole
    return fg


def compute_mask(im: Image.Image, box: Optional[Box], strokes: list[Stroke], max_side: int = 600,
                 iters: int = 5) -> np.ndarray:
    """GrabCut cut-out. im: oriented RGB image. Returns a 0..1 float mask (small size).
    Raises OpenCVMissing without OpenCV, ValueError when the subject box is empty."""
    cv2 = require_cv2('Background removal')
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


def compute_mask_ai(im: Image.Image) -> np.ndarray:
    """Automatic cut-out with rembg (optional install). Returns a 0..1 float mask."""
    from rembg import remove
    k = min(1.0, 1500 / max(im.size))
    small = im.resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
    out = remove(small)
    return np.asarray(out.split()[-1], np.float32) / 255


SHARPEN_SIGMA = 0.004      # unsharp mask radius, as a fraction of the picture's longer side
SHARPEN_MAX = 1.5          # sharpen 100 adds this much of the detail layer


def levels_sharpen(g: np.ndarray, black: float = 0, white: float = 100, sharpen: float = 0) -> np.ndarray:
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


def _blur_mask(m: np.ndarray, sigma: float) -> np.ndarray:
    """The cut-out mask's blur: OpenCV's (what the cut-out was tuned with), scipy's without it."""
    if cv2 is not None:
        return cv2.GaussianBlur(m, (0, 0), sigma)
    return gaussian_filter(m, sigma)


def prepare(im: Image.Image, prep: Optional[PrepSettings], mask: Optional[np.ndarray] = None) -> Image.Image:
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
            m = _blur_mask(m, p['soft'] / 100 * 0.025 * side)
        else:                   # no soft edge: just smooth the jaggies
            m = _blur_mask(m, max(0.6, 0.0015 * max(W, H)))
        g = g * m + (1 - m)    # masked-out areas become white
    out = Image.fromarray((g * 255 + 0.5).astype(np.uint8), 'L')
    return out.crop(crop)


def prepare_rgb(im: Image.Image, prep: Optional[PrepSettings], mask: Optional[np.ndarray] = None) -> Image.Image:
    """Like prepare, in colour (for colour layers): each channel gets the same tone,
    levels, sharpening, cut-out and crop."""
    return Image.merge('RGB', [prepare(ch, prep, mask) for ch in im.convert('RGB').split()])


FACE_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models',
                          'face_detection_yunet_2023mar.onnx')


def face_detector_available() -> bool:
    """True when find_faces can look for faces (OpenCV 4's Haar finder, or OpenCV 5 with the
    YuNet model file)."""
    return cv2 is not None and (hasattr(cv2, 'CascadeClassifier') or
                                (hasattr(cv2, 'FaceDetectorYN') and os.path.isfile(FACE_MODEL)))


def face_detector_status() -> str:
    """'' when faces can be found, otherwise why not (for the window)."""
    if face_detector_available():
        return ''
    if cv2 is None:
        return 'Face-aware detail needs opencv-python.'
    return ('Face-aware detail needs the face model file ' + os.path.basename(FACE_MODEL)
            + ' in the engine/models folder (OpenCV 5 has no built-in face finder).')


def find_faces(im: Image.Image, max_side: int = 900) -> list[Box]:
    """Faces in an oriented picture, as boxes (x0, y0, x1, y1) in fractions, largest first.
    OpenCV 4: its built-in Haar face finder. OpenCV 5: the YuNet model in engine/models/.
    [] when no face is found, and also when there is no detector: callers that need to tell
    the two apart check face_detector_available() (the window shows face_detector_status())."""
    if not face_detector_available():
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


def drawing_aspect(s: Settings) -> float:
    """Width / height of the area the drawing fills on the paper (paper minus margins)."""
    s = {**DEFAULTS, **s}
    pw, ph = paper_size(s)
    m = drawing_margin(s)
    return max(pw - 2 * m, 1.0) / max(ph - 2 * m, 1.0)


def mask_box(mask: np.ndarray, thresh: float = 0.5) -> Optional[Box]:
    """Bounding box (x0, y0, x1, y1) in fractions of the kept part of a cut-out mask, or None."""
    m = np.asarray(mask, np.float32)
    ys, xs = np.nonzero(m > thresh * (255 if m.max() > 1 else 1))
    if not len(xs):
        return None
    H, W = m.shape
    return xs.min() / W, ys.min() / H, (xs.max() + 1) / W, (ys.max() + 1) / H


def auto_crop(box: Box, W: int, H: int, aspect: float, face: bool = True) -> Box:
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


def blank_page(s: Settings, long_side: int = 2000) -> Image.Image:
    """A white RGB picture with the shape of the drawing area, for the pattern-art styles."""
    aspect = drawing_aspect(s)
    w, h = (long_side, round(long_side / aspect)) if aspect >= 1 else (round(long_side * aspect), long_side)
    return Image.new('RGB', (max(1, w), max(1, h)), 'white')


def prepare_detail(im: Image.Image, prep: Optional[PrepSettings], max_side: int = 600) -> Optional[np.ndarray]:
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


def prepare_region(im: Image.Image, prep: Optional[PrepSettings], max_side: int = 600) -> Optional[np.ndarray]:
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


def split_region(dens: np.ndarray, region: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(density outside the region, density inside it): region resized to dens, split at 0.5."""
    H, W = dens.shape
    m = np.asarray(Image.fromarray(np.asarray(region, np.float32), 'F').resize(
        (W, H), Image.Resampling.BILINEAR)) >= 0.5
    return np.where(m, 0, dens), np.where(m, dens, 0)


def join_lines(a: Points, ja: JumpMask, b: Points, jb: JumpMask, spacing: float) -> tuple[Points, JumpMask]:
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


def apply_detail(dens: np.ndarray, detail: Optional[np.ndarray]) -> np.ndarray:
    """dens scaled by a prepare_detail map (resized to fit), capped at 1."""
    if detail is None:
        return dens
    H, W = dens.shape
    f = np.asarray(Image.fromarray(np.asarray(detail, np.float32), 'F').resize((W, H), Image.Resampling.BILINEAR))
    return np.clip(dens * f, 0, None) / max(1.0, float(f.max()))
