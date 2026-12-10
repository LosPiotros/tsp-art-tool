"""Which line style suits a picture: a quick look at it, then plain rules (no learning).

recommend(gray, faces) -> [{'key': style key, 'reason': why}, ...], best first, three styles.
The rules use a small copy of the prepared picture (as the drawing will see it):
  subject on white paper (e.g. a cut-out)  -> Silhouette + fill, Strong outline + fill, Flowing
  face (a portrait)                        -> Flowing, Outline + fill, Spiral
  few grey tones and hard edges (graphics) -> Contour, Outline + fill, Flowing
  little contrast (a soft photo)           -> Spiral, Circles, Flowing
  much fine texture (fur, grass, foliage)  -> Flow-field, Flowing, Scribble
  anything else                            -> Flowing, Circles, Tree
"""
from typing import Any, Sequence

import numpy as np

SIDE = 256                  # analysed size (long side, px)
SOFT_STD = 38               # grey spread below this = little contrast (0..255 scale)
GRAPHIC_MID = 0.25          # share of mid-greys below this ...
GRAPHIC_EDGES = 0.06        # ... with this share of hard edges = a graphic or drawing
WHITE = 245                 # a grey level at least this is white paper
WHITE_FRAME = 0.9           # share of white round the picture's edge for a subject on white
TEXTURE_EDGES = 0.18        # share of edge pixels above this = much fine texture
EDGE_STEP = 40              # a step of this many grey levels to the next pixel is an edge

RULES = {
    'subject': [('silhouette_fill', 'The subject is on white: a clean outline round it, dots inside.'),
                ('strong_outline', 'Bold lines for its outline and features.'),
                ('flowing', 'Dots work for any picture.')],
    'portrait': [('flowing', 'A face: fine dots keep it soft and easy to recognise.'),
                 ('outline_fill', 'Clean lines round the face, dots for its shading.'),
                 ('spiral', 'One calm spiral suits a face.')],
    'graphic': [('contour', 'Few grey tones and hard edges: lines follow them best.'),
                ('outline_fill', 'Lines for the edges, dots for the dark areas.'),
                ('flowing', 'Dots work for any picture.')],
    'soft': [('spiral', 'Little contrast: one spiral shows soft changes well.'),
             ('circles', 'Loops give a soft halftone look.'),
             ('flowing', 'Dots work for any picture.')],
    'texture': [('flowfield', 'Much fine texture: strokes follow it like an engraving.'),
                ('flowing', 'Dots work for any picture.'),
                ('scribble', 'Loops give texture a hand-drawn feel.')],
    'general': [('flowing', 'Dots joined by the shortest line: the classic look.'),
                ('circles', 'Loops give a halftone look.'),
                ('tree', 'Branches through the dots look organic.')],
}


def measure(gray: np.ndarray) -> dict[str, float]:
    """Numbers the rules use, from a PIL 'L' image: grey spread, mid-grey share, edge share."""
    im = gray.copy()
    im.thumbnail((SIDE, SIDE))
    a = np.asarray(im, np.int16)
    edges = (np.abs(np.diff(a, axis=0))[:, :-1] >= EDGE_STEP) | (np.abs(np.diff(a, axis=1))[:-1, :] >= EDGE_STEP)
    return {'std': float(a.std()), 'mid': float(((a > 60) & (a < 195)).mean()), 'edges': float(edges.mean())}


def on_white(gray: np.ndarray) -> bool:
    """True when the picture's edge is white paper all round but the picture is not empty:
    a subject on its own, e.g. after a cut-out."""
    im = gray.copy()
    im.thumbnail((SIDE, SIDE))
    a = np.asarray(im)
    b = max(2, round(0.04 * min(a.shape)))
    frame = np.r_[a[:b].ravel(), a[-b:].ravel(), a[:, :b].ravel(), a[:, -b:].ravel()]
    return (frame >= WHITE).mean() >= WHITE_FRAME and (a >= WHITE).mean() < 0.85


def kind(gray: np.ndarray, faces: Sequence[Any] = ()) -> str:
    """'subject', 'portrait', 'graphic', 'soft', 'texture' or 'general'."""
    if on_white(gray):
        return 'subject'
    if faces:
        return 'portrait'
    m = measure(gray)
    if m['mid'] < GRAPHIC_MID and m['edges'] >= GRAPHIC_EDGES:
        return 'graphic'
    if m['std'] < SOFT_STD:
        return 'soft'
    if m['edges'] > TEXTURE_EDGES:
        return 'texture'
    return 'general'


def recommend(gray: np.ndarray, faces: Sequence[Any] = ()) -> list[dict[str, str]]:
    """The three styles that suit this picture best, best first, each with a short reason."""
    return [{'key': k, 'reason': r} for k, r in RULES[kind(gray, faces)]]
