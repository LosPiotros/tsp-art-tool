"""How each engine setting is shown on a screen (the Android app uses this; any front end may).

One list for every front end, so a new setting or a changed range is made once, here.
Groups: drawing, paper, plotter. Kinds: int and float (sliders), number (typed), bool, choice.
Choices are [value, label] pairs; labels are English and translated by the front end.
"""
from dataclasses import asdict, dataclass
from typing import Any, Optional

import borders
import core_defaults
import style_registry

FieldDict = dict[str, Any]


@dataclass(frozen=True)
class _Field:
    """How one setting is shown. lo/hi/step: slider or number range; choices: [value, label]
    pairs; show_if: {other key: [values]} - the field is only shown while that setting has
    one of them."""
    key: str
    label: str
    group: str                   # drawing / paper / plotter
    kind: str                    # int / float / number / bool / choice
    lo: Optional[float] = None
    hi: Optional[float] = None
    step: Optional[float] = None
    unit: str = ''
    help: str = ''
    choices: Optional[list[list[str]]] = None
    advanced: bool = False
    show_if: Optional[dict[str, list[str]]] = None

    def as_dict(self) -> FieldDict:
        """The JSON shape the front ends read ('min' / 'max' for the range)."""
        d = asdict(self)
        d['min'], d['max'] = d.pop('lo'), d.pop('hi')
        return {k: d[k] for k in ('key', 'label', 'group', 'kind', 'min', 'max', 'step', 'unit',
                                  'help', 'choices', 'advanced', 'show_if')}


def _field(*args: Any, **kw: Any) -> FieldDict:
    return _Field(*args, **kw).as_dict()


MAX_MM = 3000            # largest board / bed size and offset a field accepts, mm
MAX_FEED = 20000         # fastest speed a field accepts, mm/min


POLAR = {'machine': ['polargraph']}
FLATBED = {'machine': ['xy']}


