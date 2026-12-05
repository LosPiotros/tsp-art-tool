"""Before / after view (24), live draft preview (58) and the safe-to-plot label (13)."""
import os
import time

import numpy as np
import pytest

import tsp_core as core
from conftest import make_face


@pytest.mark.parametrize('pen', [0.1, 0.3, 0.8])
def test_render_true_gives_the_real_ink_cover(pen):
    # parallel lines 2 mm apart on a 100 x 100 mm paper: ink cover = pen / 2 mm
    P = []
    for k, y in enumerate(np.arange(5, 95, 2.0)):
        xs = (5, 95) if k % 2 == 0 else (95, 5)
        P += [(xs[0], y), (xs[1], y)]
    P = np.array(P, float)
    img = np.asarray(core.render_true(P, 100, 100, pen, px_per_mm=3), float)
    cover = 1 - img[30:270, 30:270].mean() / 255
    assert abs(cover - pen / 2) < 0.25 * pen / 2 + 0.01, cover


def test_picture_lands_where_the_drawing_goes(settings):
    face = make_face(400)
    s = {**settings, 'stipples': 2000, 'generations': 5}
    pl = core.place(core.compute(face, s), s)
    pic = np.asarray(core.picture_on_paper(face, s, 3))
    ys, xs = np.nonzero(pic < 250)
    lo, hi = pl['P_paper'].min(0) * 3, pl['P_paper'].max(0) * 3
    assert abs(xs.min() - lo[0]) < 6 and abs(xs.max() - hi[0]) < 6
    assert abs(ys.min() - lo[1]) < 6 and abs(ys.max() - hi[1]) < 6


@pytest.fixture
def app(tmp_path, monkeypatch):
    import tsp_gui
    monkeypatch.setattr(tsp_gui, 'CONFIG', str(tmp_path / 'config.json'))
    monkeypatch.setattr(tsp_gui, 'PRESETS', str(tmp_path / 'presets.json'))
    a = tsp_gui.App()
    a.withdraw()
    yield a
    a.destroy()


def pump(app, sec, until=None):
    t = time.time()
    while time.time() - t < sec:
        app.update()
        if until and until():
            return True
        time.sleep(0.01)
    return False


def test_draft_preview_comes_first_then_the_quick_one(app, tmp_path):
    import tsp_gui
    p = str(tmp_path / 'face.png')
    make_face(500).convert('RGB').save(p)
    app._open_picture(p)
    pump(app, 2.5)
    shown = []
    orig = app._draw_quick
    app._draw_quick = lambda: (shown.append(app.quick[2] if app.quick else None), orig())
    label = next(k for k, v in tsp_gui.core.LINE_STYLE_LABELS.items() if v == 'spiral')
    app.v['line_style'].set(label)
    assert pump(app, 6, until=lambda: 'quick' in shown)
    assert shown[0] == 'draft' and shown[-1] == 'quick'


def test_safe_label_follows_the_placement(app):
    pump(app, 0.3)
    assert app.safe_lbl.cget('text').startswith('Safe to plot')
    app.v['paper_top_y'].set('400')
    pump(app, 0.3)
    assert 'sticks out' in app.safe_lbl.cget('text')
    app.v['m28'].set('abc')
    pump(app, 0.3)
    assert 'Cannot check' in app.safe_lbl.cget('text')


def test_before_after_view_after_generate(app, tmp_path):
    p = str(tmp_path / 'face.png')
    make_face(400).convert('RGB').save(p)
    app._open_picture(p)
    app.v['stipples'].set('2000')
    app.v['generations'].set('5')
    app.v['out_dir'].set(str(tmp_path))
    app.v['gcode_dir'].set(str(tmp_path))
    app._start()
    assert pump(app, 120, until=lambda: app.result is not None)
    before, after = app.result['before_after']
    assert before.size == after.size
    app.views.select(app.cv_ba)
    pump(app, 0.3)
    assert app._ba_box is not None
    assert os.path.isfile(app.result['files']['gcode'])
