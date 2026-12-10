"""colour.py - colour layers: split a colour picture into one darkness map per pen, so each pen
gets its own single-line drawing (and G-code file). All layers use the same picture size,
so they are placed identically on the paper and line up; swap the pen between files.

The split works in absorbance (-log of light), where inks of overlapping pens add up: for
every pixel it finds how much of each pen (0..1) best rebuilds the colour, by least squares
kept inside 0..1. No GUI."""
import re
from typing import Any

import numpy as np
from PIL import Image

RGB = tuple[int, int, int]
Pen = tuple[str, RGB]          # (name, ink colour)

# pen name -> colour of its ink on white paper (sRGB 0..255)
PENS: dict[str, RGB] = {
    'black': (25, 25, 30), 'grey': (120, 120, 125), 'brown': (110, 70, 40),
    'red': (205, 35, 45), 'orange': (235, 125, 30), 'yellow': (240, 200, 30),
    'green': (35, 135, 65), 'blue': (35, 70, 175), 'cyan': (0, 155, 205),
    'magenta': (205, 35, 140), 'purple': (110, 45, 150), 'pink': (235, 120, 165),
}
MAX_PENS = 4
LIGHT_FLOOR = 1 / 255          # darkest light value used in the -log (avoids log 0)
ITERATIONS = 60
MIN_LAYER_SHARE = 0.01         # layers with less than this share of the ink are left out


def parse_pens(text: Any) -> list[Pen]:
    """'black, red, #2040a0' -> [(name, (r, g, b)), ...]; '' -> []. Raises ValueError."""
    out = []
    for part in [p.strip().lower() for p in re.split(r'[,;]+', str(text)) if p.strip()]:
        if part in PENS:
            out.append((part, PENS[part]))
        elif re.fullmatch(r'#[0-9a-f]{6}', part):
            out.append((part[1:], tuple(int(part[i:i + 2], 16) for i in (1, 3, 5))))
        else:
            raise ValueError(f'Unknown pen colour "{part}". Use names ({", ".join(PENS)}) '
                             'or #rrggbb, separated by commas.')
    if len(out) > MAX_PENS:
        raise ValueError(f'At most {MAX_PENS} pens.')
    if len({n for n, _ in out}) != len(out):
        raise ValueError('Each pen colour only once.')
    return out


def _absorb(rgb01: np.ndarray) -> np.ndarray:
    """Absorbance (-log of the light) of 0..1 colours."""
    return -np.log(np.clip(rgb01, LIGHT_FLOOR, 1.0))


def split(rgb: np.ndarray, pens: list[Pen]) -> np.ndarray:
    """rgb: H x W x 3 floats 0..1 (white paper = 1). Returns K x H x W amounts 0..1 per pen."""
    H, W, _ = rgb.shape
    A = _absorb(rgb).reshape(-1, 3).T                              # 3 x N
    M = _absorb(np.array([c for _, c in pens], float) / 255).T     # 3 x K
    K = M.shape[1]
    x = np.clip(np.linalg.lstsq(M, A, rcond=None)[0], 0, 1)        # K x N start
    MtM, MtA = M.T @ M, M.T @ A
    step = 1.0 / max(float(np.linalg.eigvalsh(MtM).max()), 1e-9)
    for _ in range(ITERATIONS):                                    # projected gradient
        x = np.clip(x - step * (MtM @ x - MtA), 0, 1)
    return x.reshape(K, H, W).astype(np.float32)


def layer_images(rgb_img: Image.Image, pens: list[Pen]) -> list[Image.Image]:
    """Colour PIL picture -> one grey 'L' picture per pen (black = full amount of that pen)."""
    rgb = np.asarray(rgb_img.convert('RGB'), np.float32) / 255
    return [Image.fromarray((255 * (1 - x) + 0.5).astype(np.uint8), 'L') for x in split(rgb, pens)]


def ink_shares(layers: list[Image.Image], gamma: float = 1.0) -> np.ndarray:
    """Share of the drawing's ink each grey layer picture carries (sums to 1)."""
    mass = np.array([float(((1 - np.asarray(g, np.float32) / 255) ** gamma).sum()) for g in layers])
    return mass / max(float(mass.sum()), 1e-12)


def mix(greys: list[Image.Image], pens: list[Pen]) -> Image.Image:
    """Render of the layers on white paper, as the inks mix: grey 'L' pictures of each pen's
    drawing (same size) -> RGB picture."""
    out = np.ones(np.asarray(greys[0]).shape + (3,), np.float32)
    for g, (_, c) in zip(greys, pens):
        cover = 1 - np.asarray(g, np.float32)[..., None] / 255
        out *= 1 - cover * (1 - np.array(c, np.float32) / 255)
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8), 'RGB')
