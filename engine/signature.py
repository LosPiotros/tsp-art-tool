"""signature.py - a name or initials written in the same single line as the drawing.

The text is set in a Hershey single-stroke font. A plotter that never lifts the pen cannot jump
between strokes, so the strokes are joined: the pen goes back over ink it has already drawn to
the point nearest the next stroke, then draws one short join (between letters this reads like
handwriting). The finished signature is then spliced into the drawing at the drawing point
nearest to it, out and back, so the only extra line on the paper is one short join.
"""
from typing import Optional

import numpy as np

from engine import hershey_data
from engine.types import Box, Points

HERSHEY_ZERO = ord('R')         # .jhf files write coordinates as letters, 'R' = 0
SPLICE_SAMPLES = 200            # splice: look for the join at about this many points of S

FONTS = {'script': hershey_data.SCRIPT, 'plain': hershey_data.PLAIN}
CAP = 21.0                      # Hershey units from the top of a capital to the baseline (about)


def _glyph(line: str) -> tuple[int, int, list[list[tuple[int, int]]]]:
    """One .jhf line -> (left, right, strokes); strokes are lists of (x, y), Y down."""
    left, right = ord(line[8]) - HERSHEY_ZERO, ord(line[9]) - HERSHEY_ZERO
    strokes, cur = [], []
    body = line[10:]
    for i in range(0, len(body), 2):
        pair = body[i:i + 2]
        if pair == ' R':
            if cur:
                strokes.append(cur)
            cur = []
        else:
            cur.append((ord(pair[0]) - HERSHEY_ZERO, ord(pair[1]) - HERSHEY_ZERO))
    if cur:
        strokes.append(cur)
    return left, right, [s for s in strokes if len(s) > 1]


def text_strokes(text: str, font: str = 'script', height: float = 5.0
                 ) -> tuple[list[list[np.ndarray]], float]:
    """The strokes of `text` in mm, (0, 0) at the left end of the baseline, Y down, one list of
    strokes per character. Characters the font does not have are left out. Returns
    (letters, width)."""
    table = FONTS.get(font, FONTS['script'])
    k = height / CAP
    x, out = 0.0, []
    for ch in text:
        c = ord(ch)
        if not 32 <= c <= 127:
            continue
        left, right, strokes = _glyph(table[c - 32])
        if strokes:
            out.append([np.array([[(x + px - left) * k, (py - 9) * k] for px, py in st], float)
                        for st in strokes])
        x += right - left
    return out, x * k


def _join(letters: list[list[np.ndarray]]) -> Points:
    """Strokes -> one polyline. Letters go left to right; inside a letter the stroke nearest the
    line drawn so far comes next. To reach a stroke the pen goes back over drawn ink to the
    point nearest it, draws one straight join to the nearest point of the stroke, and draws the
    stroke from there (out to one end, back over itself, on to the other end)."""
    path = None
    for strokes in letters:
        todo = list(strokes)
        while todo:
            if path is None:
                path = [p for p in todo.pop(0)]
                continue
            P = np.asarray(path)
            best = None
            for n, st in enumerate(todo):
                d = np.linalg.norm(P[:, None, :] - st[None, :, :], axis=2)
                d[-1] -= 1e-9                       # ties: no need to go back
                j, m = np.unravel_index(int(d.argmin()), d.shape)
                if best is None or d[j, m] < best[0]:
                    best = (d[j, m], int(j), int(m), n)
            _, j, m, n = best
            st = todo.pop(n)
            path += [p for p in P[j:-1][::-1]]      # back over ink already drawn
            if len(st) - 1 - m <= m:                # shorter end first, then back and on
                path += [p for p in st[m:]] + [p for p in st[-2::-1]]
            else:
                path += [p for p in st[m::-1]] + [p for p in st[1:]]
    return np.asarray(path, float)


def signature_line(text: str, font: str = 'script', height: float = 5.0
                   ) -> tuple[Optional[Points], float]:
    """The signature as one polyline in mm, (0, 0) at the left end of the baseline. None if the
    text has nothing to draw."""
    letters, width = text_strokes(text, font, height)
    if not letters:
        return None, 0.0
    return _join(letters), width


def place_signature(line: Points, width: float, height: float, rect: Box,
                    paper: tuple[float, float], at: str = 'right', gap: float = 2.0,
                    edge: float = 3.0) -> Points:
    """Move the signature under the drawing's rectangle (x0, y0, x1, y1) on the paper, lined up
    with its right (or left) edge; inside the rectangle's corner when there is no room below."""
    x0, y0, x1, y1 = rect
    pw, ph = paper
    base = y1 + gap + height
    if base > ph - edge:                  # no room under the drawing
        base = y1 - gap
    left = x1 - width if at == 'right' else x0
    left = min(max(left, edge), pw - edge - width)
    return line + [left, base]


def splice(P: Points, S: Points) -> tuple[Points, np.ndarray]:
    """Put the signature S into the drawing line P: at the point of P nearest to S, go to S,
    round all of S and back the same way, then carry on along P. Returns (points, inserted mask)."""
    every = max(1, len(S) // SPLICE_SAMPLES)
    d = np.linalg.norm(P[:, None, :] - S[None, ::every, :], axis=2)
    j, kk = np.unravel_index(int(d.argmin()), d.shape)
    k = int(kk) * every
    loop = np.r_[S[k:], S[::-1], S[:k + 1]]
    out = np.r_[P[:j + 1], loop, P[j:]]
    # the second P[j] (back from the signature) is an added point too, so the drawing's own
    # points are exactly the unmarked ones, once each and in order
    mask = np.r_[np.zeros(j + 1, bool), np.ones(len(loop) + 1, bool), np.zeros(len(P) - j - 1, bool)]
    return out, mask
