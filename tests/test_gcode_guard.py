"""Only G-code the polargraph firmware (20261206 build) accepts: no arcs (G2/G3 removed), no
probing, no Z or servo commands (no pen lift), every move single-line G0/G1 with X and Y."""
import os
import re

import pytest

import tsp_core as core

ALLOWED = re.compile(r'^(G21|G90|M0|M2|G1 F\d+|G[01] X-?\d+\.\d\d Y-?\d+\.\d\d( F\d+)?)$')


def bad_lines(text):
    return [ln for ln in text.split('\n') if ln and not ALLOWED.match(ln)]


def test_the_pattern_catches_what_the_firmware_refuses():
    assert bad_lines('G21\nG90\nG1 F1200\nG0 X1.00 Y-2.00\nM0\nG1 X1.00 Y2.00 F900\nM2\n') == []
    for bad in ('G2 X1 Y1 I1 J0', 'G3 X1.00 Y1.00 R5', 'G38.2 Z-1', 'M3 S90', 'M5', 'G1 Z1.00',
                'G0 X1.00', 'S1000', 'G1 X1.00 Y1.00 ; comment'):
        assert bad_lines(bad) == [bad]


@pytest.mark.parametrize('style', core.LINE_STYLES)
def test_every_style_writes_only_allowed_gcode(face, settings, style):
    s = {**settings, 'line_style': style, 'stipples': 2000, 'generations': 4,
         'smooth': 'strong', 'feed_dark': 700.0, 'pause_before': True, 'home_at_end': True}
    r = core.export(core.compute(face, s), s)
    with open(r['files']['gcode'], encoding='utf-8') as f:
        text = f.read()
    assert bad_lines(text) == []
    assert text.rstrip('\n').endswith('M2')


def test_plain_options_too(face, settings):
    s = {**settings, 'stipples': 2000, 'generations': 4, 'pause_before': False, 'home_at_end': False}
    text = '\n'.join(core.gcode_lines(core.place(core.compute(face, s), s)['P_work'], s))
    assert bad_lines(text) == []


VPYPE = os.path.join(os.path.expanduser('~'), '.vpype.toml')


@pytest.mark.skipif(not os.path.isfile(VPYPE), reason='no ~/.vpype.toml on this computer')
def test_vpype_profiles_write_no_arcs_or_pen_commands():
    with open(VPYPE, encoding='utf-8') as f:
        text = f.read()
    templates = re.findall(r'^(?:document_start|segment_first|segment|document_end)\s*=\s*"(.*)"\s*$',
                           text, re.M)
    assert templates
    escaped_newline = chr(92) + 'n'             # TOML basic strings keep "\n" as two characters
    words = {line.split()[0] for t in templates for line in t.split(escaped_newline) if line.strip()}
    assert words <= {'G21', 'G90', 'G0', 'G1', 'M0', 'M2'}, words
