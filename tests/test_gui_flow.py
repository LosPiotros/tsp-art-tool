"""Drives the real window (real tkinter) through the main flows.

Run on the Windows PC:   python -m pytest tests/test_gui_flow.py -v
The window opens and is clicked through automatically (takes about a minute).
Skipped automatically where tkinter or a display is not available.
"""
import os
import re
import time

import numpy as np
import pytest

tk = pytest.importorskip('tkinter')

from conftest import make_photo  # noqa: E402

G1 = re.compile(r'^G1 X-?\d+\.\d{2} Y-?\d+\.\d{2}$')


class Ev:
    def __init__(self, x, y):
        self.x, self.y = x, y


@pytest.fixture
def app(tmp_path, monkeypatch):
    try:
        root = tk.Tk()
        root.destroy()
    except Exception as e:  # no display (CI) or broken Tk
        pytest.skip(f'no usable Tk display: {e}')
    import tsp_gui
    monkeypatch.setattr(tsp_gui, 'CONFIG', str(tmp_path / 'settings.json'))
    monkeypatch.setattr(tsp_gui, 'PRESETS', str(tmp_path / 'presets.json'))
    boxes = []
    for name in ('showerror', 'showwarning', 'showinfo'):
        monkeypatch.setattr(tsp_gui.messagebox, name,
                            lambda *a, _n=name, **k: boxes.append((_n,) + a))
    monkeypatch.setattr(tsp_gui.messagebox, 'askyesno', lambda *a, **k: True)
    monkeypatch.setattr(tsp_gui.simpledialog, 'askstring', lambda *a, **k: 'Test preset')
    a = tsp_gui.App()
    a.boxes = boxes
    a.v['out_dir'].set(str(tmp_path))
    a.v['gcode_dir'].set(str(tmp_path))
    a.update()
    yield a
    a.cancel.set()
    a.destroy()


