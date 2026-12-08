"""core_defaults.py - the settings and their defaults, papers, style lists, shared constants.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
from typing import Any

import line_styles
import style_registry
from machine import MachineConfig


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
# Stippling stages (size divisor, share of the iterations), coarse to fine. Measured on the cat
# (10k / 30k / 60k dots, 4 threads): 1.3x / 1.9x / 1.9x faster than half-then-full (COARSE_SHARE)
# with the same density fidelity and dot evenness (Android repo bench/lloyd_quality.py).
STIPPLE_STAGES = ((4, 0.50), (2, 0.24), (1.5, 0.16), (1, 0.10))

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
    'margin': 10.0,
    'border': 'off',          # frame round the drawing: off / plain / double / wavy / meander
    'border_gap': 5.0,        # mm between the frame and the drawing
    'signature': '',          # name or initials written in the same line ('' = none)
    'signature_size': 5.0,    # mm, height of a capital letter
    'signature_font': 'script',   # script / plain (Hershey single-stroke fonts)
    'signature_at': 'right',  # under the drawing: right / left
    # placement (G-code coordinates, home = 0,0)
    'paper_center_x': 0.0,
    'paper_top_y': -37.0,
    # machine: m28, m29, drawing area, tension_y, accel, jdev. One table, in machine.MachineConfig;
    # change the values there (keep in step with PROJECT_STATE section 2)
    **MachineConfig().to_settings(),
    'feed': 1200.0,
    'feed_dark': 1200.0,      # speed by area: F in the darkest parts (= feed: one speed)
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
