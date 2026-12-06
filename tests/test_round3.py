"""Round 3 features (2026-12-06): picture levels and sharpening, auto-crop, new styles,
outline + fill, border, start near home for every style, style regions, colour layers,
auto-tune, recent files, tooltips and the Polish interface."""
import numpy as np

import tsp_core as core
from conftest import make_face
from test_gui_flow import app  # noqa: F401  (fixture)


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


# --------------------------------------------------------------- 19: auto-crop
def test_auto_crop_face_has_paper_shape_and_frames_the_face():
    aspect = 210 / 297
    face = (0.4, 0.3, 0.6, 0.5)                     # 200 x 200 px face in a 1000 x 1000 picture
    x0, y0, x1, y1 = core.auto_crop(face, 1000, 1000, aspect)
    w, h = (x1 - x0) * 1000, (y1 - y0) * 1000
    assert abs(w / h - aspect) < 0.01
    assert abs(h - 200 * core.FACE_CROP_HEIGHT) < 1
    assert x0 < 0.4 and x1 > 0.6 and y0 < 0.3 and y1 > 0.5
    assert abs((x0 + x1) / 2 - 0.5) < 1e-6           # face centred left-right


def test_auto_crop_stays_inside_the_picture():
    for box in ((0.0, 0.0, 0.3, 0.3), (0.7, 0.7, 1.0, 1.0), (0.1, 0.1, 0.9, 0.9)):
        for aspect in (0.5, 0.707, 1.414, 3.0):
            for face in (True, False):
                x0, y0, x1, y1 = core.auto_crop(box, 800, 600, aspect, face=face)
                assert 0 <= x0 < x1 <= 1 + 1e-9 and 0 <= y0 < y1 <= 1 + 1e-9
                assert abs((x1 - x0) * 800 / ((y1 - y0) * 600) - aspect) < 0.01


def test_mask_box_and_subject_crop():
    m = np.zeros((100, 200), np.float32)
    m[20:60, 50:90] = 1
    assert core.mask_box(m) == (0.25, 0.2, 0.45, 0.6)
    assert core.mask_box(np.zeros((5, 5))) is None
    x0, y0, x1, y1 = core.auto_crop(core.mask_box(m), 200, 100, 1.0, face=False)
    assert x0 <= 0.25 and x1 >= 0.45 and y0 <= 0.2 and y1 >= 0.6


def test_drawing_aspect_follows_paper_and_margin():
    assert abs(core.drawing_aspect({'paper': 'A4'}) - 210 / 297) < 1e-9
    assert abs(core.drawing_aspect({'paper': 'A4', 'orientation': 'landscape', 'margin': 10})
               - 277 / 190) < 1e-9


# --------------------------------------------------------------- 20: recent files, drop
def test_recent_list_newest_first_no_repeats(tmp_path):
    import ui_prefs
    p = ui_prefs.load()
    assert p['recent'] == [] and p['theme'] == 'light' and p['language'] == 'en'
    for name in ('a.png', 'b.tspart', 'A.PNG'):
        p = ui_prefs.add_recent(p, str(tmp_path / name))
    assert ui_prefs.save(p) == ''
    back = ui_prefs.load()
    assert [str(x).lower() for x in back['recent']] == [str(tmp_path / 'a.png').lower(),
                                                         str(tmp_path / 'b.tspart').lower()]
    for i in range(30):
        p = ui_prefs.add_recent(p, str(tmp_path / f'{i}.png'))
    assert len(p['recent']) == ui_prefs.RECENT_MAX


def test_ui_prefs_survive_a_broken_file(tmp_path):
    import ui_prefs
    with open(ui_prefs.PATH, 'w', encoding='utf-8') as f:
        f.write('{not json')
    assert ui_prefs.load()['recent'] == []
    assert ui_prefs.kind_of('x.JPG') == 'picture' and ui_prefs.kind_of('x.tspart') == 'project'
    assert ui_prefs.kind_of('x.gcode') is None


