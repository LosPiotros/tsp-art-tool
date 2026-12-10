"""The tool's machine defaults must match the plotter's live $$ (owner's dump of 2026-12-05)."""
import os

from engine import machine
import tsp_core as core

DUMP = os.path.join(os.path.dirname(__file__), 'data', 'grbl_settings_2026-12-05.txt')


def live():
    with open(DUMP, encoding='utf-8') as f:
        return machine.parse_grbl_settings(f.read())


def test_dump_has_the_known_values():
    v = live()
    assert (v[28], v[29], v[100], v[101]) == (645.0, 174.4, 80.0, 80.0)
    assert (v[110], v[111], v[120], v[121], v[11]) == (1200.0, 1200.0, 100.0, 100.0, 0.010)
    assert v[22] == 0 and v[3] == 0 and v[1] == 255          # no homing; TMC2209 directions


def test_tool_defaults_match_the_live_settings():
    assert machine.grbl_differences(live(), core.DEFAULTS) == []
    assert machine.MachineConfig() == machine.MachineConfig().with_grbl(live())
    assert machine.MachineConfig.from_settings(core.DEFAULTS) == machine.MachineConfig()
    assert core.DEFAULTS['feed'] <= live()[110] and core.DEFAULTS['feed_dark'] <= live()[111]
