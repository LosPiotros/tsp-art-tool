import os
import sys
import time

import numpy as np
import pytest
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tsp_core as core  # noqa: E402


def make_face(size=400, background=255):
    """Synthetic test picture: grey 'head' with dark eyes on a plain background."""
    im = Image.new('L', (size, size), background)
    d = ImageDraw.Draw(im)
    s = size
    d.ellipse((0.15 * s, 0.12 * s, 0.85 * s, 0.9 * s), fill=150)
    d.ellipse((0.3 * s, 0.35 * s, 0.42 * s, 0.47 * s), fill=30)
    d.ellipse((0.58 * s, 0.35 * s, 0.70 * s, 0.47 * s), fill=30)
    d.polygon([(0.5 * s, 0.55 * s), (0.45 * s, 0.65 * s), (0.55 * s, 0.65 * s)], fill=90)
    return im


def make_photo(size=480, seed=0):
    """RGB 'photo': the face on a noisy, mid-grey tiled floor (for cut-out tests)."""
    rng = np.random.default_rng(seed)
    floor = np.full((size, size), 175, np.float32)
    floor[::40, :] = 120
    floor[:, ::40] = 120
    floor += rng.normal(0, 6, floor.shape)
    face = np.asarray(make_face(size, background=0), np.float32)
    inside = face > 0
    g = np.where(inside, face, floor).clip(0, 255).astype(np.uint8)
    rgb = np.stack([g, (g * 0.9).astype(np.uint8), (g * 0.8).astype(np.uint8)], -1)
    # tint the floor blue-ish so it differs in colour too, like a real photo
    rgb[~inside, 2] = np.clip(rgb[~inside, 2].astype(int) + 40, 0, 255)
    return Image.fromarray(rgb, 'RGB'), inside


@pytest.fixture
def settings(tmp_path):
    return {**core.DEFAULTS, 'out_dir': str(tmp_path), 'gcode_dir': str(tmp_path),
            'image': str(tmp_path / 'face.png')}


@pytest.fixture
def face():
    return make_face()


@pytest.fixture(autouse=True)
def private_gallery(tmp_path, monkeypatch):
    """No test writes into the real gallery or plotter connection file."""
    from gui import gallery
    from engine import cncjs
    from gui import ui_prefs
    monkeypatch.setattr(cncjs, 'CONFIG', str(tmp_path / 'cncjs.json'))
    monkeypatch.setattr(ui_prefs, 'PATH', str(tmp_path / 'ui.json'))
    folder = str(tmp_path / 'gallery')
    monkeypatch.setattr(gallery, 'DEFAULT_DIR', folder)
    if 'tsp_gui' in sys.modules:
        monkeypatch.setattr(sys.modules['tsp_gui'], 'GALLERY', folder)
    return folder


@pytest.fixture(autouse=True)
def fresh_dots():
    """Every test places its own dots (no reuse from an earlier test)."""
    from engine import export
    export.clear_dots_cache()
    yield
    export.clear_dots_cache()


# ---------------------------------------------------------------- real-window fixtures
@pytest.fixture
def app(tmp_path, monkeypatch):
    tk = pytest.importorskip('tkinter')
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


class Ev:
    def __init__(self, x, y):
        self.x, self.y = x, y


def drag(app, tool, a, b):
    """Mouse drag on the picture from fraction a to fraction b."""
    app.tool.set(tool)
    x0, y0, w, h = app._disp
    app._mouse_down(Ev(x0 + a[0] * w, y0 + a[1] * h))
    app._mouse_move(Ev(x0 + (a[0] + b[0]) / 2 * w, y0 + (a[1] + b[1]) / 2 * h))
    app._mouse_up(Ev(x0 + b[0] * w, y0 + b[1] * h))
    app.update()


def pump_for(app, sec, until=None):
    """Run the Tk event loop for up to sec seconds; True as soon as until() is true."""
    t = time.time()
    while time.time() - t < sec:
        app.update()
        if until and until():
            return True
        time.sleep(0.01)
    return False
