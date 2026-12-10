"""The window's look (round 3, GUI ideas 1-12): menu bar, step bar, tool palette, folding
sections, slider number boxes, light and dark look, result cards, status line, zoom and pan,
window memory and the start screen."""
import pytest

tk = pytest.importorskip('tkinter')

from PIL import Image  # noqa: E402

from conftest import make_photo  # noqa: E402
from conftest import pump  # noqa: E402  (the app fixture is in conftest)


def _open(app, tmp_path):
    photo, _ = make_photo()
    p = str(tmp_path / 'look.png')
    photo.save(p)
    app._open_picture(p)
    pump(app, lambda: app.photo_small is not None)


def _labels(menu):
    return [menu.entrycget(i, 'label') for i in range(menu.index('end') + 1) if menu.type(i) != 'separator']


# 1: menu bar
def test_menu_bar_holds_what_the_buttons_did(app):
    assert _labels(app.menubar) == ['File', 'Edit', 'Drawing', 'View', 'Help']
    file_menu = app.nametowidget(app.menubar.entrycget(0, 'menu'))
    for want in ('Open picture...', 'Blank page', 'Open project...', 'Save project...', 'Recent', 'Exit'):
        assert want in _labels(file_menu)
    view_menu = app.nametowidget(app.menubar.entrycget(3, 'menu'))
    assert 'What the dots see' in _labels(view_menu) and 'Dark mode' in _labels(view_menu)


# 2, 8, 12: step bar, status line, start screen
def test_start_screen_then_step_bar_moves_on(app, tmp_path):
    app._draw_picture()
    assert 'window' in [app.cv_pic.type(i) for i in app.cv_pic.find_all()]      # start screen
    app._refresh_bars()
    assert app.step_items['picture'].cget('background') == app.pal['accent']   # the step to do now
    _open(app, tmp_path)
    assert 'window' not in [app.cv_pic.type(i) for i in app.cv_pic.find_all()]
    app._refresh_bars()
    assert app.step_items['picture'].cget('text').startswith('✓')
    assert app.step_items['drawing'].cget('background') == app.pal['accent']
    app._step_go('paper')
    app.update()
    assert app.tabs.select() == str(app.tab_frames['paper'])
    assert app.views.select() == str(app.cv_board)
    app._refresh_bars()
    assert app.v['paper'].get() in app.sb_left.cget('text')
    assert app.sb_mid.cget('text') == 'Ready'
    app._set_link(OSError('down'))
    app._refresh_bars()
    assert app.sb_link.cget('text') == 'CNCjs: no answer'


# 3: tool palette
def test_palette_marks_the_chosen_tool(app):
    app.tool.set('keep')
    lab, colour = app.pal_items['keep']
    assert lab.cget('highlightbackground') == app.pal['accent']
    assert lab.cget('background') == colour
    assert app.pal_items['crop'][0].cget('highlightbackground') == app.pal['bg']
    assert app.tool_lbl.cget('text').startswith('Keep brush')


# 4: folding sections, remembered
def test_sections_fold_and_are_remembered(app):
    from gui import ui_prefs
    f = app._forms[0][0]                         # the Picture page
    r = next(r for r, sec in f.sections.items() if sec[1] == 'Background')
    nxt = min(k for k in f.sections if k > r)
    rows = [w for w in f.grid_slaves() if r < int(w.grid_info()['row']) < nxt]
    assert rows
    app._fold(f, r)
    assert all(not w.grid_info() for w in rows)
    assert 'Picture/Background' in ui_prefs.load()['folded']
    app._fold(f, r)
    assert all(w.grid_info() for w in rows)
    assert ui_prefs.load()['folded'] == []


# 5: number boxes beside the sliders
def test_slider_box_takes_a_typed_value_within_range(app):
    f = app._forms[0][0]
    row = next(int(w.grid_info()['row']) for w in f.grid_slaves(column=0)
               if w.winfo_class() == 'TLabel' and w.cget('text') == 'Sharpen')
    box = f.grid_slaves(row=row, column=2)[0]
    box.delete(0, 'end')
    box.insert(0, '250')
    box.typed()
    assert app.pv['sharpen'].get() == 100          # clamped to the slider's range
    assert box.get() == '100'
    box.delete(0, 'end')
    box.insert(0, 'abc')
    box.typed()
    assert app.pv['sharpen'].get() == 100 and box.get() == '100'


