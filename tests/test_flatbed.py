"""Flatbed (XY) plotter profile: G-code Y flip, bed check, profiles, fields."""
import numpy as np

import core_export
import core_fields
import core_paper
import machine
import tsp_core as core

XY = {**core.DEFAULTS, **machine.profile_settings('xy_a4')}


def test_polargraph_default_is_unchanged():
    m = machine.MachineConfig.from_settings(core.DEFAULTS)
    assert not m.xy and m.home_work == (0.0, 0.0)
    P = np.array([[1.0, 2.0], [3.0, 4.0]])
    assert np.array_equal(m.to_gcode(P), P)


def test_flatbed_gcode_flips_y_when_y_grows_upwards():
    P = np.array([[10.0, 20.0], [30.0, 40.0]])
    lines = core_export.gcode_lines(P, {**XY, 'pause_before': False, 'home_at_end': False})
    assert 'G1 X10.00 Y200.00' in lines and 'G1 X30.00 Y180.00' in lines
    down = core_export.gcode_lines(P, {**XY, 'y_up': False, 'pause_before': False, 'home_at_end': False})
    assert 'G1 X10.00 Y20.00' in down


def test_flatbed_refuses_points_off_the_bed():
    m = machine.MachineConfig.from_settings(XY)
    errors, warns = m.check_area(np.array([[10.0, 10.0], [310.0, 10.0], [10.0, 230.0]]))
    assert len(errors) == 1 and '2 points' in errors[0] and 'bed' in errors[0] and not warns
    assert m.check_area(np.array([[0.0, 0.0], [300.0, 220.0]])) == ([], [])


def test_flatbed_needs_a_bed():
    assert machine.MachineConfig(machine='xy', bed_w=0).problems()
    assert machine.MachineConfig(machine='lathe').problems()


def test_profile_centres_a4_sideways_on_a_small_bed():
    s = {**core.DEFAULTS, 'paper': 'A4', 'orientation': 'portrait'}
    out = core_paper.apply_profile('xy_a4', s)
    assert out['machine'] == 'xy' and out['orientation'] == 'landscape'
    pw, ph = core_paper.paper_size({**s, **out})
    P = core_paper.paper_to_work(np.array([[0, 0], [pw, ph]], float), {**s, **out})
    assert machine.MachineConfig.from_settings(out).check_area(P) == ([], [])


def test_profile_back_to_polargraph_restores_the_placement():
    out = core_paper.apply_profile('polargraph', {**XY, 'paper_center_x': 150.0, 'orientation': 'landscape'})
    assert out['machine'] == 'polargraph' and out['orientation'] == core.DEFAULTS['orientation']
    assert out['paper_center_x'] == core.DEFAULTS['paper_center_x']


def test_polargraph_fields_hide_on_a_flatbed():
    f = {x['key']: x for x in core_fields.fields()}
    assert f['m28']['show_if'] == {'machine': ['polargraph']}
    assert f['bed_w']['show_if'] == {'machine': ['xy']}
    assert [k for k, *_ in f['machine']['choices']] == list(machine.MACHINES)
