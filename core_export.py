"""core_export.py - compute (picture -> line), previews, auto-tune, variants, G-code / SVG /
settings export.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
import math
import os
import re

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

import borders
import signature
import colour
import style_registry
from machine import MachineConfig

from core_defaults import (
    Cancelled, DEFAULTS, DRAFT_GENERATIONS, DRAFT_MAX_DOTS, DRAFT_MIN_DOTS, DRAFT_RES,
    FEED_STEP, LINE_STYLES, QUICK_GENERATIONS, QUICK_MAX_DOTS, QUICK_MIN_DOTS, QUICK_RES,
    SMOOTH_LABELS, TONE_LABELS, _noop,
)
from core_paper import (
    _endpoint, border_box, check_area, fit_params, orient_line, paper_size, paper_to_work,
)
from core_image import REGION_MIN_SHARE, apply_detail, join_lines, split_region
from core_stipple import density, mm_per_px_at, stipple
from core_route import jump_mask, plot_minutes, smooth_line, tsp_path


# =========================================================================== compute / export
def style_inputs(gray, dens, n, gens, s, stage, cancel, on_dots=None):
    """The StyleInputs a line style plugin gets (see style_registry.py). on_dots(pts, W, H)
    sees the dots while they are placed (working pixels of a W x H grid)."""
    H, W = dens.shape

    def stipple_fn(dots):
        if (dens > 0).sum() < dots * 4:
            raise ValueError('The image has too little dark area for that many dots. '
                             'Lower the stipples or the white cutoff.')
        cb = None if on_dots is None else (lambda pts: on_dots(pts, W, H))
        return stipple(dens, dots, gens, stage(0.03, 0.88, 'Step 2 of 3 - placing dots'), cancel, on_dots=cb)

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
            region_map=None, on_dots=None):
    """The line for a prepared PIL 'L' image: stipple + TSP (flowing, classic, circles) or a
    line pattern (spiral, squiggle). Returns {'path_px': the line in pixels, 'tone': darkness
    at each point, 'W', 'H': working size, 'stipples': dots (detail) used,
    'compute_settings': the settings that shaped the line}. on_dots(pts, W, H): see style_inputs."""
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
        inputs = style_inputs(gray, d, k, gens, si, sub, cancel, on_dots)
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
    R = np.round(MachineConfig.from_settings(s).to_gcode(P_work), 2)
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


def _spread(values, added):
    """Per-point values for a line that got points inserted (mask `added`): inserted points
    take the value 0 (the speed of a light area)."""
    out = np.zeros(len(added))
    out[~added] = values
    return out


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
    sig, sig_w = signature.signature_line(str(s['signature']).strip(), s['signature_font'],
                                          float(s['signature_size']))
    if sig is not None:         # after smoothing, so the letters keep their shape
        under = border_box(s, rect) if frame is not None else rect
        S = signature.place_signature(sig, sig_w, float(s['signature_size']), under, (pw, ph),
                                      s['signature_at'])
        P_paper, added = signature.splice(P_paper, S)
        if tone is not None:
            tone = _spread(tone, added)
    feeds = point_feeds(tone, s)
    P_work = paper_to_work(P_paper, s)
    errors, warns = check_area(P_work, s)
    G = MachineConfig.from_settings(s).to_gcode(P_work)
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
        'gcode_x_range': f'{G[:, 0].min():.1f} .. {G[:, 0].max():.1f}',
        'gcode_y_range': f'{G[:, 1].min():.1f} .. {G[:, 1].max():.1f}',
        'start_point': f'X{G[0, 0]:.1f} Y{G[0, 1]:.1f}',
        'end_point': f'X{G[-1, 0]:.1f} Y{G[-1, 1]:.1f}',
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
    if not 3 <= float(s['signature_size']) <= 20:
        problems.append('Signature size must be from 3 to 20 mm.')
    if s['signature_font'] not in signature.FONTS or s['signature_at'] not in ('right', 'left'):
        problems.append('Signature letters must be script or plain, and its place right or left.')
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
