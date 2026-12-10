"""REVIEW.md findings 6, 7, 8, 10 and 11 (2026-12-05)."""
import os
import zipfile

import numpy as np
import pytest

from engine import machine
from engine import project_file
from engine import image
import tsp_core as core
from engine.machine import MachineConfig


# ------------------------------------------------------------------ 10: faster cut-out tidy
def _tidy_mask_reference(fg):
    """The loop version from before 2026-12-05."""
    cv2 = image.cv2
    h, w = fg.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= 0.003 * w * h
    fg = np.where(keep[labels], 255, 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(255 - fg)
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if not (x == 0 or y == 0 or x + bw >= w or y + bh >= h) and area < 0.002 * w * h:
            fg[labels == i] = 255
    return fg


@pytest.mark.parametrize('seed', [0, 1, 2])
def test_tidy_mask_same_as_before(seed):
    rng = np.random.default_rng(seed)
    fg = np.zeros((300, 400), np.uint8)
    fg[40:260, 60:340] = 255
    fg[rng.random(fg.shape) < 0.04] = 0              # holes
    fg[rng.random(fg.shape) < 0.01] = 255            # specks
    assert np.array_equal(image._tidy_mask(fg.copy()), _tidy_mask_reference(fg.copy()))


# ------------------------------------------------------------------ 7: G-code line numbers
@pytest.mark.parametrize('pause', [True, False])
@pytest.mark.parametrize('feeds', [False, True])
def test_line_numbers_match_the_gcode(pause, feeds):
    P = np.array([[0, 0], [1, 1], [1.001, 1.001], [5, 2], [5, 2], [9, -3]], float)
    s = {**core.DEFAULTS, 'pause_before': pause}
    F = np.array([1200, 1200, 900, 900, 900, 600], float) if feeds else None
    lines = core.gcode_lines(P, s, F)
    nums = core.gcode_line_numbers(P, s)
    for p, n in zip(np.round(P, 2), nums):
        assert lines[n - 1].startswith(f'G1 X{p[0]:.2f} Y{p[1]:.2f}')


# ------------------------------------------------------------------ 6: MachineConfig
def test_machine_config_rules():
    mc = MachineConfig.from_settings(core.DEFAULTS)
    assert mc.problems() == [] and mc.x_range == (60.0, 585.0) and mc.home == (322.5, 174.4)
    bad = MachineConfig(m28=100, area_x_margin=60).problems()
    assert '$28' in bad[0] and '120' in bad[0]
    wide = MachineConfig(m28=100, area_x_margin=40).problems()
    assert wide == []                                      # the rule follows the margin
    assert core.check_settings({**core.DEFAULTS, 'm28': 100, 'area_x_margin': 40}) == []
    assert MachineConfig.from_settings(core.DEFAULTS).to_settings()['m29'] == 174.4


def test_machine_config_check_area_matches_core():
    P = np.array([[-300, 0], [0, -100], [0, 400], [0, -30], [0, 0]], float)
    s = dict(core.DEFAULTS)
    assert core.check_area(P, s) == MachineConfig.from_settings(s).check_area(P)
    errors, warns = core.check_area(P, s)
    assert len(errors) == 3 and warns == []


def test_parse_grbl_settings_and_differences():
    text = ('$0=10 (step pulse, usec)\r\n$11=0.010 (junction deviation, mm)\r\n'
            '$28=645.000\r\n$29=177.400\r\n$110=1000.000\r\n$120=100.000\r\nok\r\n')
    v = machine.parse_grbl_settings(text)
    assert v[28] == 645.0 and v[29] == 177.4 and v[0] == 10.0
    s = dict(core.DEFAULTS)
    diffs = machine.grbl_differences(v, s)
    labels = [d[0] for d in diffs]
    assert any('$29' in x for x in labels) and any('$110' in x for x in labels)
    assert not any('$28' in x for x in labels)
    mc = MachineConfig.from_settings(s).with_grbl(v)
    assert mc.m29 == 177.4 and mc.accel == 100.0


# ------------------------------------------------------------------ 8: presets file
def test_damaged_presets_file_is_never_overwritten(tmp_path, monkeypatch):
    import tsp_gui
    p = tmp_path / 'presets.json'
    monkeypatch.setattr(tsp_gui, 'PRESETS', str(p))
    assert tsp_gui.read_user_presets() == {}               # no file yet
    p.write_text('{"mine": {"stipples": 1', encoding='utf-8')
    with pytest.raises(ValueError, match='left as it is'):
        tsp_gui.read_user_presets()
    p.write_text('[1, 2]', encoding='utf-8')
    with pytest.raises(ValueError):
        tsp_gui.read_user_presets()
    tsp_gui.write_user_presets({'kot ż': {'stipples': 1000}})
    assert tsp_gui.read_user_presets() == {'kot ż': {'stipples': 1000}}


def test_old_cp1252_settings_file_still_reads(tmp_path):
    import tsp_gui
    p = tmp_path / 'c.json'
    p.write_bytes('{"name": "kot \xe9"}'.encode('cp1252'))
    assert tsp_gui.read_json(str(p)) == {'name': 'kot é'}


# ------------------------------------------------------------------ 11: project file errors
def test_project_without_picture_is_a_clear_error(tmp_path):
    p = tmp_path / 'x.tspart'
    with zipfile.ZipFile(p, 'w') as z:
        z.writestr('project.json', '{"version": 1, "fields": {}, "prep": {}, "picture_name": "a.png"}')
    with pytest.raises(ValueError, match='no picture'):
        project_file.load_project(str(p))


def test_failed_project_save_leaves_no_part_file(tmp_path):
    target = tmp_path / 'p.tspart'
    with pytest.raises(OSError):
        project_file.save_project(str(target), {}, dict(core.PREP_DEFAULTS),
                                  str(tmp_path / 'missing.png'))
    assert os.listdir(tmp_path) == []