def test_gui_drop_opens_picture_and_auto_crop(app, tmp_path):
    from conftest import make_photo
    from test_gui_flow import pump
    photo, _ = make_photo()
    pic = str(tmp_path / 'żółw kot.png')
    photo.save(pic)
    app._dropped([str(tmp_path / 'notes.txt'), pic])
    pump(app, lambda: app.photo_small is not None)
    assert app.v['image'].get() == pic
    assert app.ui['recent'][0].lower() == pic.lower()
    app.prep['box'] = (0.1, 0.1, 0.9, 0.9)
    app._auto_crop()
    assert app.prep['crop'] is not None
    x0, y0, x1, y1 = app.prep['crop']
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    app._fill_recent()
    assert app.recent_menu.index('end') >= 1


# --------------------------------------------------------------- 5, 16, 18: new styles
NEW_STYLES = ('harmonograph', 'spiral_dots', 'art_spirograph', 'art_rose', 'art_dragon', 'art_koch')


def test_new_styles_are_registered_and_bundled():
    import styles
    import style_registry
    assert not style_registry.LOAD_ERRORS
    for key in NEW_STYLES:
        assert key in core.LINE_STYLES
    for mod in ('harmonograph', 'spiral_dots', 'pattern_art'):
        assert mod in styles.BUNDLED


def test_new_styles_make_one_line_inside_the_picture():
    g = make_face(300)
    for key in NEW_STYLES:
        c = core.compute(g, {**core.DEFAULTS, 'line_style': key, 'stipples': 4000,
                             'generations': 5}, quick=True)
        P = c['path_px']
        assert len(P) > 50, key
        assert (P >= 0).all() and (P[:, 0] <= c['W']).all() and (P[:, 1] <= c['H']).all(), key
        assert c['jumps'].shape == (len(P) - 1,), key


def test_pattern_art_works_on_a_blank_page():
    from PIL import Image
    blank = Image.new('L', (700, 990), 255)
    for key in ('art_spirograph', 'art_rose', 'art_dragon', 'art_koch'):
        s = {**core.DEFAULTS, 'line_style': key}
        pl = core.place(core.compute(blank, s, quick=True), s)
        assert not pl['info']['area_errors'], key
        assert pl['info']['line_length_m'] > 0.3, key


def test_pattern_art_gets_more_intricate_with_more_detail():
    import importlib
    art = importlib.import_module('styles.pattern_art')
    for fn in (art.spirograph, art.rose, art.dragon, art.koch):
        assert len(fn(100000)) >= len(fn(3000)), fn.__name__
    K = art.koch(30000)
    assert np.allclose(K[0], K[-1])                     # the snowflake closes


def test_spiral_dots_darker_dots_get_bigger_spirals():
    import importlib
    sd = importlib.import_module('styles.spiral_dots')
    dots = np.array([[10.0, 10.0], [30.0, 10.0], [50.0, 10.0]])
    path, starts = sd.spirals_path(dots, np.array([0.0, 1.0, 0.0]))
    light = path[starts[0]:starts[1]]
    dark = path[starts[1]:starts[2]]
    assert len(dark) > len(light)
    assert np.linalg.norm(dark - dots[1], axis=1).max() > np.linalg.norm(light - dots[0], axis=1).max()


def test_blank_page_has_the_drawing_shape():
    im = core.blank_page({'paper': 'A4', 'orientation': 'landscape'})
    assert abs(im.width / im.height - 297 / 210) < 0.01
    assert im.getextrema() == ((255, 255), (255, 255), (255, 255))


def test_gui_blank_page_picks_an_art_style(app, monkeypatch, tmp_path):
    import tsp_gui
    from test_gui_flow import pump
    monkeypatch.setattr(tsp_gui, 'HOME', str(tmp_path))
    app._blank_page()
    pump(app, lambda: app.photo_small is not None)
    assert app._settings()['line_style'] == 'art_spirograph'
    assert 'blank page' in app.v['image'].get()


