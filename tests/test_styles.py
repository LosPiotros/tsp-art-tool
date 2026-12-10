"""Line style plugin system and the styles added on 2026-12-05."""
import numpy as np
import pytest

from engine import image
from engine import style_registry as R
import tsp_core as core

NEW = ['tree', 'scribble', 'circle_spiral', 'flowfield']


def test_registry_lists_every_style_once():
    keys = R.keys()
    assert len(keys) == len(set(keys))
    assert not R.LOAD_ERRORS
    # every plugin module in styles/ (not the _helpers) was loaded
    import pkgutil
    import sys
    import styles
    plugin_modules = [m.name for m in pkgutil.iter_modules(styles.__path__) if not m.name.startswith('_')]
    assert all('styles.' + name in sys.modules for name in plugin_modules)
    assert len(keys) >= len(plugin_modules)
    assert keys[:8] == ('flowing', 'classic', 'circles', 'cells', 'spiral', 'squiggle', 'hilbert',
                        'contour')                     # old order kept for the dropdown
    assert set(NEW) <= set(keys)
    assert R.LOAD_ERRORS == []
    assert core.LINE_STYLES == keys
    assert set(core.LINE_STYLE_LABELS.values()) == set(keys)
    assert core.PATTERN_STYLES == tuple(k for k in keys if R.get(k).kind == 'pattern')


@pytest.mark.parametrize('style', NEW)
def test_new_style_is_one_line_inside_the_picture(face, settings, style):
    s = {**settings, 'line_style': style, 'stipples': 3000, 'generations': 5}
    comp = core.compute(face, s)
    P = comp['path_px']
    assert len(P) > 200 and len(comp['tone']) == len(P) and len(comp['jumps']) == len(P) - 1
    assert np.isfinite(P).all()
    assert P.min() >= -1 and P[:, 0].max() <= comp['W'] + 1 and P[:, 1].max() <= comp['H'] + 1
    assert comp['jumps'].mean() < 0.1                    # mostly one connected stroke
    r = core.export(comp, s)
    assert r['info']['area_errors'] == [] and 'gcode' in r['files']
    text = open(r['files']['gcode'], encoding='utf-8').read().split('\n')
    assert not [ln for ln in text if ln.startswith(('M3', 'M5', 'G0 Z', 'G1 Z', 'S'))]  # no pen lift


def test_tree_walk_covers_every_dot_along_tree_edges():
    from styles import tree
    rng = np.random.default_rng(3)
    pts = rng.random((500, 2)) * 300
    adj = tree.spanning_tree(pts)
    order = tree.walk(pts, adj, 0)
    assert set(order.tolist()) == set(range(500))
    assert len(order) == 2 * 499 + 1 and order[0] == order[-1] == 0   # each edge out and back
    for a, b in zip(order[:-1], order[1:]):
        assert b in adj[a]


def test_a_dropped_in_plugin_works_end_to_end(face, settings):
    def make(inp):
        H, W = inp.shape
        t = np.linspace(0, 1, 400)
        return np.c_[W * t, H * (0.5 + 0.4 * np.sin(20 * t))], None
    R.register(R.LineStyle('test_wave', 'Test wave', 'pattern', make))
    try:
        s = {**settings, 'line_style': 'test_wave', 'stipples': 2000}
        comp = core.compute(face, s)
        assert len(comp['path_px']) == 400 and not comp['jumps'].any()
    finally:
        R.unregister('test_wave')


def test_bad_plugins_are_refused(face, settings):
    with pytest.raises(ValueError):
        R.LineStyle('x', 'X', 'sideways', lambda inp: None)
    with pytest.raises(ValueError):
        R.LineStyle('two words', 'X', 'tsp', lambda inp: None)
    R.register(R.LineStyle('test_empty', 'Empty', 'pattern', lambda inp: (np.zeros((1, 2)), None)))
    try:
        with pytest.raises(ValueError, match='no line'):
            core.compute(face, {**settings, 'line_style': 'test_empty', 'stipples': 2000})
    finally:
        R.unregister('test_empty')
    with pytest.raises(ValueError, match='Unknown line style'):
        core.compute(face, {**settings, 'line_style': 'wiggly'})


# ----------------------------------------------------------------- detail brushes and faces
def _dots_in(comp, box):
    P = comp['path_px'] / [comp['W'], comp['H']]
    x0, y0, x1, y1 = box
    return int(((P[:, 0] > x0) & (P[:, 0] < x1) & (P[:, 1] > y0) & (P[:, 1] < y1)).sum())


LEFT = (0.2, 0.5, 0.45, 0.8)      # a plain grey part of the test face (cheek)
LEFT_STROKE = [(0.24, 0.65), (0.41, 0.65)]


@pytest.mark.parametrize('kind,check', [('more', lambda a, b: b > 1.6 * a),
                                        ('less', lambda a, b: b < 0.7 * a),
                                        ('none', lambda a, b: b == 0)])
def test_detail_brush_changes_dots_there(face, settings, kind, check):
    s = {**settings, 'stipples': 3000, 'generations': 8}
    base = core.compute(face, s)
    prep = {**core.PREP_DEFAULTS, 'strokes': [(kind, 0.08, LEFT_STROKE)]}
    dmap = core.prepare_detail(face.convert('RGB'), prep)
    assert dmap is not None and dmap.shape == (400, 400)
    got = core.compute(face, s, detail_map=dmap)
    inner = (0.27, 0.62, 0.38, 0.68)
    assert check(_dots_in(base, inner), _dots_in(got, inner)), (_dots_in(base, inner), _dots_in(got, inner))


