"""Engine tests (no GUI)."""
import math
import os
import re

import numpy as np
import pytest
from PIL import Image

import tsp_core as core
from engine.machine import MachineConfig
from conftest import make_face, make_photo

G1 = re.compile(r'^G1 X-?\d+\.\d{2} Y-?\d+\.\d{2}$')
G0 = re.compile(r'^G0 X-?\d+\.\d{2} Y-?\d+\.\d{2}$')


def path_len(P):
    return float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())


# ----------------------------------------------------------------- paper & board
@pytest.mark.parametrize('paper,orient,expect', [
    ('A4', 'portrait', (210, 297)), ('A4', 'landscape', (297, 210)),
    ('A3', 'portrait', (297, 420)), ('A5', 'landscape', (210, 148)),
    ('Letter', 'portrait', (216, 279)),
])
def test_paper_size(paper, orient, expect):
    assert core.paper_size({**core.DEFAULTS, 'paper': paper, 'orientation': orient}) == expect


def test_paper_size_custom_follows_orientation():
    s = {**core.DEFAULTS, 'paper': 'Custom', 'custom_w': 300, 'custom_h': 100}
    assert core.paper_size({**s, 'orientation': 'portrait'}) == (100, 300)
    assert core.paper_size({**s, 'orientation': 'landscape'}) == (300, 100)


def test_fit_params_centres_like_vpype_layout():
    s = {**core.DEFAULTS, 'margin': 0}
    sc, ox, oy = core.fit_params(1000, 1000, s)          # square image on A4
    assert sc == pytest.approx(0.21)
    assert ox == pytest.approx(0)
    assert oy == pytest.approx((297 - 210) / 2)
    sc, ox, oy = core.fit_params(1000, 1000, {**s, 'margin': 10})
    assert sc == pytest.approx(0.19)
    assert ox == pytest.approx(10)


def test_fit_params_margin_too_big():
    with pytest.raises(ValueError):
        core.fit_params(100, 100, {**core.DEFAULTS, 'margin': 120})


def test_paper_to_work_matches_old_vpype_translate():
    P = np.array([[0.0, 0.0], [210.0, 297.0], [105.0, 37.0]])
    W = core.paper_to_work(P, core.DEFAULTS)
    assert W.tolist() == [[-105.0, -37.0], [105.0, 260.0], [0.0, 0.0]]


def test_work_to_machine():
    M = MachineConfig.from_settings({**core.DEFAULTS, 'm29': 160.0}).work_to_machine(
        np.array([[0.0, 0.0], [-262.5, -80.0]]))
    assert M.tolist() == [[322.5, 160.0], [60.0, 80.0]]


# ----------------------------------------------------------------- area check
def _area(points, **kw):
    return core.check_area(np.array(points, float), {**core.DEFAULTS, 'm29': 160.0, **kw})


def test_machine_defaults_match_the_board():
    d = core.DEFAULTS
    assert (d['m28'], d['m29'], d['accel'], d['jdev'], d['feed']) == (645.0, 174.4, 100.0, 0.010, 1200.0)
    assert (d['area_x_margin'], d['area_y_min'], d['area_y_max']) == (60.0, 80.0, 500.0)


def test_area_inside():
    assert _area([[0, 0], [100, 200], [-100, 10]]) == ([], [])


def test_area_outside_x():
    err, _ = _area([[0, 10], [263, 10], [-263, 10]])     # machine X 585.5 and 59.5
    assert len(err) == 1 and '2 points' in err[0] and 'X area' in err[0] and 'error:33' in err[0]


def test_area_edges_are_allowed():
    assert _area([[262.5, 10], [-262.5, 10], [0, -80], [0, 340]])[0] == []


def test_area_above_y_min():
    err, warn = _area([[0, -81], [0, 0]])
    assert len(err) == 1 and 'above' in err[0] and 'error:33' in err[0]
    assert warn == []            # no steep-zone warning when already an error


def test_area_below_y_max():
    err, _ = _area([[0, 340.1], [0, 400], [0, 0]])        # machine Y 500.1 and 560
    assert len(err) == 1 and '2 points' in err[0] and 'below' in err[0] and 'error:33' in err[0]
    assert _area([[0, 400]], area_y_max=600)[0] == []