# --------------------------------------------------------------- 7: border
def test_border_loops_are_closed_and_stay_in_their_box():
    import borders
    box = (10.0, 20.0, 110.0, 170.0)
    for style in ('plain', 'wavy', 'meander'):
        L = borders.loop(box, style)
        assert np.allclose(L[0], L[-1]), style
        assert (L[:, 0] >= 10 - 1e-9).all() and (L[:, 0] <= 110 + 1e-9).all()
        assert (L[:, 1] >= 20 - 1e-9).all() and (L[:, 1] <= 170 + 1e-9).all()
        depth = np.minimum.reduce([L[:, 0] - 10, 110 - L[:, 0], L[:, 1] - 20, 170 - L[:, 1]])
        assert depth.max() <= borders.DEPTH[style] + 1e-9, style      # only swings inwards
    assert borders.border_line(box, 'off', np.zeros(2)) is None


def test_border_starts_next_to_the_drawing_and_keeps_its_gap(face, settings):
    s = {**settings, 'stipples': 3000, 'generations': 5, 'paper': 'A5', 'start_at': 'top'}
    comp = core.compute(face, s)
    plain = core.place(comp, s)
    for style in ('plain', 'double', 'wavy', 'meander'):
        b = {**s, 'border': style, 'border_gap': 6.0}
        pl = core.place(comp, b)
        assert not pl['info']['area_errors'], style
        P, J = pl['P_paper'], np.asarray(comp['jumps'])
        n_frame = len(pl['P_paper']) - len(plain['P_paper'])
        frame, drawing = P[:n_frame], P[n_frame:]
        # the drawing keeps the gap (and the pattern depth) from the frame on every side
        lo, hi = drawing.min(0), drawing.max(0)
        assert lo[0] - frame[:, 0].min() >= 6.0 - 0.01 and frame[:, 0].max() - hi[0] >= 6.0 - 0.01
        # one move from the frame into the drawing, short-ish (gap + depth + a little)
        step = np.linalg.norm(drawing[0] - frame[-1])
        assert step < 6.0 + 3.0 + 15.0, (style, step)
        assert pl['info']['long_jumps'] == plain['info']['long_jumps'] + 1
    # the frame is also refused when it leaves the drawing area
    far = core.place(comp, {**s, 'border': 'plain', 'paper': 'A3', 'paper_top_y': 200.0})
    assert far['info']['area_errors']


def test_border_settings_are_checked():
    assert core.check_settings({**core.DEFAULTS, 'border': 'zigzag'})
    assert core.check_settings({**core.DEFAULTS, 'border_gap': -1.0})
    assert not core.check_settings({**core.DEFAULTS, 'border': 'meander', 'border_gap': 3.0})


# --------------------------------------------------------------- 24: start near home, every style
def test_pattern_lines_start_where_asked(face, settings):
    for style in ('spiral', 'squiggle', 'harmonograph', 'outline_fill'):
        firsts = {}
        for where in ('top', 'bottom'):
            c = core.compute(face, {**settings, 'line_style': style, 'stipples': 3000,
                                    'generations': 5, 'start_at': where}, quick=True)
            firsts[where] = c['path_px'][0][1]
        assert firsts['top'] < firsts['bottom'], style


def test_orient_line_reverses_or_turns_a_loop():
    s = {**core.DEFAULTS}
    P = np.array([[50.0, 90.0], [50.0, 50.0], [50.0, 10.0]])
    J = np.array([True, False])
    Q, K = core.orient_line(P, J, 'top', 'auto', 100, 100, s)
    assert Q[0][1] == 10 and list(K) == [False, True]
    Q, _ = core.orient_line(P, J, 'auto', 'top', 100, 100, s)        # end at the top
    assert Q[-1][1] == 10
    ring = np.array([[10.0, 50], [50, 10], [90, 50], [50, 90], [10, 50]])
    Q, _ = core.orient_line(ring, np.zeros(4, bool), 'bottom', 'auto', 100, 100, s)
    assert tuple(Q[0]) == (50, 90) and tuple(Q[-1]) == (50, 90)
    Q, _ = core.orient_line(P, J, 'auto', 'auto', 100, 100, s)
    assert Q is P


