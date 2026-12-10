"""engine/types.py - the shapes of the data the engine passes around, for readers and type checkers.

Nothing here runs at drawing time: these are type aliases, TypedDicts and Protocols that
describe the plain dicts and callables the engine already uses. The dicts stay plain dicts
(they are saved as JSON in settings and project files), so code keeps working unchanged;
the types say which keys exist and what they hold.
"""
from __future__ import annotations

from typing import Any, Callable, Literal, Optional, Protocol, TypedDict, Union

import numpy as np

# ---------------------------------------------------------------- closed vocabularies
StyleKind = Literal['tsp', 'loop', 'pattern']
ToneModel = Literal['gamma', 'ink']
Smooth = Literal['off', 'light', 'strong']
Endpoint = Literal['auto', 'bottom', 'top', 'left', 'right', 'home']
Orientation = Literal['portrait', 'landscape']
BorderKind = Literal['off', 'plain', 'double', 'wavy', 'meander']
SignatureFont = Literal['script', 'plain']
SignatureSide = Literal['right', 'left']
MachineKind = Literal['polargraph', 'xy']      # hanging plotter or flatbed XY plotter
# compute(quick=...): False = the full drawing, True = the quick preview, 'draft' = the
# roughest preview while a slider moves
Quality = Union[bool, Literal['draft']]

# ---------------------------------------------------------------- arrays
Points = np.ndarray          # (N, 2) float: x, y
JumpMask = np.ndarray        # (N-1,) bool: True where a move is a long jump
Box = tuple[float, float, float, float]   # x0, y0, x1, y1
Polyline = tuple[np.ndarray, bool]       # (points, closed): one piece of a line style
PathJumps = tuple[Points, Optional[JumpMask]]   # what a style's make() returns
Loops = tuple[Points, np.ndarray]        # (path, index where each loop starts)


# ---------------------------------------------------------------- callables
ProgressFn = Callable[[float, str], None]   # progress(fraction 0..1, text)
LogFn = Callable[..., None]                 # log(message), like print


class CancelToken(Protocol):
    """What the engine needs from a Stop button: threading.Event fits."""

    def is_set(self) -> bool: ...


# ---------------------------------------------------------------- settings
class Settings(TypedDict, total=False):
    """The drawing settings (engine.defaults.DEFAULTS has every key with its default).
    Functions merge a partial dict over DEFAULTS, so callers may pass only some keys."""
    image: str
    # drawing
    stipples: int
    generations: int
    gamma: float
    tone_model: ToneModel
    white_cutoff: float
    detail: bool
    max_dark: float
    pen_mm: float
    start_at: Endpoint
    end_at: Endpoint
    line_style: str            # a style_registry key
    line_style2: str           # a style_registry key or 'none'
    smooth: Smooth
    skip_white: bool
    pens: str                  # 'black, red' = one drawing per pen; '' = one pen
    # paper
    paper: str                 # a PAPERS key or 'Custom'
    orientation: Orientation
    custom_w: float
    custom_h: float
    margin: float
    border: BorderKind
    border_gap: float
    signature: str
    signature_size: float
    signature_font: SignatureFont
    signature_at: SignatureSide
    # placement (G-code coordinates, home = 0,0)
    paper_center_x: float
    paper_top_y: float
    # machine (machine.MachineConfig.to_settings)
    machine: MachineKind
    m28: float                 # GRBL $28: distance between the motors, mm
    m29: float                 # GRBL $29: home's distance below the motors, mm
    area_x_margin: float
    area_y_min: float
    area_y_max: float
    tension_y: float
    accel: float
    jdev: float
    bed_w: float
    bed_h: float
    y_up: bool
    feed: float
    feed_dark: float
    pause_before: bool
    home_at_end: bool
    # output
    name: str
    out_dir: str
    gcode_dir: str
    save_preview: bool
    save_settings: bool


Stroke = tuple[str, float, list[tuple[float, float]]]   # (kind, radius fraction, points)


class PrepSettings(TypedDict, total=False):
    """Photo edits (engine.defaults.PREP_DEFAULTS). Boxes and points are fractions of the turned
    photo."""
    rotate: int                # 0, 90, 180, 270 counter-clockwise
    flip: bool
    crop: Optional[Box]
    box: Optional[Box]
    strokes: list[Stroke]      # kinds: keep, remove, more, less, none, style2
    cutout: bool
    soft: int
    brightness: int
    contrast: int
    sharpen: int
    black: int
    white: int
    face_detail: bool
    faces: list[Box]


# ---------------------------------------------------------------- results
class Computed(TypedDict, total=False):
    """engine.export.compute(): the line in working pixels and what shaped it."""
    path_px: Points
    tone: np.ndarray           # darkness 0..1 at each point
    jumps: JumpMask
    W: int
    H: int
    stipples: int
    compute_settings: dict[str, Any]
    detail_map: bool
    region_map: bool


class Placed(TypedDict):
    """engine.export.place(): the line on the paper and in G-code coordinates."""
    P_paper: Points
    P_work: Points
    paper: tuple[float, float]
    info: dict[str, Any]
    jump_segments: np.ndarray  # (K, 2, 2) start and end of each long jump, paper mm
    feeds: Optional[np.ndarray]