def test_a3_portrait_at_default_placement_is_too_low():
    s = {**core.DEFAULTS, 'paper': 'A3'}
    pw, ph = core.paper_size(s)
    corners = core.paper_to_work(np.array([[0.0, 0.0], [pw, ph]]), s)
    err, _ = core.check_area(corners, s)
    assert any('below' in e for e in err)


def test_settings_reject_inverted_y_area():
    assert any('area bottom' in p for p in core.check_settings({'area_y_max': 70.0}))


def test_area_steep_zone_warning():
    err, warn = _area([[0, -20]])                          # machine Y 140
    assert err == [] and len(warn) == 1 and 'steep' in warn[0]


# ----------------------------------------------------------------- G-code
def test_gcode_exact_format():
    s = dict(core.DEFAULTS)
    P = np.array([[1.234, -2.0], [3.0, 4.005], [3.001, 4.004], [10.0, 20.0]])
    lines = core.gcode_lines(P, s)
    assert lines[:5] == ['G21', 'G90', 'G1 F1200', 'G0 X1.23 Y-2.00', 'M0']
    assert lines[5] == 'G1 X1.23 Y-2.00'
    assert lines[-1] == 'M2'
    moves = lines[5:-1]
    assert all(G1.match(l) for l in moves)
    assert len(moves) == 3                                # duplicate after rounding dropped
    assert not any(';' in l or '(' in l or l.strip() == '' for l in lines)


def test_gcode_without_pause():
    lines = core.gcode_lines(np.array([[0.0, 0.0], [1.0, 1.0]]), {**core.DEFAULTS, 'pause_before': False})
    assert lines == ['G21', 'G90', 'G1 F1200', 'G1 X0.00 Y0.00', 'G1 X1.00 Y1.00', 'M2']


def test_gcode_home_at_end():
    lines = core.gcode_lines(np.array([[5.0, 5.0], [6.0, 6.0]]), {**core.DEFAULTS, 'home_at_end': True})
    assert lines[-3:] == ['M0', 'G0 X0.00 Y0.00', 'M2']


def test_gcode_feed_rounding():
    assert core.gcode_lines(np.zeros((2, 2)), {**core.DEFAULTS, 'feed': 1500.4})[2] == 'G1 F1500'


# ----------------------------------------------------------------- suggestion
def test_suggest_stipples_reference():
    s = {**core.DEFAULTS, 'margin': 0}
    assert core.suggest_stipples(s, 210 / 211) == 30000
    a3 = core.suggest_stipples({**s, 'paper': 'A3'}, 1.0)
    assert 58000 <= a3 <= 61000
    assert core.suggest_stipples({**s, 'pen_mm': 0.2}, 210 / 211) == 8000   # 30000 / 4 rounded
    assert core.suggest_stipples({**s, 'pen_mm': 0.01}, 1.0) == 150000         # clamped


# ----------------------------------------------------------------- TSP path
def _rand_pts(n, seed=3):
    return np.random.default_rng(seed).random((n, 2)) * 1000


@pytest.mark.parametrize('n', [2, 3, 5, 50, 3000])
def test_tsp_visits_every_point_once(n):
    order = core.tsp_path(_rand_pts(n))
    assert sorted(order.tolist()) == list(range(n))


def test_tsp_not_worse_than_hilbert_start():
    pts = _rand_pts(3000)
    assert path_len(pts[core.tsp_path(pts)]) < 0.9 * path_len(pts[core.hilbert_order(pts)])


@pytest.mark.parametrize('start,end', [(0, None), (None, 7), (11, 42), (5, 5)])
def test_tsp_fixed_endpoints(start, end):
    pts = _rand_pts(2000)
    order = core.tsp_path(pts, start=start, end=end)
    assert sorted(order.tolist()) == list(range(2000))
    if start is not None:
        assert order[0] == start
    if end is not None and end != start:
        assert order[-1] == end


def test_tsp_no_self_crossings_left_much():
    """2-opt removes crossings between neighbouring edges; check a sample."""
    pts = _rand_pts(800)
    P = pts[core.tsp_path(pts)]

    def cross(a, b, c, d):
        def o(p, q, r):
            return np.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
        return o(a, b, c) != o(a, b, d) and o(c, d, a) != o(c, d, b)
    n = len(P) - 1
    hits = sum(cross(P[i], P[i + 1], P[j], P[j + 1]) for i in range(n) for j in range(i + 2, n))
    assert hits <= 3


def test_tsp_cancel():
    import threading
    ev = threading.Event()
    ev.set()
    with pytest.raises(core.Cancelled):
        core.tsp_path(_rand_pts(5000), cancel=ev)


