"""Silhouette + fill and Strong outline + fill."""
import importlib

import numpy as np
import pytest
from PIL import Image

import tsp_core as core


@pytest.fixture
def blob():
    yy, xx = np.mgrid[0:300, 0:240]
    a = np.where((xx - 120) ** 2 / 80 ** 2 + (yy - 150) ** 2 / 110 ** 2 < 1, 70 + (xx % 40), 255)
    return Image.fromarray(a.astype(np.uint8))


def test_silhouette_runs_round_the_subject(blob):
    sub = importlib.import_module('styles.subject')
    dens = np.asarray(blob, float) < 250
    polys = sub.silhouette_polys(dens.astype(float), 6.0)
    assert len(polys) == 1
    a, closed = polys[0]
    r = (a[:, 0] - 120) ** 2 / 80 ** 2 + (a[:, 1] - 150) ** 2 / 110 ** 2
    assert closed and np.all(np.abs(np.sqrt(r) - 1) < 0.08)               # on the ellipse's edge
    assert sub.silhouette_polys(np.ones((100, 100)), 5.0) == []            # no background: none


@pytest.mark.parametrize('style', ['silhouette_fill', 'strong_outline'])
def test_one_line_inside_the_picture(blob, style):
    s = {**core.DEFAULTS, 'line_style': style, 'stipples': 2000, 'generations': 10}
    c = core.compute(blob, s)
    P = c['path_px']
    assert len(P) > 1000 and P.min() >= 0 and P[:, 0].max() <= c['W'] and P[:, 1].max() <= c['H']
