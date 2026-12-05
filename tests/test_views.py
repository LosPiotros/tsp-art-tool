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


def test_history_jump_and_labels():
    from history import History, describe_change
    h = History(0)
    for k in (1, 2, 3):
        h.record(k, f'step {k}')
    assert h.jump(1) == 1
    assert h.timeline() == [('Start', False), ('step 1', True), ('step 2', False), ('step 3', False)]
    assert h.redo() == 2 and h.jump(3) == 3 and h.jump(3) is None
    h.jump(0)
    h.record(9, 'new')
    assert [lab for lab, _ in h.timeline()] == ['Start', 'new']
    a = {'v': {'stipples': '30000'}, 'prep': {'strokes': []}, 'mask': None}
    b = {'v': {'stipples': '20000'}, 'prep': {'strokes': [('more', 0.02, [(0.1, 0.1)])]}, 'mask': None}
    assert describe_change(a, b) == 'stipples = 20000, more brush stroke'


def test_history_panel_jumps_back(app):
    pump(app, 0.3)
    app.v['stipples'].set('12345')
    app._flush()
    app.v['gamma'].set('1.5')
    app._flush()
    assert app.hist_list.size() == 3 and 'gamma' in app.hist_list.get(2)
    app.hist_list.selection_clear(0, 'end')
    app.hist_list.selection_set(1)
    app._history_jump()
    assert app.v['gamma'].get() != '1.5' and app.v['stipples'].get() == '12345'
    assert app.hist_list.curselection() == (1,)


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


def test_variant_settings(settings):
    styles = core.variants(settings, 'style')
    assert [v for _, v, _ in styles] == list(core.LINE_STYLES)
    gam = core.variants({**settings, 'gamma': 2.5}, 'gamma')
    assert 2.5 in [v for _, v, _ in gam] and all(0 < v <= 10 for _, v, _ in gam)
    assert all(vs['gamma'] == v and not core.check_settings(vs) for _, v, vs in gam)
    with pytest.raises(ValueError, match='gamma tone model'):
        core.variants({**settings, 'tone_model': 'ink'}, 'gamma')
    assert [v for _, v, _ in core.variants(settings, 'smooth')] == ['off', 'light', 'strong']


def test_variants_view_makes_previews_and_click_uses_one(app, tmp_path):
    import tsp_gui
    p = str(tmp_path / 'face.png')
    make_face(400).convert('RGB').save(p)
    app._open_picture(p)
    pump(app, 1.0)
    app.var_kind.set(core.VARIANT_KINDS['smooth'])
    app.views.select(app.var_box)
    app._make_variants()
    assert pump(app, 60, until=lambda: all(it['img'] is not None for it in app.var_items))
    assert len(app.var_items) == 3 and 'Click one' in app.var_lbl.cget('text')
    pump(app, 0.3)
    x0, y0, x1, y1 = app.var_cells[2]
    app._variant_click(type('E', (), {'x': (x0 + x1) / 2, 'y': (y0 + y1) / 2})())
    assert tsp_gui.core.SMOOTH_LABELS[app.v['smooth'].get()] == 'strong'
