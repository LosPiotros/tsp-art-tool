"""Polish interface (round 3, idea 13): translations are complete and consistent, and the window
works in Polish (shown labels Polish, stored settings unchanged)."""
import re

import pytest

pytest.importorskip('gui.i18n', reason='the Polish texts (gui/i18n.py) are kept out of git')

from gui import translate  # noqa: E402
@pytest.fixture
def polish():
    translate.set_language('pl')
    yield
    translate.set_language('en')


def _fields(s):
    return sorted(re.findall(r'\{(\w*)\}', s))


def test_templates_keep_their_fields():
    for en, pl in translate.PL.items():
        assert _fields(en) == _fields(pl), en


def test_english_is_untouched_and_unknown_text_passes_through(polish):
    assert translate.T('Generate') == 'Generuj'
    assert translate.T('  Line style\n') == '  Styl linii\n'           # spaces and newlines kept
    assert translate.T('something new') == 'something new'
    translate.set_language('en')
    assert translate.T('Generate') == 'Generate'
    translate.set_language('xx')
    assert translate.LANG == 'en'


def test_every_tip_and_drop_down_label_has_polish(polish):
    from gui import tips
    import tsp_gui
    missing = [k for k, text in tips.TIPS.items() if translate.T(text) == text]
    assert not missing, missing
    for setting, table in tsp_gui.BASE_LABELLED.items():
        polish_labels = translate.labelled(table)
        assert sorted(polish_labels.values()) == sorted(table.values()), setting     # same stored keys
        assert len(polish_labels) == len(table), setting                            # no two labels merged
        untranslated = [label for label in table if translate.T(label) == label and label not in ('Spiral',)]
        assert not untranslated or setting == 'line_style', (setting, untranslated)
    for _, _, _, name in tsp_gui.TOOLS:
        assert translate.T(name) != name
    for _, step in tsp_gui.STEPS:
        assert translate.T(step) != step


@pytest.fixture
def app_pl(tmp_path, monkeypatch):
    tk = pytest.importorskip('tkinter')
    try:
        tk.Tk().destroy()
    except Exception as e:
        pytest.skip(f'no usable Tk display: {e}')
    import tsp_gui
    from gui import ui_prefs
    ui_prefs.save({**ui_prefs.load(), 'language': 'pl'})
    monkeypatch.setattr(tsp_gui, 'CONFIG', str(tmp_path / 'settings.json'))
    monkeypatch.setattr(tsp_gui, 'PRESETS', str(tmp_path / 'presets.json'))
    boxes = []
    for name in ('showerror', 'showwarning', 'showinfo'):
        # under the translating wrapper, so the boxes show what the owner would read
        monkeypatch.setattr(tsp_gui._messagebox, name, lambda *a, _n=name, **k: boxes.append((_n,) + a))
    a = tsp_gui.App()
    a.boxes = boxes
    a.v['out_dir'].set(str(tmp_path))
    a.v['gcode_dir'].set(str(tmp_path))
    a.update()
    yield a
    a.destroy()
    translate.set_language('en')
    tsp_gui.LABELLED = dict(tsp_gui.BASE_LABELLED)


def test_window_in_polish_keeps_the_stored_settings(app_pl):
    import tsp_gui
    a = app_pl
    labels = [a.menubar.entrycget(i, 'label') for i in range(a.menubar.index('end') + 1)]
    assert labels == ['Plik', 'Edycja', 'Rysunek', 'Widok', 'Pomoc']
    assert a.go_btn.cget('text') == 'Generuj   (F5)'
    assert a.views.tab(a.cv_board, 'text') == 'Tablica'
    assert a.title() == 'Grafika TSP dla polargrafu'
    s = a._settings()
    assert s['line_style'] == tsp_gui.core.DEFAULTS['line_style']        # Polish label -> same key
    a.v['tone_model'].set('Wg tuszu (grubość pisaka i kropki)')
    assert a._settings()['tone_model'] == 'ink'
    a._apply({'border': 'wavy'})
    assert a.v['border'].get() == 'Falista ramka'
    f = a._forms[0][0]
    r = next(r for r, sec in f.sections.items() if sec[1] == 'Background')
    assert f.sections[r][0].cget('text').endswith('Tło')
    a._fold(f, r)
    assert 'Picture/Background' in a.ui['folded']                      # remembered by the English name
    a._fold(f, r)
    a.status.configure(text='Open a picture first')
    assert a.status.cget('text') == 'Najpierw otwórz obraz'
    a._start()                                                           # no picture: a Polish dialog
    assert a.boxes[-1][1:] == ('Brak obrazu', 'Najpierw otwórz obraz.')


def test_result_report_in_polish(polish):
    import tsp_gui
    info = {'area_errors': [], 'area_warnings': [], 'stipples': 30000, 'drawing_size_mm': '180 x 250',
            'paper_mm': 'A4', 'line_length_m': 40.1, 'longest_jump_mm': 3.2, 'long_jumps': 0,
            'long_jumps_m': 0.0, 'start_point': '(0, 0)', 'end_point': '(1, 1)', 'estimated_plot_min': 61}
    r = {'info': info, 'files': {'gcode': 'x.gcode'}}
    s = {'line_style': 'flowing', 'feed': 1200.0}
    text = ''.join(t for t, _ in tsp_gui.result_report(r, s))
    assert 'Szacowany czas rysowania: ok. 61 min przy F1200' in text
    assert '30,000 kropek, rysunek 180 x 250 mm na A4' in text


def test_language_choice_is_saved(app_pl, monkeypatch):
    import tsp_gui
    from gui import ui_prefs
    shown = []
    monkeypatch.setattr(tsp_gui._messagebox, 'showinfo', lambda *a, **k: shown.append(a))
    app_pl._set_language('en')
    assert ui_prefs.load()['language'] == 'en' and shown


# Polish texts whose English key the code builds at run time, so it never appears as one string
# constant: t.capitalize() of 'portrait' / 'landscape', and the cut-out hint + the rembg hint.
BUILT_AT_RUN_TIME = {
    'Portrait', 'Landscape',
    'Drag a Subject box, press Cut out. If it gets something\nwrong, paint Keep / Remove strokes '
    'and press Cut out\nagain. Removed areas show pale red.\nAI button: pip install rembg',
}


def test_no_polish_text_for_english_that_is_gone():
    """Editing an English text silently drops its Polish one (the window falls back to English).
    Every PL key must still be a string in the code (adjacent literals count as one, which is why
    this walks the syntax tree instead of searching the text)."""
    import ast
    import glob
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    consts = set()
    for path in [p for d in ('', 'engine', 'gui', 'styles') for p in glob.glob(os.path.join(root, d, '*.py'))]:
        if os.path.basename(path) in ('translate.py', 'i18n.py'):
            continue
        with open(path, encoding='utf-8') as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                consts.update((node.value, node.value.strip()))
    gone = [k for k in translate.PL
            if k not in consts and k.strip() not in consts and k not in BUILT_AT_RUN_TIME]
    assert gone == [], 'PL entries whose English text is no longer in the code: %r' % gone