# --------------------------------------------------------------- 15: outline + fill
def test_outline_fill_traces_the_edges(face, settings):
    import importlib
    of = importlib.import_module('styles.outline_fill')
    c = core.compute(face, {**settings, 'line_style': 'outline_fill', 'stipples': 4000,
                            'generations': 5})
    spacing = np.sqrt(c['W'] * c['H'] / 4000)
    from PIL import Image
    gp = np.asarray(face.resize((c['W'], c['H']), Image.Resampling.LANCZOS), np.uint8)
    edge = of.resample(of.edge_polys(gp, spacing), of.EDGE_STEP * spacing)
    assert len(edge) > 50
    from scipy.spatial import cKDTree
    d, _ = cKDTree(c['path_px']).query(edge)
    assert np.median(d) < 1e-6                            # the line passes every edge point


# --------------------------------------------------------------- 17: second style by region
def test_prepare_region_paints_and_crops():
    from PIL import Image
    im = Image.new('RGB', (400, 200), 'white')
    assert core.prepare_region(im, {'strokes': [('more', 0.02, [(0.5, 0.5)])]}) is None
    prep = {'strokes': [('style2', 0.05, [(0.1, 0.5), (0.3, 0.5)])]}
    m = core.prepare_region(im, prep)
    assert m.shape == (200, 400) and m[100, 80] == 1 and m[100, 300] == 0
    cropped = core.prepare_region(im, {**prep, 'crop': (0.0, 0.0, 0.5, 1.0)})
    assert cropped.shape == (200, 200)


def test_split_region_and_join_lines():
    dens = np.ones((10, 20))
    region = np.zeros((5, 10))
    region[:, :5] = 1
    a, b = core.split_region(dens, region)
    assert a[:, :10].sum() == 0 and b[:, 10:].sum() == 0 and (a + b == dens).all()
    A = np.array([[0.0, 0], [1, 0]])
    B = np.array([[9.0, 0], [2, 0]])                    # its far end is nearer: turned round
    P, J = core.join_lines(A, np.array([False]), B, np.array([True]), spacing=1.0)
    assert P.tolist() == [[0, 0], [1, 0], [2, 0], [9, 0]]
    assert J.tolist() == [False, False, True]


def test_two_styles_draw_their_own_areas(face, settings):
    prep = {'strokes': [('style2', 0.2, [(0.25, 0.1), (0.25, 0.9)])]}   # left half-ish
    region = core.prepare_region(face.convert('RGB'), prep)
    s = {**settings, 'line_style': 'flowing', 'line_style2': 'spiral', 'stipples': 3000,
         'generations': 5}
    c = core.compute(face, s, region_map=region)
    assert c['region_map'] and c['compute_settings']['line_style2'] == 'spiral'
    one = core.compute(face, {**s, 'line_style2': 'none'}, region_map=region)
    assert not one['region_map'] and 'line_style2' not in one['compute_settings']
    assert len(c['path_px']) - 1 == len(c['jumps'])
    pl = core.place(c, s)
    assert not pl['info']['area_errors']
    assert not core.check_settings(s)
    assert core.check_settings({**s, 'line_style2': 'nope'})


def test_gui_second_style_brush(app, tmp_path):
    from conftest import make_photo
    from test_gui_flow import drag, pump
    photo, _ = make_photo()
    pic = str(tmp_path / 'p.png')
    photo.save(pic)
    app._open_picture(pic)
    pump(app, lambda: app._disp is not None)
    drag(app, 'style2', (0.2, 0.2), (0.4, 0.8))
    assert app.region_small is not None
    app.v['line_style2'].set(app.v['line_style2'].get())    # label round-trip
    from tsp_gui import to_label
    app.v['line_style2'].set(to_label('line_style2', 'spiral'))
    assert app._settings()['line_style2'] == 'spiral'
    pump(app, lambda: app.quick_shown[1] == 'quick', timeout=60)


