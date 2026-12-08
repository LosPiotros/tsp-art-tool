"""core_fields: every field a front end shows edits a real setting, within its own range."""
import core_defaults
import core_fields


def test_fields_edit_real_settings_within_range():
    fields = core_fields.fields()
    keys = [f['key'] for f in fields]
    assert len(keys) == len(set(keys))
    for f in fields:
        assert f['key'] in core_defaults.DEFAULTS, f['key']
        assert f['group'] in ('drawing', 'paper', 'plotter') and f['label']
        v = core_defaults.DEFAULTS[f['key']]
        if f['kind'] == 'choice':
            assert v in [c[0] for c in f['choices']], (f['key'], v)
        if f['min'] is not None and f['kind'] != 'bool':
            assert f['min'] <= v <= f['max'], (f['key'], v)
