"""History (undo/redo) and project files - no window needed."""
import numpy as np

from engine import project_file
import tsp_core as core
from gui.history import History, Ref


def test_history_undo_redo():
    h = History(1)
    assert not h.can_undo() and h.undo() is None
    assert h.record(2) and h.record(3) and not h.record(3)
    assert h.undo() == 2 and h.undo() == 1 and h.undo() is None
    assert h.redo() == 2
    h.record(5)                                   # a new change drops the redo steps
    assert not h.can_redo() and h.undo() == 2


def test_history_limit():
    h = History(0, limit=3)
    for i in range(1, 10):
        h.record(i)
    assert h.undo() == 8 and h.undo() == 7 and h.undo() is None


def test_ref_compares_by_identity():
    a = np.zeros(3)
    assert Ref(a) == Ref(a) and Ref(a) != Ref(a.copy()) and Ref(None) == Ref(None)
    assert {'m': Ref(a), 'x': 1} == {'m': Ref(a), 'x': 1}


def test_project_round_trip(tmp_path, face, settings):
    pic = tmp_path / 'face.png'
    face.save(pic)
    comp = core.compute(face, {**settings, 'stipples': 1000, 'generations': 3})
    prep = dict(core.PREP_DEFAULTS, crop=(0.1, 0.2, 0.9, 0.8),
                strokes=[('keep', 0.02, [(0.1, 0.1), (0.2, 0.2)])], soft=5.0, cutout=True)
    mask = np.random.default_rng(0).random((20, 30)).astype(np.float32)
    path = str(tmp_path / 'x.tspart')
    project_file.save_project(path, {'gamma': '2.5', 'detail': True}, prep, str(pic), mask, comp, prep)
    d = project_file.load_project(path)
    assert d['fields'] == {'gamma': '2.5', 'detail': True}
    assert d['prep'] == prep and d['comp_prep'] == prep
    assert d['picture'] == pic.read_bytes() and d['picture_name'] == 'face.png'
    assert np.array_equal(d['mask'], mask)
    for k in ('path_px', 'tone', 'jumps'):
        assert np.array_equal(d['comp'][k], comp[k])
    assert d['comp']['compute_settings'] == comp['compute_settings']
    r1 = core.place(comp, settings)
    r2 = core.place(d['comp'], settings)
    assert core.gcode_lines(r1['P_work'], settings) == core.gcode_lines(r2['P_work'], settings)


def test_project_without_line_or_mask(tmp_path, face):
    pic = tmp_path / 'face.png'
    face.save(pic)
    path = str(tmp_path / 'y.tspart')
    project_file.save_project(path, {}, dict(core.PREP_DEFAULTS, strokes=[]), str(pic))
    d = project_file.load_project(path)
    assert d['mask'] is None and d['comp'] is None


def test_plot_times_and_line_numbers():
    P = np.c_[np.arange(50) * 2.0, np.zeros(50)]
    t = core.plot_times(P, 1200, 100, 0.01)
    assert t[0] == 0 and np.all(np.diff(t) > 0)
    assert abs(t[-1] / 60 - core.plot_minutes(P, 1200, 100, 0.01)) < 1e-9
    g = core.gcode_lines(P, core.DEFAULTS)
    n = core.gcode_line_numbers(P, core.DEFAULTS)
    assert g[n[0] - 1] == 'G1 X0.00 Y0.00' and g[n[-1] - 1] == 'G1 X98.00 Y0.00'
