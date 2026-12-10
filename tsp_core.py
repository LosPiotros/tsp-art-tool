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
import json
import time

# The public engine API. The engine lives in the core_*.py modules (see ARCHITECTURE.md);
# this module gathers the names the desktop window, the command line and the tests use, so
# `import tsp_core as core` gives one stable namespace. New code inside the engine imports
# from the core_* module that owns a name; private helpers (_name) are not re-exported.
from engine.defaults import (
    COARSE_MIN_SIDE, Cancelled, DEFAULTS, DETAIL_FACTORS, DRAFT_GENERATIONS,
    DRAFT_MAX_DOTS, DRAFT_MIN_DOTS, DRAFT_RES, ENDPOINTS, FACE_BOOST, FEED_STEP, JUMP_FACTOR,
    NO_SECOND_STYLE, PAPERS, PREP_DEFAULTS, QUICK_GENERATIONS, QUICK_MAX_DOTS, QUICK_MIN_DOTS,
    QUICK_RES, REF_AREA, REF_PEN, REF_STIPPLES, SMOOTH_LABELS, STIPPLE_STAGES, STYLE_TABLES,
    TONE_LABELS, TSP_STYLES, noop, rembg_available,
)
from engine.paper import (
    apply_profile, border_box, check_area, drawing_margin, endpoint_index, fit_params,
    orient_line, paper_size, paper_to_work, suggest_stipples,
)
from engine.image import (
    FACE_CROP_EYE, FACE_CROP_HEIGHT, FACE_MODEL, REGION_KIND, REGION_MIN_SHARE, SHARPEN_MAX,
    SHARPEN_SIGMA, SUBJECT_PAD, apply_detail, auto_crop, blank_page, compute_mask,
    compute_mask_ai, drawing_aspect, face_detector_status, find_faces, join_lines,
    levels_sharpen, load_photo, mask_box, mask_image, next_rotation, orient, prepare,
    prepare_detail, prepare_region, prepare_rgb, shrink, split_region,
)
from engine.stipple import density, density_view, ink_level, mm_per_px_at, stipple
from engine.route import (
    greedy_order, hilbert_order, jump_mask, plot_minutes, plot_times, smooth_line, tsp_path,
)
from engine.export import (
    TUNE_BLUR_MM, TUNE_CUTOFF, TUNE_GAMMA, TUNE_PX_PER_MM, VARIANT_KINDS, auto_tune,
    check_settings, compute, gcode_line_numbers, gcode_lines, mark_jumps, output_dirs,
    parse_number, picture_on_paper, place, point_feeds, point_tone, quick_image, render,
    render_true, style_inputs, tune_score, variants, write_svg, write_text_atomic,
)
from engine.layers import (
    compute_layers, default_name, export, export_layers, layer_name, mix_render,
    quick_colour_image,
)

__all__ = [name for name in dir() if not name.startswith('_')
           and name not in ('argparse', 'json', 'time')] + list(STYLE_TABLES)


def __getattr__(name):
    """LINE_STYLES, LINE_STYLE_LABELS, ...: read from the style plugins when asked for, so the
    lists always match the registered styles (see defaults.STYLE_TABLES)."""
    if name in STYLE_TABLES:
        from engine import defaults
        return getattr(defaults, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


# =========================================================================== CLI
def main() -> None:
    """Command line: a prepared image -> drawing files and G-code next to it."""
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
    ap.add_argument('--line-style', default=DEFAULTS['line_style'], choices=__getattr__('LINE_STYLES'))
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
