"""Signature in the same line: one polyline, under the drawing, spliced in with one short join."""
import numpy as np

import core_export
import signature
import tsp_core as core


def comp():
    rng = np.random.default_rng(1)
    pts = rng.random((400, 2)) * [300, 400]
    return {'W': 300, 'H': 400, 'path_px': pts[np.argsort(pts[:, 1])], 'stipples': 400}


def test_letters_become_one_line_with_short_joins():
    for font in signature.FONTS:
        line, width = signature.signature_line('Ab 12', font, 10)
        assert width > 20 and line.shape[1] == 2
        assert -11 < line[:, 1].min() and line[:, 1].max() < 4      # about one letter high
    assert signature.signature_line('   ', 'plain', 5)[0] is None


def test_signature_goes_under_the_drawing_and_into_the_line():
    s = {**core.DEFAULTS, 'paper': 'A4', 'margin': 20.0}
    plain = core_export.place(comp(), s)
    signed = core_export.place(comp(), {**s, 'signature': 'AK', 'signature_size': 6.0})
    P0, P1 = plain['P_paper'], signed['P_paper']
    assert len(P1) > len(P0)
    new = P1[~(np.isin(P1, P0).all(1))]
    pw, ph = signed['paper']
    assert new[:, 1].min() > P0[:, 1].max() and new[:, 1].max() < ph      # below the drawing
    assert new[:, 0].max() > pw / 2                                         # on the right
    assert signed['info']['area_errors'] == []
    lines = core_export.gcode_lines(signed['P_work'], {**s, 'signature': 'AK'})
    assert lines[-1] == 'M2' and {l.split()[0] for l in lines} <= {'G21', 'G90', 'G0', 'G1', 'M0', 'M2'}


def test_splice_returns_to_the_same_point():
    P = np.array([[0, 0], [10, 0], [20, 0]], float)
    S = np.array([[9, 5], [12, 5]], float)
    out, added = signature.splice(P, S)
    assert np.array_equal(out[~added], P)                # the drawing's own points, once each
    j = np.flatnonzero(added)
    assert np.array_equal(out[j[0] - 1], out[j[-1]])           # leaves and comes back at one point


def test_signature_with_speed_by_area():
    c = {**comp(), 'tone': np.linspace(0, 1, 400)}         # per-point tone, as compute() gives
    s = {**core.DEFAULTS, 'paper': 'A4', 'margin': 20.0, 'signature': 'AK',
         'feed_dark': core.DEFAULTS['feed'] / 2}
    pl = core_export.place(c, s)
    assert len(pl['feeds']) == len(pl['P_paper'])


def test_bad_signature_settings_are_named():
    probs = core_export.check_settings({'signature_font': 'gothic'})
    assert any('Signature' in p for p in probs)