# ----------------------------------------------------------------- prep & density
def test_prepare_crop_size():
    im = make_face(400).convert('RGB')
    g = core.prepare(im, {**core.PREP_DEFAULTS, 'crop': (0.25, 0.1, 0.75, 0.6)})
    assert g.mode == 'L' and g.size == (200, 200)


def test_prepare_crop_reversed_box():
    im = make_face(400).convert('RGB')
    g = core.prepare(im, {**core.PREP_DEFAULTS, 'crop': (0.75, 0.6, 0.25, 0.1)})
    assert g.size == (200, 200)


def test_cutout_makes_background_white_and_keeps_subject():
    photo, inside = make_photo()
    mask = core.compute_mask(photo, (0.1, 0.08, 0.9, 0.94), [])
    m = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).resize(photo.size)) > 127
    assert (m & inside).sum() / inside.sum() > 0.95          # subject kept
    assert (m & ~inside).sum() / (~inside).sum() < 0.05      # floor removed
    g = np.asarray(core.prepare(photo, {**core.PREP_DEFAULTS, 'cutout': True}, mask))
    corners = np.r_[g[:20, :20].ravel(), g[-20:, -20:].ravel()]
    assert (corners == 255).all()


def test_remove_stroke_wins():
    photo, inside = make_photo()
    # paint the left eye region as background
    strokes = [('remove', 0.03, [(0.36, 0.41)])]
    mask = core.compute_mask(photo, (0.1, 0.08, 0.9, 0.94), strokes)
    h, w = mask.shape
    assert mask[int(0.41 * h), int(0.36 * w)] == 0


def test_density_white_gets_no_dots_and_dark_limit():
    s = dict(core.DEFAULTS)
    d = core.density(make_face(), 300, s)
    assert d[0, 0] == 0 and d.max() > 0.5
    d2 = core.density(make_face(), 300, {**s, 'max_dark': 0.5})
    assert d2.max() <= 0.5 ** s['gamma'] + 1e-6


def test_endpoint_bottom_and_home():
    pts = np.array([[0.0, 0.0], [50.0, 100.0], [100.0, 0.0], [50.0, 10.0]])
    s = dict(core.DEFAULTS)
    assert core.endpoint_index(pts, 'bottom', 100, 100, s) == 1
    assert core.endpoint_index(pts, 'auto', 100, 100, s) is None
    # home is at paper (105, 37) on A4 -> image px for a 100x100 image scaled 2.1, offset 43.5
    i = core.endpoint_index(pts, 'home', 100, 100, s)
    assert i == 0 or i == 2 or i == 3
    assert i == 3          # (50,10) px -> paper (105, 64.5), the closest to (105, 37)


# ----------------------------------------------------------------- end to end
def _parse_gcode(path):
    lines = open(path).read().split('\n')
    assert lines[-1] == ''                    # file ends with a newline, no blank lines inside
    lines = lines[:-1]
    assert '' not in lines
    pts = []
    for l in lines:
        if l.startswith('G1 X') or l.startswith('G0 X'):
            assert G1.match(l) or G0.match(l), l
            x, y = l.split()[1:]
            pts.append((float(x[1:]), float(y[1:])))
        else:
            assert l in ('G21', 'G90', 'M0', 'M2') or re.fullmatch(r'G1 F\d+', l), l
    return np.array(pts)


def test_end_to_end(settings, face, tmp_path):
    s = {**settings, 'stipples': 2000, 'generations': 10, 'start_at': 'bottom', 'end_at': 'home'}
    comp = core.compute(face, s)
    r = core.export(comp, s, core.PREP_DEFAULTS, face)
    for p in r['files'].values():
        assert (tmp_path / p.split('/')[-1].split('\\')[-1]).exists()
    P = _parse_gcode(r['files']['gcode'])
    assert len(P) >= 2000                     # G0 + all G1 moves
    assert core.check_area(P, s)[0] == []
    assert r['info']['area_errors'] == []
    # path is one line: SVG has exactly one polyline
    svg = open(r['files']['svg']).read()
    assert svg.count('<polyline') == 1
    # start is the bottom-most part of the drawing
    W = r['P_work']
    assert W[0, 1] > np.percentile(W[:, 1], 95)