def pump(app, cond, timeout=120.0):
    """Run the Tk event loop until cond() is true."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.update()
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError(f'timed out after {timeout} s waiting for {cond}')


def drag(app, tool, a, b):
    """Mouse drag on the picture from fraction a to fraction b."""
    app.tool.set(tool)
    x0, y0, w, h = app._disp
    app._mouse_down(Ev(x0 + a[0] * w, y0 + a[1] * h))
    app._mouse_move(Ev(x0 + (a[0] + b[0]) / 2 * w, y0 + (a[1] + b[1]) / 2 * h))
    app._mouse_up(Ev(x0 + b[0] * w, y0 + b[1] * h))
    app.update()


def test_full_flow(app, tmp_path):
    for seq in ('<ButtonPress-1>', '<B1-Motion>', '<ButtonRelease-1>'):
        assert app.cv_pic.bind(seq), f'mouse binding {seq} missing'

    # open a picture
    photo, _inside = make_photo(600)
    path = tmp_path / 'test photo.png'          # space in the name on purpose
    photo.save(path)
    app._open_picture(str(path))
    pump(app, lambda: app.prepared_small is not None and app._disp is not None)
    assert app.prepared_small.size == (600, 600)

    # crop
    drag(app, 'crop', (0.05, 0.05), (0.95, 0.97))
    assert app.prep['crop'] == pytest.approx((0.05, 0.05, 0.95, 0.97), abs=0.01)
    assert app.prepared_small.size[0] < 600

    # subject box + cut out
    drag(app, 'box', (0.1, 0.08), (0.9, 0.94))
    app._cutout()
    pump(app, lambda: app.mask is not None and not app.busy)
    assert app.pv['cutout'].get()
    corner = np.asarray(app.prepared_small)[:10, :10]
    assert (corner == 255).all(), 'background corner should be white after the cut-out'

    # keep/remove strokes, cut out again
    first_mask = app.mask
    drag(app, 'remove', (0.36, 0.41), (0.37, 0.42))
    drag(app, 'keep', (0.5, 0.2), (0.5, 0.3))
    assert len(app.prep['strokes']) == 2
    app._cutout()
    pump(app, lambda: app.mask is not first_mask and not app.busy)

    # sliders update the dots view and the quick preview
    before = app._imgs.get('dots')
    app.pv['soft'].set(30)
    app.pv['contrast'].set(10)
    app.update()
    assert app._imgs.get('dots') is not before
    app.quick = None
    app.v['gamma'].set('2.4')
    pump(app, lambda: app.quick is not None, timeout=60)
    assert app.quick[0] is not None, app.quick

    # generate with ~8000 dots
    app.v['stipples'].set('8000')
    app.v['generations'].set('15')
    app.v['start_at'].set('Bottom of the drawing')
    app._start()
    assert app.busy
    pump(app, lambda: not app.busy, timeout=600)
    assert app.result is not None, app.boxes
    files = app.result['files']
    for p in files.values():
        assert os.path.isfile(p), p
    lines = open(files['gcode']).read().splitlines()
    assert lines[:3] == ['G21', 'G90', 'G1 F1200'] and lines[4] == 'M0' and lines[-1] == 'M2'
    assert sum(1 for line in lines if G1.match(line)) >= 7000
    assert app.result['info']['area_errors'] == []
    assert float(app.bar['value']) == 1000

    # re-export on A3 landscape far to the right -> must warn
    app.v['paper'].set('A3')
    app.v['orientation'].set('landscape')
    app.v['paper_center_x'].set('150')
    app.v['margin'].set('0')
    app._reexport()
    assert app.result['info']['area_errors'], 'expected an area error'
    assert any(b[0] == 'showwarning' for b in app.boxes)
    app.v['paper'].set('A4')
    app.v['orientation'].set('portrait')
    app.v['paper_center_x'].set('0')
    app._reexport()
    assert app.result['info']['area_errors'] == []

    # presets: save, load built-in, load own, delete
    app._preset_save()
    assert 'Test preset' in app.preset_cb.cget('values')
    app.preset_cb.set('A3 - 0.1 mm pen')
    app._preset_load()
    assert app.v['paper'].get() == 'A3' and app.v['stipples'].get() == '60000'
    app.preset_cb.set('Test preset')
    app._preset_load()
    assert app.v['paper'].get() == 'A4' and app.v['stipples'].get() == '8000'
    app._preset_delete()
    assert 'Test preset' not in app.preset_cb.cget('values')

    # cancel a long run
    app.v['stipples'].set('60000')
    app.v['generations'].set('50')
    app._start()
    pump(app, lambda: float(app.bar['value']) > 20, timeout=60)
    app.cancel.set()
    pump(app, lambda: not app.busy, timeout=60)
    assert 'Cancelled' in str(app.status.cget('text'))

    # rotate clears crop, box, strokes and the cut-out
    app._turn(90)
    app.update()
    assert app.prep['crop'] is None and app.prep['box'] is None and app.prep['strokes'] == []
    assert app.mask is None and not app.pv['cutout'].get()
    assert not [b for b in app.boxes if b[0] == 'showerror'], app.boxes


def _open(app, tmp_path):
    photo, _ = make_photo(500)
    p = tmp_path / 'photo.png'
    photo.save(p)
    app._open_picture(str(p))
    pump(app, lambda: app.prepared_small is not None and app._disp is not None)


def test_late_cutout_is_discarded_after_rotate(app, tmp_path):
    _open(app, tmp_path)
    drag(app, 'box', (0.1, 0.08), (0.9, 0.94))
    app._cutout()
    app._turn(90)                     # picture changes while the cut-out runs
    pump(app, lambda: not app.busy)
    assert app.mask is None and not app.pv['cutout'].get()
    assert 'discarded' in str(app.status.cget('text'))


def test_missing_output_folder_is_reported_before_computing(app, tmp_path):
    _open(app, tmp_path)
    app.v['gcode_dir'].set(str(tmp_path / 'does not exist'))
    app._start()
    assert not app.busy
    assert any(b[0] == 'showerror' and 'Folder not found' in b[2] for b in app.boxes)


def test_thousands_separator_and_bad_numbers(app, tmp_path):
    app.v['stipples'].set('30,000')
    assert app._settings()['stipples'] == 30000
    _open(app, tmp_path)
    app.v['stipples'].set('30')
    app._start()
    assert not app.busy and any('Stipples' in b[2] for b in app.boxes if b[0] == 'showerror')
    app.v['stipples'].set('inf')
    app._start()
    assert not app.busy


def test_poll_survives_a_bad_message(app):
    app.q.put(('done', ('not', 'a', 'result', None)))       # makes _finished crash
    app.q.put(('log', 'still alive'))
    pump(app, lambda: app.q.empty(), timeout=5)
    pump(app, lambda: 'still alive' in str(app.status.cget('text')), timeout=5)
    assert not app.busy


def wait_quiet(app, ms=700):
    """Let the undo debounce (and other after() jobs) fire."""
    t0 = time.time()
    while time.time() - t0 < ms / 1000:
        app.update()
        time.sleep(0.02)


def test_undo_redo_settings_and_crop(app, tmp_path):
    photo, _ = make_photo(400)
    path = tmp_path / 'u.png'
    photo.save(path)
    app._open_picture(str(path))
    app.update()
    assert not app.history.can_undo()
    app.v['gamma'].set('3.0')
    wait_quiet(app)
    drag(app, 'crop', (0.1, 0.1), (0.8, 0.8))
    wait_quiet(app)
    assert app.prep['crop'] is not None
    app._undo()
    assert app.prep['crop'] is None and app.v['gamma'].get() == '3.0'
    app._undo()
    assert app.v['gamma'].get() != '3.0'
    app._redo()
    app._redo()
    assert app.prep['crop'] is not None and app.v['gamma'].get() == '3.0'
    app._turn(90)
    wait_quiet(app)
    app._undo()
    assert app.prep['rotate'] == 0 and app.prep['crop'] is not None


def test_project_save_open_and_simulator(app, tmp_path, monkeypatch):
    import tsp_gui
    photo, _ = make_photo(400)
    path = tmp_path / 'p.png'
    photo.save(path)
    app._open_picture(str(path))
    app.v['stipples'].set('2000')
    app.v['generations'].set('5')
    app.update()
    app._start()
    pump(app, lambda: app.result is not None)
    assert app.sim.data is not None
    app.sim.line_var.set('100')
    app.sim.seek_line()
    assert app.sim.t > 0
    app.sim.toggle()
    wait_quiet(app, 200)
    app.sim.toggle()
    proj = tmp_path / 'drawing.tspart'
    monkeypatch.setattr(tsp_gui.filedialog, 'asksaveasfilename', lambda **k: str(proj))
    app._save_project()
    assert proj.exists()
    app.v['gamma'].set('4.0')
    app.prep['crop'] = (0.2, 0.2, 0.5, 0.5)
    monkeypatch.setattr(tsp_gui.filedialog, 'askopenfilename', lambda **k: str(proj))
    app._open_project()
    app.update()
    assert app.v['gamma'].get() != '4.0' and app.prep['crop'] is None
    assert app.comp is not None and str(app.reexp_btn['state']) == 'normal'
    app._reexport()
    assert app.result is not None and not app.boxes


def test_old_settings_keep_one_speed():
    import tsp_gui
    assert tsp_gui.with_one_speed({'feed': 800.0}) == {'feed': 800.0, 'feed_dark': 800.0}
    assert tsp_gui.with_one_speed({'feed': 800.0, 'feed_dark': 400.0})['feed_dark'] == 400.0
    assert tsp_gui.with_one_speed({'gamma': 2.0}) == {'gamma': 2.0}


def test_open_picture_is_refused_while_busy(app, tmp_path):
    photo, _ = make_photo(200)
    path = tmp_path / 'b.png'
    photo.save(path)
    app.busy = True
    app._open_picture(str(path))
    assert app.photo_raw is None
    app.busy = False


def test_project_uses_its_own_picture_when_the_file_changed(app, tmp_path, monkeypatch):
    import tsp_gui
    photo, _ = make_photo(300)
    path = tmp_path / 'same name.png'
    photo.save(path)
    app._open_picture(str(path))
    app.update()
    proj = tmp_path / 'c.tspart'
    monkeypatch.setattr(tsp_gui.filedialog, 'asksaveasfilename', lambda **k: str(proj))
    app._save_project()
    make_photo(300, seed=5)[0].rotate(90).save(path)          # another photo, same file name
    monkeypatch.setattr(tsp_gui.filedialog, 'askopenfilename', lambda **k: str(proj))
    app._open_project()
    assert app.v['image'].get() != str(path)
    assert open(app.v['image'].get(), 'rb').read() != path.read_bytes()


def test_style_picker(app, tmp_path):
    app._open_style_picker()                          # no picture yet: says so, no window
    assert app.boxes and app.boxes[-1][0] == 'showinfo' and getattr(app, 'style_win', None) is None
    photo, _ = make_photo(400)
    path = tmp_path / 'p.png'
    photo.save(path)
    app._open_picture(str(path))
    pump(app, lambda: app.prepared_small is not None)
    app._open_style_picker()
    import core_fields
    keys = [st['key'] for st in core_fields.styles()]
    assert set(app.style_tiles) == set(keys)
    assert sum(len(v) for v in app.style_tiles.values()) == len(keys) + 3    # 3 recommended, shown twice
    pump(app, lambda: all(lbl.cget('image') for v in app.style_tiles.values() for lbl in v), timeout=300)
    app._style_chosen('scribble')
    s = app._settings()
    assert s['line_style'] == 'scribble' and app.style_win is None


def test_signature_settings_in_the_window(app):
    app.v['signature'].set('AK 2026')
    app.v['signature_font'].set('Plain')
    app.v['signature_at'].set('Bottom left')
    s = app._settings()
    assert (s['signature'], s['signature_font'], s['signature_at']) == ('AK 2026', 'plain', 'left')
