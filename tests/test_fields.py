"""fields: every field a front end shows edits a real setting, within its own range."""
from engine import defaults
from engine import fields
from engine import style_registry
def test_fields_edit_real_settings_within_range():
    every = fields.fields()
    keys = [f['key'] for f in every]
    assert len(keys) == len(set(keys))
    for f in every:
        assert f['key'] in defaults.DEFAULTS, f['key']
        assert f['group'] in ('drawing', 'paper', 'plotter') and f['label']
        v = defaults.DEFAULTS[f['key']]
        if f['kind'] == 'choice':
            assert v in [c[0] for c in f['choices']], (f['key'], v)
        if f['min'] is not None and f['kind'] != 'bool':
            assert f['min'] <= v <= f['max'], (f['key'], v)


def test_every_style_is_in_one_group_with_a_short_name():
    st = fields.styles()
    keys = [s['key'] for s in st]
    assert sorted(keys) == sorted(s.key for s in style_registry.all_styles())
    assert all(s['group'] != 'other' for s in st), [s['key'] for s in st if s['group'] == 'other']
    assert all(s['name'] and '(' not in s['name'] and s['description'] for s in st)
    assert fields.short_name('Art: rose curve (no picture)') == 'Rose curve'


def test_advice_picks_a_style_for_each_kind_of_picture():
    import numpy as np
    from PIL import Image
    from engine import advice
    yy, xx = np.mgrid[0:300, 0:300]
    soft = Image.fromarray((128 + 20 * np.sin(xx / 40)).astype(np.uint8))
    graphic = Image.fromarray(np.where((xx // 50 + yy // 50) % 2, 0, 255).astype(np.uint8))
    noise = Image.fromarray(np.random.default_rng(1).integers(0, 255, (300, 300)).astype(np.uint8))
    assert advice.kind(soft) == 'soft' and advice.kind(graphic) == 'graphic'
    assert advice.kind(noise) == 'texture' and advice.kind(noise, [(0, 0, 1, 1)]) == 'portrait'
    blob = Image.fromarray(np.where((xx - 150) ** 2 + (yy - 150) ** 2 < 90 ** 2, 60, 255).astype(np.uint8))
    assert advice.kind(blob, [(0, 0, 1, 1)]) == 'subject'          # a cut-out, face or not
    assert advice.kind(Image.new('L', (300, 300), 255)) != 'subject'
    known = {s.key for s in style_registry.all_styles()}
    for k in advice.RULES:
        assert all(r['key'] in known for r in advice.recommend(soft) + [{'key': x} for x, _ in advice.RULES[k]])


def test_stipple_reports_dots_while_placing():
    import numpy as np
    from engine import stipple
    d = np.ones((120, 90))
    seen = []
    pts = stipple.stipple(d, 300, 8, on_dots=seen.append)
    assert len(seen) == 8 and all(p.shape == (300, 2) for p in seen)
    assert seen[-1].max(axis=0)[0] <= 90 and np.allclose(seen[-1], pts)