def test_reexport_changes_placement_not_order(settings, face):
    s = {**settings, 'stipples': 1500, 'generations': 6}
    comp = core.compute(face, s)
    a = core.place(comp, s)
    b = core.place(comp, {**s, 'paper': 'A3', 'paper_center_x': 20})
    ratio = (b['P_paper'] - b['P_paper'][0]) / np.where(a['P_paper'] - a['P_paper'][0] == 0, 1,
                                                        a['P_paper'] - a['P_paper'][0])
    assert np.nanstd(ratio[1:]) < 1e-6        # same line, just scaled
    assert b['info']['line_length_m'] > a['info']['line_length_m']


def test_too_many_dots_is_a_clear_error(settings):
    tiny = Image.new('L', (100, 100), 255)
    tiny.paste(0, (45, 45, 50, 50))
    with pytest.raises(ValueError, match='too little dark area'):
        core.compute(tiny, {**settings, 'stipples': 30000})


def test_plot_minutes_straight_line():
    P = np.array([[0.0, 0.0], [1200.0, 0.0]])              # 1.2 m at 20 mm/s = 60 s + accel
    m = core.plot_minutes(P, 1200, 150, 0.01)
    assert 1.0 < m < 1.02
    assert math.isclose(core.plot_minutes(P[:1], 1200, 150, 0.01), 0.0)


# ----------------------------------------------------------------- fixes from the code review
@pytest.mark.parametrize('raw,kind,want', [
    ('0,1', float, 0.1), (' 0.1 ', float, 0.1), ('-37', float, -37.0), ('1200', float, 1200.0),
    ('30000', int, 30000), ('30,000', int, 30000), ('30.000', int, 30000), ('30 000', int, 30000),
    ('30000.0', int, 30000), ('1,5', int, 2),
])
def test_parse_number(raw, kind, want):
    assert core.parse_number(raw, kind) == want


@pytest.mark.parametrize('raw', ['', '   ', 'abc', 'inf', '-inf', 'nan', '1e999'])
def test_parse_number_rejects(raw):
    with pytest.raises(ValueError):
        core.parse_number(raw)


def test_check_settings():
    assert core.check_settings(core.DEFAULTS) == []
    bad = core.check_settings({**core.DEFAULTS, 'stipples': 30, 'pen_mm': 0, 'white_cutoff': 1.0})
    assert len(bad) == 3 and 'Stipples' in bad[0]


def test_output_dirs(tmp_path):
    s = {**core.DEFAULTS, 'image': str(tmp_path / 'pic with space.png')}
    assert core.output_dirs(s) == (str(tmp_path), str(tmp_path))
    g = tmp_path / 'g code'
    g.mkdir()
    assert core.output_dirs({**s, 'gcode_dir': str(g)}) == (str(tmp_path), str(g))
    with pytest.raises(ValueError, match='Folder not found'):
        core.output_dirs({**s, 'gcode_dir': str(tmp_path / 'missing')})


def test_export_with_spaces_in_paths(tmp_path):
    d = tmp_path / 'my drawings'
    d.mkdir()
    s = {**core.DEFAULTS, 'image': str(d / 'cat photo.png'), 'name': 'kot test 1',
         'stipples': 1000, 'generations': 3}
    r = core.export(core.compute(make_face(), s), s)
    assert all(p.startswith(str(d)) and os.path.isfile(p) for p in r['files'].values())