def test_face_boxes_get_more_dots(face, settings):
    s = {**settings, 'stipples': 3000, 'generations': 8}
    prep = {**core.PREP_DEFAULTS, 'face_detail': True, 'faces': [LEFT]}
    dmap = core.prepare_detail(face.convert('RGB'), prep)
    a, b = core.compute(face, s), core.compute(face, s, detail_map=dmap)
    assert _dots_in(b, LEFT) > 1.5 * _dots_in(a, LEFT)
    assert core.prepare_detail(face, {**prep, 'face_detail': False}) is None   # switch off = none


def test_detail_map_follows_the_crop(face):
    prep = {**core.PREP_DEFAULTS, 'crop': (0.5, 0.0, 1.0, 1.0),
            'strokes': [('none', 0.05, [(0.75, 0.5)])]}
    dmap = core.prepare_detail(face.convert('RGB'), prep)
    assert dmap.shape == (400, 200) and dmap[200, 100] == 0 and dmap[50, 20] > 0.9


def test_detail_strokes_do_not_touch_the_cutout():
    from conftest import make_photo
    photo, _ = make_photo()
    box = (0.1, 0.08, 0.9, 0.95)
    image.cv2.setRNGSeed(1)                 # GrabCut's start depends on OpenCV's random state
    a = core.compute_mask(photo, box, [])
    image.cv2.setRNGSeed(1)
    b = core.compute_mask(photo, box, [('none', 0.1, [(0.5, 0.5)]), ('more', 0.1, [(0.2, 0.2)])])
    assert np.array_equal(a, b)


def test_find_faces_on_a_real_photo():
    data = pytest.importorskip('skimage.data')
    if core.face_detector_status():
        pytest.skip(core.face_detector_status())
    from PIL import Image
    faces = core.find_faces(Image.fromarray(data.astronaut()).convert('RGB'))
    assert len(faces) == 1
    x0, y0, x1, y1 = faces[0]
    assert 0.3 < (x0 + x1) / 2 < 0.55 and 0.15 < (y0 + y1) / 2 < 0.3     # her face, top left of centre


def test_find_faces_runs(face):
    assert isinstance(core.find_faces(face.convert('RGB')), list)
    assert isinstance(core.face_detector_status(), str)


# ----------------------------------------------------------------- 33 / 34
def _strokes(n=600, seed=0):
    rng = np.random.default_rng(seed)
    polys = []
    for k in range(n):
        c, a = rng.random(2) * 1000, rng.random() * 6.28
        t = np.linspace(-0.5, 0.5, 5)[:, None]
        polys.append((c + t * 30 * np.array([np.cos(a), np.sin(a)]), False))
    for k in range(40):
        c, t = rng.random(2) * 1000, np.linspace(0, 6.28, 10, endpoint=False)
        polys.append((c + 8 * np.c_[np.cos(t), np.sin(t)], True))
    return polys


def test_two_opt_joining_is_shorter_and_complete():
    from engine import line_styles as L
    polys = _strokes()
    a, ja = L.chain_polylines(polys, improve=False, with_joins=True)
    b, jb = L.chain_polylines(polys, with_joins=True)
    total = sum(len(p) + (1 if closed else 0) for p, closed in polys)
    assert len(a) == len(b) == total
    assert ja.sum() == jb.sum() == len(polys) - 1
    da = np.linalg.norm(np.diff(a, axis=0), axis=1)[ja].sum()
    db = np.linalg.norm(np.diff(b, axis=0), axis=1)[jb].sum()
    assert db < 0.97 * da, (da, db)
    # every stroke is drawn whole: its points appear in order (or reversed) in the line
    pts = {tuple(np.round(p, 6)) for p in b}
    assert all(tuple(np.round(q, 6)) in pts for p, _ in polys for q in p)


@pytest.mark.parametrize('style', ['spiral', 'squiggle', 'hilbert'])
def test_skip_white_leaves_out_the_background(face, settings, style):
    s = {**settings, 'line_style': style, 'stipples': 3000}
    on = core.place(core.compute(face, s), s)['info']['line_length_m']
    off = core.place(core.compute(face, {**s, 'skip_white': False}), s)['info']['line_length_m']
    assert on < 0.95 * off


def test_skip_white_changes_nothing_without_white(settings):
    from PIL import Image
    grey = Image.new('L', (300, 300), 140)
    s = {**settings, 'line_style': 'spiral', 'stipples': 2000}
    a = core.compute(grey, s)['path_px']
    b = core.compute(grey, {**s, 'skip_white': False})['path_px']
    assert np.array_equal(a, b)


def test_contour_jumps_are_only_long_joins(face, settings):
    s = {**settings, 'line_style': 'contour', 'stipples': 3000}
    comp = core.compute(face, s)
    assert comp['jumps'].sum() < 40


def test_jump_mask_with_repeated_points():
    P = np.array([[0, 0], [1, 0], [2, 0], [1, 0], [0, 0], [1, 0], [50, 0], [51, 0]], float)
    assert core.jump_mask(P).tolist() == [False] * 5 + [True, False]
