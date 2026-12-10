"""The original eight line styles, as plugins."""
import math
from typing import Callable

import numpy as np

from engine.types import PathJumps, Points
from engine import line_styles
from engine.style_registry import LineStyle, MakeFn, StyleInputs, register


def pattern_spacing(inp: StyleInputs) -> float:
    """Row spacing for spiral / squiggle-like patterns: LINE_SPACING x the spacing of the same
    number of dots spread over the whole picture."""
    H, W = inp.shape
    return line_styles.LINE_SPACING * math.sqrt(W * H / inp.n)


def tsp_maker(style: str) -> MakeFn:
    """make() for a 'tsp' style: stipple, then join the dots with a TSP route of this style."""
    def make(inp: StyleInputs) -> PathJumps:
        pts = inp.stipple(inp.n)
        path = pts[inp.tsp(pts, style=style)]
        return path, inp.jump_mask(path)
    return make


def loop_maker(shape_fn: Callable[[Points], tuple[Points, np.ndarray]]) -> MakeFn:
    """make() for a 'loop' style: a TSP route through fewer dots, then shape_fn(path) draws a
    closed shape round each dot and returns (line, index where each shape starts)."""
    def make(inp: StyleInputs) -> PathJumps:
        pts = inp.stipple(max(10, inp.n // line_styles.CIRCLE_SHARE))
        path = pts[inp.tsp(pts, style='flowing')]
        jumps = inp.jump_mask(path)
        path, starts = shape_fn(path)
        # the move into loop i+1 starts where loop i ends, one point before loop i+1 starts
        return path, np.isin(np.arange(len(path) - 1), starts[1:][jumps] - 1)
    return make


def pattern_maker(fn: Callable[[np.ndarray, int], Points]) -> MakeFn:
    """A pattern style that leaves out white background when 'skip_white' is on."""
    def make(inp: StyleInputs) -> PathJumps:
        path = fn(inp)
        if not inp.settings.get('skip_white', True):
            return path, None
        H, W = inp.shape
        return line_styles.skip_white(path, inp.dens, math.sqrt(W * H / inp.n))
    return make


def contour_make(inp: StyleInputs) -> PathJumps:
    """make() for 'contour': the long joins between contours are its jumps."""
    return line_styles.contour_path(inp.gray_px(), inp.dens, inp.n, with_jumps=True)


for i, st in enumerate([
    LineStyle('flowing', 'Flowing (shorter line)', 'tsp', tsp_maker('flowing'),
              'Stippled dots joined by the shortest route found.'),
    LineStyle('classic', 'Classic (as before)', 'tsp', tsp_maker('classic'),
              'Stippled dots, the route of the first version.'),
    LineStyle('circles', 'Circles (loops, halftone look)', 'loop', loop_maker(line_styles.circles_path),
              'A small loop round every dot.'),
    LineStyle('cells', 'Voronoi cells (stained glass)', 'loop', loop_maker(line_styles.cells_path),
              'The Voronoi cell of every dot, shrunk.'),
    LineStyle('spiral', 'Spiral', 'pattern',
              pattern_maker(lambda inp: line_styles.spiral_path(inp.dens, pattern_spacing(inp))),
              'One spiral from the centre, zig-zagging where the picture is dark.'),
    LineStyle('squiggle', 'Squiggle rows', 'pattern',
              pattern_maker(lambda inp: line_styles.squiggle_path(inp.dens, pattern_spacing(inp))),
              'Back-and-forth rows, zig-zagging where the picture is dark.'),
    LineStyle('hilbert', 'Hilbert curve (maze look)', 'pattern',
              pattern_maker(lambda inp: line_styles.hilbert_path(inp.dens, inp.n)),
              'A Hilbert curve that gets finer where the picture is dark.'),
    LineStyle('contour', 'Contour drawing (sketch)', 'pattern', contour_make,
              'Edges and tone contour lines, chained into one line.'),
]):
    register(LineStyle(st.key, st.label, st.kind, st.make, st.description, order=i))
