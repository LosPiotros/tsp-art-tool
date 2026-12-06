"""Round 3 features (2026-12-06): picture levels and sharpening, auto-crop, new styles,
outline + fill, border, start near home for every style, style regions, colour layers,
auto-tune, recent files, tooltips and the Polish interface."""
import numpy as np

import tsp_core as core
from conftest import make_face


# --------------------------------------------------------------- 3: levels and sharpen
def test_levels_sharpen_defaults_change_nothing():
    g = np.random.default_rng(1).random((40, 60)).astype(np.float32)
    assert np.allclose(core.levels_sharpen(g), g)


def test_levels_stretch_the_tones():
    g = np.linspace(0, 1, 101, dtype=np.float32)[None, :]
    out = core.levels_sharpen(g, black=20, white=80)
    assert out[0, 20] == 0 and out[0, 80] == 1
    assert abs(out[0, 50] - 0.5) < 1e-6
    assert (out[0, :20] == 0).all() and (out[0, 80:] == 1).all()


def test_sharpen_raises_local_contrast_and_stays_in_range():
    im = make_face(200)
    g = np.asarray(im, np.float32) / 255
    out = core.levels_sharpen(g, sharpen=100)
    assert out.min() >= 0 and out.max() <= 1
    edge = np.abs(np.diff(out, axis=1)).max()
    assert edge > np.abs(np.diff(g, axis=1)).max() * 0.99
    assert np.abs(out - g).mean() > 0.001


def test_prepare_uses_levels(face):
    rgb = face.convert('RGB')
    plain = np.asarray(core.prepare(rgb, {}), float)
    harder = np.asarray(core.prepare(rgb, {'black': 30, 'white': 70}), float)
    assert plain.min() > 20 and harder.min() == 0          # the dark eyes become pure black
    assert harder.max() == 255
    assert np.array_equal(np.asarray(core.prepare(rgb, {'sharpen': 0, 'black': 0, 'white': 100})),
                          plain.astype(np.uint8))