def test_export_with_polish_names_in_cp1252_mode(tmp_path):
    """Double-clicked on Windows, Python writes text in cp1252, which has no 'ż' or 'ł'.
    Run the export in a child process with UTF-8 mode off to see that case."""
    import subprocess
    import sys
    d = tmp_path / 'rysunki żółw'
    d.mkdir()
    code = (
        'import sys, tsp_core as core\n'
        'from conftest import make_face\n'
        'd = sys.argv[1]\n'
        's = {**core.DEFAULTS, "image": d + "/żółw kot.png", "stipples": 1000, "generations": 3, "save_settings": True}\n'
        'r = core.export(core.compute(make_face(), s), s)\n'
        'print(sorted(r["files"]))\n'
    )
    env = {k: v for k, v in os.environ.items() if k not in ('PYTHONUTF8', 'PYTHONIOENCODING')}
    tests = os.path.dirname(os.path.abspath(__file__))
    env['PYTHONPATH'] = os.pathsep.join([os.path.dirname(tests), tests])
    res = subprocess.run([sys.executable, '-X', 'utf8=0', '-c', code, str(d)], env=env,
                         capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
    assert res.returncode == 0, res.stderr[-2000:]
    names = os.listdir(d)
    assert 'żółw kot_tsp1k_A4.gcode' in names
    settings = (d / 'żółw kot_tsp1k_A4_settings.txt').read_text(encoding='utf-8')
    assert 'żółw kot.png' in settings
    assert not [n for n in names if n.endswith('.part')]


def test_new_generate_with_another_style_reuses_the_dots(settings, face, monkeypatch):
    from engine import export
    s = {**settings, 'stipples': 1000, 'generations': 3}
    first = core.compute(face, s)
    calls = []
    monkeypatch.setattr(export, 'stipple', lambda *a, **k: calls.append(1))
    again = core.compute(face, s)                                  # same dots, no placing
    other = core.compute(face, {**s, 'line_style': 'classic'})
    assert calls == []
    assert np.array_equal(again['path_px'], first['path_px'])
    assert len(other['path_px']) and not np.array_equal(other['path_px'], first['path_px'])
    export.clear_dots_cache()
    monkeypatch.undo()
    assert np.array_equal(core.compute(face, s)['path_px'], first['path_px'])  # fresh placement: identical


def test_export_writes_only_gcode_and_svg_unless_switched_on(settings, face, tmp_path):
    s = {**settings, 'stipples': 1000, 'generations': 3, 'name': 'only'}
    comp = core.compute(face, s)
    r = core.export(comp, s)
    assert sorted(r['files']) == ['gcode', 'svg']
    assert sorted(os.listdir(tmp_path)) == ['only.gcode', 'only.svg']
    assert r['preview_image'] is not None                 # still there for the window
    r = core.export(comp, {**s, 'save_preview': True, 'save_settings': True}, prepared=face)
    assert sorted(r['files']) == ['gcode', 'prepared', 'preview', 'settings', 'svg']
    assert sorted(os.listdir(tmp_path)) == ['only.gcode', 'only.svg', 'only_prepared.png',
                                            'only_preview.png', 'only_settings.txt']


def test_export_refuses_gcode_outside_the_area(settings, face, tmp_path):
    s = {**settings, 'stipples': 1000, 'generations': 3, 'paper': 'A3', 'paper_top_y': 400,
         'save_settings': True}
    r = core.export(core.compute(face, s), s)
    assert r['info']['area_errors']
    assert r['gcode_refused'] and 'gcode' not in r['files']
    assert not list(tmp_path.glob('*.gcode'))
    assert 'NOT WRITTEN' in open(r['files']['settings'], encoding='utf-8').read()
    assert os.path.isfile(r['files']['svg'])          # the other files are still there to look at


def test_gcode_is_written_atomically(tmp_path, monkeypatch):
    target = tmp_path / 'a.gcode'
    target.write_text('old good file\n')
    real_replace = os.replace

    def broken_replace(a, b):
        raise OSError('share dropped')
    monkeypatch.setattr(os, 'replace', broken_replace)
    with pytest.raises(OSError):
        core.write_text_atomic(str(target), 'G21\nG90\n')
    assert target.read_text() == 'old good file\n'      # untouched, not truncated
    assert os.listdir(tmp_path) == ['a.gcode']           # no .part left behind
    monkeypatch.setattr(os, 'replace', real_replace)
    core.write_text_atomic(str(target), 'G21\nż\n')
    assert target.read_text(encoding='utf-8') == 'G21\nż\n'


@pytest.mark.parametrize('flip', [False, True])
@pytest.mark.parametrize('start', [0, 90, 180, 270])
def test_rotate_left_turns_the_visible_picture_left(flip, start):
    img = Image.new('L', (40, 20), 0)
    img.paste(255, (0, 0, 10, 5))                      # marker in one corner
    visible = core.orient(img, start, flip)
    after = core.orient(img, core.next_rotation(start, flip, 90), flip)
    assert np.array_equal(np.asarray(after), np.asarray(visible.rotate(90, expand=True)))
    after = core.orient(img, core.next_rotation(start, flip, -90), flip)
    assert np.array_equal(np.asarray(after), np.asarray(visible.rotate(-90, expand=True)))


def test_transparent_png_gets_white_background(tmp_path):
    im = Image.new('RGBA', (50, 50), (0, 0, 0, 0))     # fully transparent black
    im.paste((10, 20, 30, 255), (10, 10, 20, 20))
    p = tmp_path / 'cut.png'
    im.save(p)
    rgb = np.asarray(core.load_photo(str(p)))
    assert (rgb[0, 0] == 255).all() and tuple(rgb[15, 15]) == (10, 20, 30)


def test_plot_minutes_stops_at_reversals():
    v, a = 20.0, 150.0
    zigzag = np.array([[0.0, 0.0], [10.0, 0.0], [0.0, 0.0], [10.0, 0.0]])
    straight = np.array([[0.0, 0.0], [10.0, 0.0], [20.0, 0.0], [30.0, 0.0]])
    # each 10 mm leg starting and ending at rest: accelerate to v (1.33 mm), cruise, decelerate
    leg = 2 * v / a + (10 - v * v / a) / v
    assert core.plot_minutes(zigzag, 1200, a, 0.01) * 60 == pytest.approx(3 * leg, rel=1e-6)
    assert core.plot_minutes(straight, 1200, a, 0.01) < core.plot_minutes(zigzag, 1200, a, 0.01)


# ----------------------------------------------------------------- step 6: speed-ups
@pytest.mark.parametrize('style', ['flowing', 'classic'])
@pytest.mark.parametrize('n', [1, 2, 3, 4, 7, 50, 2000])
def test_line_styles_visit_every_point_with_fixed_ends(style, n):
    rng = np.random.default_rng(n)
    pts = rng.random((n, 2)) * 1000
    for start, end in [(None, None), (0, None), (None, n - 1), (n - 1, 0), (n // 2, n // 3)]:
        order = core.tsp_path(pts, start=start, end=end, style=style)
        assert sorted(order.tolist()) == list(range(n))
        if start is not None:
            assert order[0] == start
        if end is not None and end != start:
            assert order[-1] == end


def test_check_settings_line_style():
    assert core.check_settings({**core.DEFAULTS, 'line_style': 'classic'}) == []
    assert core.check_settings({**core.DEFAULTS, 'line_style': 'wiggly'}) == ['Line style must be one of: ' + ', '.join(core.LINE_STYLES) + '.']


def test_unknown_line_style():
    with pytest.raises(ValueError):
        core.tsp_path(_rand_pts(10), style='wiggly')


@pytest.mark.parametrize('style', ['flowing', 'classic'])
def test_duplicate_points_do_not_hang(style):
    pts = np.repeat(_rand_pts(400), 3, axis=0)        # every point three times
    order = core.tsp_path(pts, style=style, start=5, end=17)
    assert sorted(order.tolist()) == list(range(1200)) and order[0] == 5 and order[-1] == 17


def test_points_on_a_line():
    pts = np.c_[np.arange(500.0), np.zeros(500)]
    assert path_len(pts[core.tsp_path(pts)]) == pytest.approx(499)


def test_flowing_is_shorter_than_classic():
    pts = _rand_pts(5000)
    flowing = path_len(pts[core.tsp_path(pts, style='flowing')])
    classic = path_len(pts[core.tsp_path(pts, style='classic')])
    assert flowing < classic


def test_greedy_order_is_a_full_path():
    pts = _rand_pts(3000)
    o = core.greedy_order(pts)
    assert sorted(o.tolist()) == list(range(3000))
    assert path_len(pts[o]) < path_len(pts[core.hilbert_order(pts)])


def test_stipple_coarse_to_fine_matches_full_resolution():
    d = core.density(make_face(800), 800, core.DEFAULTS)
    a = core.stipple(d, 3000, 20, coarse_share=0.0)
    b = core.stipple(d, 3000, 20)
    assert b.shape == a.shape
    assert (b >= 0).all() and (b[:, 0] < d.shape[1]).all() and (b[:, 1] < d.shape[0]).all()
    # same distribution: dots per 50-px block agree closely
    def blocks(p):
        h = np.zeros((d.shape[0] // 50 + 1, d.shape[1] // 50 + 1))
        np.add.at(h, ((p[:, 1] // 50).astype(int), (p[:, 0] // 50).astype(int)), 1)
        return h.ravel()
    assert np.corrcoef(blocks(a), blocks(b))[0, 1] > 0.98


def test_stipple_progress_reaches_one_and_counts_generations():
    d = core.density(make_face(800), 800, core.DEFAULTS)
    seen = []
    core.stipple(d, 1000, 10, progress=lambda f, t: seen.append((f, t)))
    assert len(seen) == 10 and seen[-1][0] == pytest.approx(1.0)
    assert all(b[0] >= a[0] for a, b in zip(seen, seen[1:]))
    assert seen[-1][1] == 'generation 10 of 10'


# ----------------------------------------------------------------- jumps and smoothing
def test_jump_mask_flags_gaps_but_not_light_areas():
    dense = np.c_[np.arange(20) * 1.0, np.zeros(20)]                # 1 mm apart
    sparse = np.c_[np.arange(10) * 6.0 + 60, np.zeros(10)]          # light area: 6 mm apart
    P = np.r_[dense, sparse]                                        # gap 19 -> 60 is a jump
    m = core.jump_mask(P)
    assert m.tolist() == [False] * 19 + [True] + [False] * 9


def test_smooth_line_keeps_ends_and_adds_points():
    P = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [20.0, 10.0]])
    assert core.smooth_line(P, 'off') is P
    light, strong = core.smooth_line(P, 'light'), core.smooth_line(P, 'strong')
    assert len(light) == 2 * len(P) - 2 and len(strong) == 2 * len(light) - 2
    for Q in (light, strong):
        assert Q[0].tolist() == [0, 0] and Q[-1].tolist() == [20, 10]


def test_smoothing_makes_a_zigzag_faster():
    P = np.c_[np.arange(200) * 1.0, np.tile([0.0, 1.0], 100)]
    t0 = core.plot_minutes(P, 1200, 100, 0.01)
    t1 = core.plot_minutes(core.smooth_line(P, 'strong'), 1200, 100, 0.01)
    assert t1 < t0


def test_reversal_stops_and_straight_junction_keeps_speed():
    back = np.array([[0.0, 0.0], [100.0, 0.0], [0.0, 0.0]])
    straight = np.array([[0.0, 0.0], [100.0, 0.0], [200.0, 0.0]])
    assert core.plot_minutes(back, 1200, 100, 0.01) > core.plot_minutes(straight, 1200, 100, 0.01)


def test_place_reports_jumps(face, settings):
    comp = core.compute(face, {**settings, 'stipples': 2000, 'generations': 5})
    pl = core.place(comp, settings)
    assert pl['info']['long_jumps'] == len(pl['jump_segments'])
    img = core.mark_jumps(core.render(pl['P_paper'], *pl['paper'], 0.1, 2), pl['jump_segments'], 2)
    assert img.mode == 'RGB'


def test_smooth_setting_is_checked_and_applied_on_place(face, settings):
    assert core.check_settings({'smooth': 'wobbly'})
    comp = core.compute(face, {**settings, 'stipples': 2000, 'generations': 5})
    n_off = len(core.place(comp, settings)['P_paper'])
    n_light = len(core.place(comp, {**settings, 'smooth': 'light'})['P_paper'])
    assert n_light == 2 * n_off - 2


# ----------------------------------------------------------------- tone model and speed by area
def test_ink_level_grows_with_dots_and_pen():
    dark = np.full((100, 100), 0.5)
    lo = core.ink_level(dark, 1000, 0.1, 1.0)
    assert 0 < lo < core.ink_level(dark, 4000, 0.1, 1.0) < 1
    assert lo < core.ink_level(dark, 1000, 0.3, 1.0)
    assert core.ink_level(dark, 10 ** 9, 0.5, 1.0) == 0.995       # more than enough dots


def test_ink_tone_is_monotonic(face, settings):
    d = core.density(face, 200, {**settings, 'tone_model': 'ink'}, mm_per_px=1.0)
    g = np.asarray(face.resize((200, 200)), float)
    assert d.max() == 1.0
    assert d[g < 50].mean() > d[(g > 100) & (g < 200)].mean() > d[g > 250].mean()


def test_point_feeds_off_and_range():
    tone = np.linspace(0, 1, 101)
    assert core.point_feeds(tone, core.DEFAULTS) is None
    f = core.point_feeds(tone, {**core.DEFAULTS, 'feed_dark': 400.0})
    assert f[0] == 1200 and f[-1] == 400 and np.all(np.diff(f) <= 0)
    assert np.all(f % core.FEED_STEP == 0)


def test_point_feeds_do_not_flicker():
    tone = 0.5 + 0.02 * np.sin(np.arange(500))                    # tiny wobble around one value
    f = core.point_feeds(tone, {**core.DEFAULTS, 'feed_dark': 400.0})
    assert len(np.unique(f)) == 1


def test_gcode_writes_f_only_where_speed_changes():
    P = np.c_[np.arange(6) * 1.0, np.zeros(6)]
    feeds = np.array([1200, 1200, 800, 800, 800, 1200.0])
    g = core.gcode_lines(P, {**core.DEFAULTS, 'pause_before': False}, feeds)
    assert g[:3] == ['G21', 'G90', 'G1 F1200']
    assert [l for l in g if ' F' in l and l.startswith('G1 X')] == ['G1 X2.00 Y0.00 F800', 'G1 X5.00 Y0.00 F1200']


def test_slower_feed_in_dark_areas_takes_longer():
    P = np.c_[np.arange(300) * 3.0, np.zeros(300)]
    assert core.plot_minutes(P, np.full(300, 300.0), 100, 0.01) > core.plot_minutes(P, 1200.0, 100, 0.01)


def test_speed_by_area_end_to_end(face, settings):
    s = {**settings, 'stipples': 2000, 'generations': 5, 'feed_dark': 400.0}
    comp = core.compute(face, s)
    assert len(comp['tone']) == len(comp['path_px'])
    r = core.export(comp, s)
    text = open(r['files']['gcode']).read()
    assert ' F400' in text or ' F450' in text
    assert 'pen_mm' not in comp['compute_settings']


# ----------------------------------------------------------------- line patterns
@pytest.mark.parametrize('style', ['spiral', 'squiggle', 'circles', 'cells', 'hilbert', 'contour'])
def test_new_styles_make_one_line_inside_the_picture(face, settings, style):
    s = {**settings, 'line_style': style, 'stipples': 3000, 'generations': 5}
    comp = core.compute(face, s)
    P = comp['path_px']
    assert len(P) > 100 and len(comp['tone']) == len(P) and len(comp['jumps']) == len(P) - 1
    assert P.min() >= -1 and P[:, 0].max() <= comp['W'] + 1 and P[:, 1].max() <= comp['H'] + 1
    r = core.export(comp, s)
    assert r['info']['area_errors'] == []


def test_zigzag_is_longer_where_it_is_dark():
    from engine import line_styles
    dens = np.zeros((200, 400))
    dens[:, 200:] = 1.0                                       # right half dark
    P = line_styles.squiggle_path(dens, 10)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    mid = (P[:-1, 0] + P[1:, 0]) / 2
    assert seg[mid > 230].sum() > 3 * seg[mid < 170].sum()


def test_spiral_stays_in_the_inscribed_circle():
    from engine import line_styles
    P = line_styles.spiral_path(np.full((300, 400), 0.5), 12)
    r = np.linalg.norm(P - [200, 150], axis=1)
    assert r.max() <= 150


def test_circles_loop_round_each_dot():
    from engine import line_styles
    dots = np.c_[np.arange(10) * 10.0, np.zeros(10)]
    P, starts = line_styles.circles_path(dots)
    assert len(starts) == 10
    for i, k in enumerate(starts):
        assert np.allclose(np.linalg.norm(P[k] - dots[i]), 4.5)


def test_hilbert_is_finer_where_dark():
    from engine import line_styles
    dens = np.zeros((256, 256))
    dens[:, 128:] = 1.0
    P = line_styles.hilbert_path(dens, 2000)
    assert (P[:, 0] > 128).sum() > 5 * (P[:, 0] < 128).sum()
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    assert P.min() >= 0 and P[:, 0].max() < 256 and P[:, 1].max() < 256 and seg.min() > 0


def test_cells_make_closed_loops_round_each_dot():
    from engine import line_styles
    rng = np.random.default_rng(1)
    dots = rng.random((200, 2)) * 100
    P, starts = line_styles.cells_path(dots)
    assert len(starts) == 200
    ends = list(starts[1:] - 1) + [len(P) - 1]
    for s, e in zip(starts, ends):
        assert np.allclose(P[s], P[e])                       # each loop closes


def test_chain_visits_every_curve_once():
    from engine import line_styles
    polys = [(np.array([[0.0, 0.0], [1.0, 0.0]]), False),
             (np.array([[10.0, 0.0], [11.0, 0.0]]), False),
             (np.array([[2.0, 0.0], [3.0, 1.0], [2.0, 2.0]]), True)]
    P = line_styles.chain_polylines(polys)
    assert len(P) == 2 + 2 + 4
    assert P[2].tolist() == [2.0, 0.0]                       # nearest next: the closed loop