def fields() -> list[FieldDict]:
    """How a screen shows each setting: label, group, kind, range, step, unit, help, choices.
    Values and defaults stay in core_defaults.DEFAULTS; this is presentation only."""
    def pick(d: dict[str, str]) -> list[list[str]]:     # engine maps label -> key
        return [[v, k] for k, v in d.items()]
    styles = [[st.key, st.label] for st in style_registry.all_styles()]
    papers = [[p, p] for p in core_defaults.PAPERS] + [['Custom', 'Custom']]
    return [
        # drawing
        _field('stipples', 'Dots', 'drawing', 'int', 1000, 150000, 1000, help='More dots: finer drawing, longer plot.'),
        _field('gamma', 'Contrast', 'drawing', 'float', 0.5, 5, 0.1, help='Higher keeps light areas lighter.'),
        _field('line_style', 'Line style', 'drawing', 'choice', choices=styles),
        _field('tone_model', 'Tone curve', 'drawing', 'choice', choices=pick(core_defaults.TONE_LABELS), advanced=True),
        _field('white_cutoff', 'White cutoff', 'drawing', 'float', 0, 0.5, 0.01,
           help='Areas lighter than this get no dots.', advanced=True),
        _field('max_dark', 'Darkness limit', 'drawing', 'float', 0.2, 1, 0.05,
           help='Lower keeps texture in black areas.', advanced=True),
        _field('detail', 'Detail boost', 'drawing', 'bool', help='Brings out local detail (CLAHE).', advanced=True),
        _field('pen_mm', 'Pen width', 'drawing', 'float', 0.05, 2, 0.05, 'mm', advanced=True),
        _field('pens', 'Colour pens', 'drawing', 'text', advanced=True,
           help='Colour layers: your pens in plotting order, e.g. "black, red, blue". One line and one '
                'G-code file per pen. Empty = one pen.'),
        _field('smooth', 'Round the corners', 'drawing', 'choice', choices=pick(core_defaults.SMOOTH_LABELS), advanced=True),
        _field('start_at', 'Start the line', 'drawing', 'choice', choices=pick(core_defaults.ENDPOINTS), advanced=True),
        _field('end_at', 'End the line', 'drawing', 'choice', choices=pick(core_defaults.ENDPOINTS), advanced=True),
        _field('generations', 'Dot placement rounds', 'drawing', 'int', 5, 200, 5,
           help='More rounds: evener dots, slower.', advanced=True),
        # paper
        _field('paper', 'Paper', 'paper', 'choice', choices=papers),
        _field('orientation', 'Orientation', 'paper', 'choice', choices=[['portrait', 'Portrait'], ['landscape', 'Landscape']]),
        _field('custom_w', 'Custom width', 'paper', 'number', 20, 2000, unit='mm', advanced=True),
        _field('custom_h', 'Custom height', 'paper', 'number', 20, 2000, unit='mm', advanced=True),
        _field('margin', 'Margin', 'paper', 'float', 0, 50, 1, 'mm', advanced=True),
        _field('border', 'Frame', 'paper', 'choice', choices=[[k, k.capitalize()] for k in borders.DEPTH],
           advanced=True),
        _field('border_gap', 'Frame gap', 'paper', 'float', 0, 50, 1, 'mm', advanced=True),
        _field('signature', 'Signature', 'paper', 'text', advanced=True,
           help='Your name or initials, written under the drawing in the same line. Empty = none.'),
        _field('signature_size', 'Signature size', 'paper', 'float', 3, 20, 0.5, 'mm', advanced=True),
        _field('signature_font', 'Signature letters', 'paper', 'choice', advanced=True,
           choices=[['script', 'Handwriting'], ['plain', 'Plain']]),
        _field('signature_at', 'Signature place', 'paper', 'choice', advanced=True,
           choices=[['right', 'Bottom right'], ['left', 'Bottom left']]),
        # my plotter. Polargraph G-code: X = 0 midway between the motors, Y = 0 at home, Y grows
        # downwards. Flatbed: the bed from its top-left corner, Y down (the G-code flips Y when y_up).
        _field('machine', 'Kind of plotter', 'plotter', 'choice',
           choices=[['polargraph', 'Hanging plotter (polargraph)'], ['xy', 'Flatbed plotter']]),
        _field('bed_w', 'Bed width', 'plotter', 'number', 50, MAX_MM, unit='mm', show_if=FLATBED,
           help='How far the pen can move left to right.'),
        _field('bed_h', 'Bed height', 'plotter', 'number', 50, MAX_MM, unit='mm', show_if=FLATBED,
           help='How far the pen can move front to back.'),
        _field('y_up', 'Y = 0 is at the bottom', 'plotter', 'bool', show_if=FLATBED,
           help='On most plotters Y grows away from you. Turn off if Y = 0 is at the top.'),
        _field('m28', 'Motor spacing ($28)', 'plotter', 'number', 100, 5000, unit='mm', show_if=POLAR,
           help='Distance between the two motor pulleys.'),
        _field('m29', 'Home below the motors ($29)', 'plotter', 'number', 10, MAX_MM, unit='mm', show_if=POLAR,
           help='From the pulley line down to the pen at home.'),
        _field('area_x_margin', 'Keep away from each side', 'plotter', 'number', 0, 1000, unit='mm', show_if=POLAR,
           help='Machine X allowed from this to motor spacing minus this.'),
        _field('area_y_min', 'Highest point (machine Y)', 'plotter', 'number', 0, MAX_MM, unit='mm', show_if=POLAR),
        _field('area_y_max', 'Lowest point (machine Y)', 'plotter', 'number', 10, 5000, unit='mm', show_if=POLAR),
        _field('tension_y', 'Steep belts above (machine Y)', 'plotter', 'number', 0, MAX_MM, unit='mm', show_if=POLAR,
           help='Warns when the drawing goes above this.'),
        _field('paper_center_x', 'Paper centre X', 'plotter', 'number', -MAX_MM, MAX_MM, unit='mm',
           help='X of the paper centre: on a polargraph 0 is midway between the motors, on a flatbed the left edge of the bed.'),
        _field('paper_top_y', 'Paper top edge Y', 'plotter', 'number', -MAX_MM, MAX_MM, unit='mm',
           help='Y of the top edge: on a polargraph 0 is home (negative is above), on a flatbed the far edge of the bed.'),
        _field('feed', 'Drawing speed', 'plotter', 'number', 50, MAX_FEED, unit='mm/min'),
        _field('feed_dark', 'Speed in dark areas', 'plotter', 'number', 50, MAX_FEED, unit='mm/min',
           help='Same as the drawing speed = one speed everywhere.'),
        _field('accel', 'Acceleration', 'plotter', 'number', 1, 5000, unit='mm/s²', help='For the plot time estimate.'),
        _field('jdev', 'Junction deviation', 'plotter', 'number', 0.001, 1, unit='mm', help='For the plot time estimate.'),
        _field('pause_before', 'Pause before drawing (M0)', 'plotter', 'bool',
           help='Moves to the start, then waits so you can lower the pen.'),
        _field('home_at_end', 'Go home at the end', 'plotter', 'bool'),
    ]


# ------------------------------------------------------------------ line styles, grouped
STYLE_GROUPS = [            # (group key, title, styles in order); every style is in one group
    ('dots', 'Dots and lines', ['flowing', 'classic', 'tree', 'scribble']),
    ('halftone', 'Halftone', ['circles', 'spiral_dots', 'cells']),
    ('curve', 'One curve', ['spiral', 'hilbert', 'harmonograph', 'squiggle', 'circle_spiral']),
    ('sketch', 'Sketch', ['contour', 'outline_fill', 'strong_outline', 'silhouette_fill', 'flowfield']),
    ('art', 'Art (no photo needed)', ['art_spirograph', 'art_rose', 'art_dragon', 'art_koch']),
]


def short_name(label: str) -> str:
    """'Circles (loops, halftone look)' -> 'Circles'; 'Art: rose curve (no picture)' -> 'Rose curve'."""
    name = label.split(' (')[0]
    if name.startswith('Art: '):
        name = name[5:]
    return name[:1].upper() + name[1:]


def styles() -> list[dict[str, Any]]:
    """Every line style for a style picker, grouped: [{'key', 'name', 'description', 'group',
    'group_title', 'uses_photo'}], in STYLE_GROUPS order; styles not listed there come last
    in an 'other' group (a new plugin shows up without changes here)."""
    known = {st.key: st for st in style_registry.all_styles()}
    out, seen = [], set()
    groups = STYLE_GROUPS + [('other', 'Other', [k for k in known if not any(k in g[2] for g in STYLE_GROUPS)])]
    for group, title, keys in groups:
        for k in keys:
            st = known.get(k)
            if st is None or k in seen:
                continue
            seen.add(k)
            out.append({'key': k, 'name': short_name(st.label), 'description': st.description,
                        'group': group, 'group_title': title, 'uses_photo': group != 'art'})
    return out
