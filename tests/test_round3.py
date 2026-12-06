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