# --------------------------------------------------------------- 8: colour layers
def test_parse_pens():
    import colour
    assert colour.parse_pens('') == []
    assert [n for n, _ in colour.parse_pens('Black; red , #2040A0')] == ['black', 'red', '2040a0']
    for bad in ('black, gold', 'red, red', 'a,b,c,d,e', '#12345'):
        try:
            colour.parse_pens(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    assert core.check_settings({**core.DEFAULTS, 'pens': 'black, gold'})


def test_split_recovers_pure_pens_and_white():
    import colour
    pens = colour.parse_pens('black, red, blue')
    cols = np.array([[255, 255, 255]] + [c for _, c in pens], float) / 255
    x = colour.split(cols[None, :, :], pens)                # 1 x 4 picture
    assert x.shape == (3, 1, 4)
    assert np.allclose(x[:, 0, 0], 0, atol=0.02)               # white: no ink
    for k in range(3):
        assert x[k, 0, k + 1] > 0.9                         # pure pen k: mostly pen k
        assert np.delete(x[:, 0, k + 1], k).max() < 0.15


def test_colour_layers_export_one_file_per_pen(settings, tmp_path):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (300, 300), 'white')
    d = ImageDraw.Draw(im)
    d.ellipse((20, 20, 160, 160), fill=(205, 35, 45))
    d.rectangle((150, 150, 280, 280), fill=(35, 70, 175))
    s = {**settings, 'pens': 'black, red, blue', 'stipples': 4000, 'generations': 5,
         'name': 'kolory żółw'}
    comps = core.compute_layers(core.prepare_rgb(im, {}), s)
    assert [c['pen'][0] for c in comps] == ['red', 'blue']      # black has no ink: left out
    r = core.export_layers(comps, s)
    assert sorted(r['files']) == ['gcode', 'gcode_2', 'preview']
    assert r['files']['gcode'].endswith('kolory żółw_1-red.gcode')
    assert r['files']['gcode_2'].endswith('kolory żółw_2-blue.gcode')
    import os
    for k in ('gcode', 'gcode_2', 'preview'):
        assert os.path.isfile(r['files'][k])
    assert r['info']['pens'] == 'red, blue' and not r['info']['area_errors']
    g1 = open(r['files']['gcode'], encoding='utf-8').read().split('\n')
    assert g1[:3] == ['G21', 'G90', 'G1 F1200'] and 'M0' in g1 and g1[-2] == 'M2'
    # both layers placed alike: same picture size -> same fit
    assert comps[0]['W'] == comps[1]['W'] and comps[0]['H'] == comps[1]['H']
    px = np.asarray(r['colour_preview'])
    assert px[..., 0].mean() > px[..., 2].mean() - 30            # some red ink shows


def test_gui_colour_preview(app, tmp_path):
    from PIL import Image, ImageDraw
    from test_gui_flow import pump
    im = Image.new('RGB', (300, 300), 'white')
    ImageDraw.Draw(im).ellipse((30, 30, 270, 270), fill=(205, 35, 45))
    pic = str(tmp_path / 'red.png')
    im.save(pic)
    app._open_picture(pic)
    app.v['pens'].set('black, red')
    pump(app, lambda: app.prepared_rgb_small is not None)
    pump(app, lambda: app.quick_shown[1] == 'quick' and app.quick is not None, timeout=90)
    assert app.quick[0].mode == 'RGB'


