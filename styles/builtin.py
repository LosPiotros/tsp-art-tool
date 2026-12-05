"""The original eight line styles, as plugins."""
import math

import numpy as np

import line_styles
from style_registry import LineStyle, register

LINE_SPACING = line_styles.LINE_SPACING
CIRCLE_SHARE = line_styles.CIRCLE_SHARE


def pattern_spacing(inp):
    """Row spacing for spiral / squiggle-like patterns: LINE_SPACING x the spacing of the same
    number of dots spread over the whole picture."""
    H, W = inp.shape
    return LINE_SPACING * math.sqrt(W * H / inp.n)


def _tsp(style):
    def make(inp):
        pts = inp.stipple(inp.n)
        path = pts[inp.tsp(pts, style=style)]
        return path, inp.jump_mask(path)
    return make


def _loops(shape_fn):
    def make(inp):
        pts = inp.stipple(max(10, inp.n // CIRCLE_SHARE))
        path = pts[inp.tsp(pts, style='flowing')]
        jumps = inp.jump_mask(path)
        path, starts = shape_fn(path)
        # the move into loop i+1 starts where loop i ends, one point before loop i+1 starts
        return path, np.isin(np.arange(len(path) - 1), starts[1:][jumps] - 1)
    return make


def _contour(inp):
    path = line_styles.contour_path(inp.gray_px(), inp.dens, inp.n)
    return path, inp.jump_mask(path)     # the joins between contours are its jumps


for i, st in enumerate([
    LineStyle('flowing', 'Flowing (shorter line)', 'tsp', _tsp('flowing'),
              'Stippled dots joined by the shortest route found.'),
    LineStyle('classic', 'Classic (as before)', 'tsp', _tsp('classic'),
              'Stippled dots, the route of the first version.'),
    LineStyle('circles', 'Circles (loops, halftone look)', 'loop', _loops(line_styles.circles_path),
              'A small loop round every dot.'),
    LineStyle('cells', 'Voronoi cells (stained glass)', 'loop', _loops(line_styles.cells_path),
              'The Voronoi cell of every dot, shrunk.'),
    LineStyle('spiral', 'Spiral', 'pattern',
              lambda inp: (line_styles.spiral_path(inp.dens, pattern_spacing(inp)), None),
              'One spiral from the centre, zig-zagging where the picture is dark.'),
    LineStyle('squiggle', 'Squiggle rows', 'pattern',
              lambda inp: (line_styles.squiggle_path(inp.dens, pattern_spacing(inp)), None),
              'Back-and-forth rows, zig-zagging where the picture is dark.'),
    LineStyle('hilbert', 'Hilbert curve (maze look)', 'pattern',
              lambda inp: (line_styles.hilbert_path(inp.dens, inp.n), None),
              'A Hilbert curve that gets finer where the picture is dark.'),
    LineStyle('contour', 'Contour drawing (sketch)', 'pattern', _contour,
              'Edges and tone contour lines, chained into one line.'),
]):
    register(LineStyle(st.key, st.label, st.kind, st.make, st.description, order=i))
