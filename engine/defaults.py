"""engine/defaults.py - the settings and their defaults, papers, option lists, shared constants.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside.

This module only holds data: importing it does not load the line style plugins. The style
lists (LINE_STYLES, LINE_STYLE_LABELS, ...) are computed from style_registry when first read
(see __getattr__ at the end), so they always match the registered plugins."""
from typing import Any

from engine.types import PrepSettings, Settings
from engine.machine import MachineConfig


PAPERS = {  # portrait width, height in mm
    'A5': (148, 210),
    'A4': (210, 297),
    'A3': (297, 420),
    'Letter': (216, 279),
}

# Line styles: key -> Or-opt pruning factor (classic needs a looser limit to stay as short as before)
TSP_STYLES = {'flowing': 1.0, 'classic': 1.5}     # TSP start route -> Or-opt reach
NO_SECOND_STYLE = '(none - one style)'            # label of 'none' in the region brush's list
SMOOTH_LABELS = {'Off': 'off', 'Light': 'light', 'Strong': 'strong'}
TONE_LABELS = {'Gamma (set by hand)': 'gamma', 'Ink-aware (pen width and dots)': 'ink'}
FEED_STEP = 50.0       # speed by area: F values are rounded to this many mm/min
JUMP_FACTOR = 5.0      # a move longer than this many local dot spacings is a "jump"
COARSE_MIN_SIDE = 200       # no coarse phase below this half-size side (quick preview etc.)
# Stippling stages (size divisor, share of the iterations), coarse to fine. Measured on the cat
# (10k / 30k / 60k dots, 4 threads): 1.3x / 1.9x / 1.9x faster than the old half-then-full
# split (70% of the iterations at half size)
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

DEFAULTS: Settings = {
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
    'save_preview': False,    # also write NAME_preview.png (+ _prepared.png, _colour.png)
    'save_settings': False,   # also write NAME_settings.txt
}

PREP_DEFAULTS: Settings = {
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
    """Raised inside the engine when the Stop button (the cancel token) is set."""


def noop(*_a: Any, **_k: Any) -> None:
    """Default progress / log callback that does nothing."""


_noop = noop    # the old name; the phone app's tspapp.py still uses it


def rembg_available() -> bool:
    """True when the optional rembg package (AI background removal) can be imported."""
    try:
        import rembg  # noqa: F401
        return True
    except (Exception, SystemExit):   # a broken install can raise SystemExit; Ctrl+C still stops
        return False


def _style_tables() -> dict[str, Any]:
    from engine import style_registry
    labels = style_registry.labels()
    return {
        'LINE_STYLES': style_registry.keys(),
        'LINE_STYLE_LABELS': labels,
        'LINE_STYLE2_LABELS': {NO_SECOND_STYLE: 'none', **labels},   # the region brush's style
        'LOOP_STYLES': style_registry.keys('loop'),
        'PATTERN_STYLES': style_registry.keys('pattern'),          # their count is "detail"
    }


STYLE_TABLES = ('LINE_STYLES', 'LINE_STYLE_LABELS', 'LINE_STYLE2_LABELS', 'LOOP_STYLES',
                'PATTERN_STYLES')


def __getattr__(name: str) -> Any:
    """LINE_STYLES and the other style lists, read from the plugin registry on each access."""
    if name in STYLE_TABLES:
        return _style_tables()[name]
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