# 6, 10: light and dark look
def test_dark_look_reaches_the_plain_tk_widgets(app):
    import tsp_gui
    from tkinter import ttk
    app._apply_theme(True)
    st = ttk.Style(app)
    assert st.lookup('TCheckbutton', 'indicatorbackground') == tsp_gui.DARK['field']
    assert app.info.cget('background') == tsp_gui.DARK['info']
    assert app.hist_list.cget('background') == tsp_gui.DARK['field']
    app._apply_theme(False)
    assert st.lookup('TCheckbutton', 'indicatorbackground') == tsp_gui.LIGHT['field']
    assert app.cv_pic.cget('background') == tsp_gui.LIGHT['canvas']


# 7: result cards
def test_cards_show_the_result_and_the_board_state(app):
    assert app.cards['time'][2].cget('text') == '—'
    app.result = {'info': {'estimated_plot_min': 42.5, 'line_length_m': 31.2, 'long_jumps': 3,
                           'area_errors': []}}
    app._update_cards()
    assert app.cards['time'][2].cget('text') == '42.5 min'
    assert app.cards['jumps'][2].cget('text') == '3'
    app._safe('err', 'NOT SAFE: test')
    assert app.cards['board'][2].cget('text') == '✗ Not safe'
    assert app.safe_lbl.cget('text') == 'NOT SAFE: test'
    app.result = None
    app._safe('ok', 'fine')
    assert app.cards['board'][2].cget('text') == '✓ Safe'


# 9: zoom and pan
def test_zoom_and_pan_on_a_view(app):
    img = Image.new('L', (400, 300), 255)
    app._show(app.cv_result, img, 'result', 'note')
    assert app._view[app.cv_result][6:8] == (400, 300)          # the whole picture
    app._zoom_by(4, app.cv_result, at=(0.25, 0.25))
    z, fx, fy = app._zoom[app.cv_result]
    assert z == 4 and fx < 0.5 and fy < 0.5
    part_w = app._view[app.cv_result][6]
    assert part_w < 400
    x0, y0, w, h = app._view[app.cv_result][:4]
    app._pan_start(app.cv_result, type('E', (), {'x': x0 + w / 2, 'y': y0 + h / 2})())
    app._pan_move(app.cv_result, type('E', (), {'x': x0 + w / 2 - 5, 'y': y0 + h / 2})())
    assert app._zoom[app.cv_result][1] > fx                         # dragged left = look further right
    app._zoom_by(1000, app.cv_result)
    assert app._zoom[app.cv_result][0] == 16.0
    app._zoom_fit(app.cv_result)
    assert app.cv_result not in app._zoom
    assert app._view[app.cv_result][6:8] == (400, 300)


# 11: window size, place and panel width remembered
def test_window_geometry_is_checked_and_remembered(app):
    import tsp_gui
    assert tsp_gui.window_geometry('900x700+10+20', 1920, 1080) == '900x700+10+20'
    assert tsp_gui.window_geometry('900x700+5000+20', 1920, 1080) == '1360x900'     # off screen
    assert tsp_gui.window_geometry('nonsense', 1920, 1080) == '1360x900'
    assert tsp_gui.window_geometry('3000x2000+0+0', 1920, 1080) == '1920x1080+0+0'
    ui = app._window_prefs()
    assert isinstance(ui['sash'], int) and isinstance(ui['zoomed'], bool)


def test_ui_prefs_with_wrong_types_fall_back(tmp_path):
    import json
    from gui import ui_prefs
    p = tmp_path / 'ui.json'
    p.write_text(json.dumps({'folded': 'x', 'geometry': 5, 'zoomed': 'yes', 'sash': 'wide'}), encoding='utf-8')
    got = ui_prefs.load(str(p))
    assert got['folded'] == [] and got['geometry'] == '' and got['zoomed'] is False and got['sash'] == 0
