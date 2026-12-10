"""Gallery of past drawings (42)."""
import json
import os
import time

from PIL import Image

from gui import gallery
import tsp_core as core
from conftest import make_face


def _add(folder, name='kot', now=1000.0, **kw):
    return gallery.add(folder, name, Image.new('RGB', (800, 600), 'white'),
                       {'stipples': '3000', 'line_style': 'classic', 'image': f'C:/x/{name}.png'},
                       {**core.PREP_DEFAULTS, 'strokes': [('more', 0.05, [(0.1, 0.2)])],
                        'crop': (0.1, 0.1, 0.9, 0.9)},
                       {'line_length_m': 41.3, 'stipples': 3000}, {'gcode': 'C:/x/kot.gcode'},
                       now=now, **kw)


def test_add_and_list_newest_first(tmp_path):
    folder = str(tmp_path)
    a = _add(folder, now=1000)
    b = _add(folder, 'Zażółć gęślą', now=2000)
    es = gallery.entries(folder)
    assert [e['id'] for e in es] == [b, a]
    assert es[0]['name'] == 'Zażółć gęślą' and es[0]['info']['line_length_m'] == 41.3
    assert Image.open(es[0]['thumb']).size == (240, 180)
    assert not [n for n in os.listdir(folder) if n.startswith('.')]          # no half-written entries
    with open(os.path.join(folder, b, 'entry.json'), encoding='utf-8') as f:
        assert json.load(f)['name'] == 'Zażółć gęślą'
    assert '41 m' in gallery.describe(es[0]) and '3000 dots' in gallery.describe(es[0])


def test_same_second_gets_a_new_id_and_prune_keeps_the_newest(tmp_path):
    folder = str(tmp_path)
    ids = [_add(folder, now=1000 + k // 2, limit=3) for k in range(6)]
    assert len(set(ids)) == 6
    assert [e['id'] for e in gallery.entries(folder)] == ids[::-1][:3]


def test_damaged_entries_are_skipped_and_remove_is_safe(tmp_path):
    folder = str(tmp_path)
    good = _add(folder)
    os.makedirs(os.path.join(folder, 'broken'))
    with open(os.path.join(folder, 'broken', 'entry.json'), 'w') as f:
        f.write('{not json')
    assert [e['id'] for e in gallery.entries(folder)] == [good]
    gallery.remove(folder, '..')                  # never leaves the folder
    gallery.remove(folder, good)
    assert gallery.entries(folder) == [] and os.path.isdir(folder)
    assert gallery.entries(str(tmp_path / 'missing')) == []


def test_prep_comes_back_with_tuples(tmp_path):
    folder = str(tmp_path)
    _add(folder)
    e = gallery.entries(folder)[0]
    prep = gallery.prep_from_entry(e, {**core.PREP_DEFAULTS, 'gamma_extra': 1})
    assert prep['crop'] == (0.1, 0.1, 0.9, 0.9)
    assert prep['strokes'] == [('more', 0.05, [(0.1, 0.2)])]
    assert prep['gamma_extra'] == 1                      # keys the entry does not have stay


def test_generate_adds_to_gallery_and_settings_come_back(tmp_path, monkeypatch, private_gallery):
    import tsp_gui
    from conftest import pump_for as pump
    monkeypatch.setattr(tsp_gui, 'CONFIG', str(tmp_path / 'config.json'))
    monkeypatch.setattr(tsp_gui, 'PRESETS', str(tmp_path / 'presets.json'))
    monkeypatch.setattr(tsp_gui, 'GALLERY', private_gallery)
    app = tsp_gui.App()
    app.withdraw()
    try:
        p = str(tmp_path / 'twarz.png')
        make_face(400).convert('RGB').save(p)
        app._open_picture(p)
        app.v['stipples'].set('2000')
        app.v['generations'].set('5')
        app.v['out_dir'].set(str(tmp_path))
        app.v['gcode_dir'].set(str(tmp_path))
        app._start()
        assert pump(app, 120, until=lambda: app.result is not None)
        es = gallery.entries(private_gallery)
        assert len(es) == 1 and es[0]['name'] == 'twarz' and es[0]['v']['stipples'] == '2000'
        assert app.gal_list.size() == 1
        app.v['stipples'].set('9999')
        app._flush()
        app.gal_list.selection_set(0)
        app._gallery_show()
        app._gallery_use(False)
        assert app.v['stipples'].get() == '2000'
        assert 'gallery' in app.hist_list.get('end')
        app._undo()
        assert app.v['stipples'].get() == '9999'
    finally:
        app.destroy()
    time.sleep(0.05)