def test_gui_colour_generate_and_reexport(app, tmp_path):
    import os
    from PIL import Image, ImageDraw
    from test_gui_flow import pump
    im = Image.new('RGB', (300, 300), 'white')
    d = ImageDraw.Draw(im)
    d.ellipse((30, 30, 200, 200), fill=(205, 35, 45))
    d.rectangle((150, 150, 290, 290), fill=(25, 25, 30))
    pic = str(tmp_path / 'two.png')
    im.save(pic)
    app._open_picture(pic)
    for k, v in (('pens', 'black, red'), ('stipples', '3000'), ('generations', '5'), ('paper', 'A5')):
        app.v[k].set(v)
    app._start()
    pump(app, lambda: not app.busy and app.result is not None, timeout=180)
    r = app.result
    assert len(r['layers']) == 2 and app.comp_layers is not None
    assert os.path.isfile(r['files']['gcode']) and os.path.isfile(r['files']['gcode_2'])
    assert r['before_after'][1].mode == 'RGB'
    app.v['margin'].set('10')
    app._reexport()
    assert app.result['layers'][0]['P_paper'].min() >= 10 - 1e-6
    assert not app.boxes


# --------------------------------------------------------------- 2: auto-tune
def test_tune_score_prefers_a_matching_tone(face, settings):
    s = {**settings, 'stipples': 8000, 'paper': 'A5'}
    good = core.compute(face, {**s, 'gamma': 2.0}, quick=True)
    flat = core.compute(face, {**s, 'gamma': 0.3, 'white_cutoff': 0.0}, quick=True)
    assert core.tune_score(face, good, {**s, 'gamma': 2.0}) < core.tune_score(face, flat, {**s, 'gamma': 0.3})


def test_auto_tune_returns_the_best_pair(face, settings):
    best, table = core.auto_tune(face, {**settings, 'stipples': 8000, 'paper': 'A5'})
    assert set(best) == {'gamma', 'white_cutoff'}
    assert table[0][0] == min(t[0] for t in table) and (table[0][1], table[0][2]) == tuple(best.values())
    assert len(table) == len({(g, c) for _, g, c in table}) >= 9
    import pytest
    with pytest.raises(ValueError):
        core.auto_tune(face, {**settings, 'tone_model': 'ink'})


def test_gui_auto_tune_applies_and_can_be_undone(app, tmp_path):
    from test_gui_flow import pump
    from conftest import make_face
    pic = str(tmp_path / 'f.png')
    make_face(300).convert('RGB').save(pic)
    app._open_picture(pic)
    app.v['stipples'].set('6000')
    app.v['gamma'].set('0.9')
    app._flush()
    app._auto_tune()
    pump(app, lambda: str(app.tune_btn.cget('state')) == 'normal', timeout=120)
    assert 'Auto-tune: contrast' in app.status.cget('text')
    tuned = app.v['gamma'].get()
    app._flush()
    app._undo()
    assert app.v['gamma'].get() != tuned or tuned == '0.9'


# --------------------------------------------------------------- 14, 25: keys, dark mode, tooltips
def test_every_setting_has_a_tip():
    import tips
    for k in core.DEFAULTS:
        if k not in ('image', 'area_x_margin', 'area_y_min', 'tension_y'):   # no field in the window
            assert k in tips.TIPS, k
    for k in ('soft', 'brightness', 'contrast', 'sharpen', 'black', 'white', 'face_detail', 'cutout'):
        assert k in tips.TIPS, k


def test_gui_tips_keys_and_dark_mode(app):
    import tips
    import ui_prefs
    n = tips.attach_all(app, {str(v): k for k, v in app.v.items()})
    assert n >= 30
    app._apply_theme(True, save=True)
    assert app.cv_pic.cget('background') == '#3a3c42'
    assert ui_prefs.load()['theme'] == 'dark'
    app._apply_theme(False, save=True)
    assert app.cv_pic.cget('background') != '#3a3c42'
    assert ui_prefs.load()['theme'] == 'light'
    for seq in ('<Control-Key-3>', '<Control-g>', '<F5>', '<Control-o>', '<Control-e>', '<Escape>'):
        assert app.bind_all(seq), seq          # (key events need window focus: not sent here)
