"""machine.py - the plotter's geometry and firmware limits in one place.

Two kinds of machine: 'polargraph' (a pen hanging from two motors, the default) and 'xy' (a
flatbed pen plotter). Both draw the same one continuous line; only the geometry and the safe area
differ.

MachineConfig is read from the tool's settings (from_settings), checked (problems), and used
to convert G-code coordinates to machine coordinates and check the firmware drawing area.
from_grbl() reads the answer to GRBL's $$ command, for the settings sync with CNCjs.

Machine coordinates: (0, 0) is the left motor, X to the right, Y down, in mm.
G-code (work) coordinates: X = 0 is the middle between the motors, Y = 0 is home ($29).
Flatbed ('xy'): machine and work coordinates are the bed, (0, 0) at its top-left corner, Y down.
The G-code itself has Y up from the bottom-left corner when y_up is set (most GRBL plotters).
"""
import re
from dataclasses import dataclass, fields, replace
from typing import Any, Mapping

import numpy as np

from engine.types import Points

# setting key -> GRBL $ number (grbl-polargraph 0.9j)
GRBL_KEYS = {'m28': 28, 'm29': 29, 'accel': 120, 'jdev': 11}
GRBL_MAX_FEED = 110          # $110 / $111: max rate mm/min (the plot speed must stay below it)


# The defaults below are the live $$ (polargraph PROJECT_STATE.md section 2, which the
# polargraph folder's tools\check_machine_values.py compares them with). tsp_core.DEFAULTS uses them.
@dataclass(frozen=True)
class MachineConfig:
    m28: float = 645.0           # $28 motor spacing
    m29: float = 174.4           # $29 home distance below the motors
    area_x_margin: float = 60.0  # firmware: X allowed from this to m28 - this
    area_y_min: float = 80.0     # firmware Y_MIN
    area_y_max: float = 500.0    # firmware Y_MAX
    tension_y: float = 150.0     # above this the belts get very steep
    accel: float = 100.0         # $120 / $121
    jdev: float = 0.010          # $11
    machine: str = 'polargraph'  # 'polargraph' or 'xy' (flatbed)
    bed_w: float = 300.0         # flatbed: the area the pen can reach, mm
    bed_h: float = 220.0
    y_up: bool = True            # flatbed: G-code Y grows upwards from the bottom-left corner

    @property
    def xy(self) -> bool:
        """True for a flatbed XY plotter, False for the hanging polargraph."""
        return self.machine == 'xy'

    @property
    def motor_spacing(self) -> float:
        """Distance between the two motors, mm (GRBL $28, the setting m28)."""
        return self.m28

    @property
    def home_below_motors(self) -> float:
        """How far home (G-code X0 Y0) is below the motors, mm (GRBL $29, the setting m29)."""
        return self.m29

    @classmethod
    def from_settings(cls, s: Mapping[str, Any]) -> 'MachineConfig':
        """The machine part of a settings dict (other keys are ignored); text values from a
        settings file are converted to the field types."""
        types = {f.name: f.type for f in fields(cls)}
        conv = {str: str, bool: _as_bool, 'str': str, 'bool': _as_bool}
        return cls(**{k: conv.get(types[k], float)(v) for k, v in s.items() if k in types})

    def to_settings(self) -> dict[str, Any]:
        """Every field as a settings key -> value."""
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def problems(self) -> list[str]:
        """Plain-language problems (empty list = fine)."""
        out = []
        if self.machine not in MACHINES:
            return [f'Unknown machine kind "{self.machine}".']
        if self.xy:
            if self.bed_w <= 0 or self.bed_h <= 0:
                out.append('The bed width and height must be more than 0.')
            if self.accel <= 0 or self.jdev <= 0:
                out.append('Acceleration and junction deviation must be above 0.')
            return out
        if self.motor_spacing <= 2 * self.area_x_margin:
            out.append(f'$28 (motor spacing) must be more than twice the area X margin '
                       f'({2 * self.area_x_margin:.0f} mm).')
        if self.home_below_motors <= 0:
            out.append('$29 (home below the motors) must be more than 0.')
        if self.area_y_max <= self.area_y_min:
            out.append('The area bottom (machine Y) must be below the top limit.')
        if self.accel <= 0 or self.jdev <= 0:
            out.append('Acceleration and junction deviation must be above 0.')
        return out

    @property
    def x_range(self) -> tuple[float, float]:
        """Machine X the firmware allows: (low, high)."""
        if self.xy:
            return 0.0, self.bed_w
        return self.area_x_margin, self.motor_spacing - self.area_x_margin

    @property
    def y_range(self) -> tuple[float, float]:
        """Machine Y the firmware allows: (top, bottom)."""
        return (0.0, self.bed_h) if self.xy else (self.area_y_min, self.area_y_max)

    @property
    def home(self) -> tuple[float, float]:
        """Where the pen is at G-code X0 Y0, in machine coordinates."""
        if self.xy:
            return 0.0, (self.bed_h if self.y_up else 0.0)
        return self.motor_spacing / 2, self.home_below_motors

    @property
    def home_work(self) -> tuple[float, float]:
        """The same point in work coordinates."""
        return self.home if self.xy else (0.0, 0.0)

    def work_to_machine(self, P: Any) -> Points:
        """G-code (work) coordinates -> machine coordinates (see the module docstring)."""
        if self.xy:
            return np.asarray(P, float)
        return np.asarray(P, float) + [self.motor_spacing / 2, self.home_below_motors]

    def to_gcode(self, P: Any) -> Points:
        """Work coordinates -> the numbers written in the G-code."""
        P = np.asarray(P, float)
        if self.xy and self.y_up:
            return np.c_[P[:, 0], self.bed_h - P[:, 1]]
        return P

    def inside(self, x0: float, y0: float, x1: float, y1: float) -> bool:
        """True when the machine-coordinate box is inside the firmware drawing area."""
        lo, hi = self.x_range
        top, bottom = self.y_range
        return x0 >= lo and x1 <= hi and y0 >= top and y1 <= bottom

    def check_area(self, P_work: Points) -> tuple[list[str], list[str]]:
        """Compare every point with the firmware's drawing area. Returns (errors, warnings)."""
        M = self.work_to_machine(P_work)
        x_lo, x_hi = self.x_range
        errors, warns = [], []
        if self.xy:
            out = int(((M[:, 0] < 0) | (M[:, 0] > self.bed_w) | (M[:, 1] < 0) | (M[:, 1] > self.bed_h)).sum())
            if out:
                errors.append(f'{out} points are outside the plotter bed ({self.bed_w:.0f} x '
                              f'{self.bed_h:.0f} mm). The plotter would hit its end stops.')
            return errors, warns
        refused = 'The firmware refuses these moves with error:33.'
        nx = int(((M[:, 0] < x_lo) | (M[:, 0] > x_hi)).sum())
        ny = int((M[:, 1] < self.area_y_min).sum())
        nb = int((M[:, 1] > self.area_y_max).sum())
        if nx:
            errors.append(f'{nx} points are outside the firmware X area ({x_lo:.0f}-{x_hi:.0f} mm '
                          'machine X). ' + refused)
        if ny:
            errors.append(f'{ny} points are above the firmware limit (machine Y < '
                          f'{self.area_y_min:.0f} mm). ' + refused)
        if nb:
            errors.append(f'{nb} points are below the firmware limit (machine Y > '
                          f'{self.area_y_max:.0f} mm). ' + refused)
        nt = int((M[:, 1] < self.tension_y).sum())
        if nt and not ny:
            warns.append(f'{nt} points are in the steep-belt zone near the top (machine Y < '
                         f'{self.tension_y:.0f} mm). Motors may skip steps there.')
        return errors, warns

    def with_grbl(self, values: Mapping[int, float]) -> 'MachineConfig':
        """A copy with the values read from GRBL ($ number -> value) filled in (the polargraph
        firmware's $28/$29; on a flatbed only the motion values)."""
        if self.xy:
            values = {n: v for n, v in values.items() if n not in (28, 29)}
        upd = {k: values[n] for k, n in GRBL_KEYS.items() if n in values}
        return replace(self, **upd)


MACHINES = ('polargraph', 'xy')


def _as_bool(v: Any) -> bool:
    """A setting read as yes/no: True, 'true', '1', 'yes', 'on' (any case) are yes."""
    return v if isinstance(v, bool) else str(v).strip().lower() in ('1', 'true', 'yes', 'on')


# Starting points for "My plotter". Values not named keep the polargraph defaults above.
PROFILES = {
    'polargraph': ('Hanging plotter (polargraph)', 'Two motors on a wall or board, the pen hangs from belts.',
                   {'machine': 'polargraph'}),
    'xy_a4': ('Flatbed plotter, A4 size', 'A GRBL pen plotter with a 300 x 220 mm bed, origin bottom left.',
              {'machine': 'xy', 'bed_w': 300.0, 'bed_h': 220.0, 'y_up': True}),
    'xy_a3': ('Flatbed plotter, A3 size', 'A GRBL pen plotter with a 430 x 300 mm bed, origin bottom left.',
              {'machine': 'xy', 'bed_w': 430.0, 'bed_h': 300.0, 'y_up': True}),
}


def profile_settings(key: str) -> dict[str, Any]:
    """The machine values of a profile (every MachineConfig field)."""
    return {**MachineConfig().to_settings(), **PROFILES[key][2]}


def centred_paper(m: MachineConfig, paper_wh: tuple[float, float]) -> dict[str, float]:
    """paper_center_x / paper_top_y that put a paper of this size in the middle of the safe area
    (on a polargraph: the middle of the X range, the top just below the steep-belt zone)."""
    pw, ph = paper_wh
    if m.xy:
        return {'paper_center_x': round(m.bed_w / 2, 1), 'paper_top_y': round((m.bed_h - ph) / 2, 1)}
    top = max(m.area_y_min, m.tension_y)
    return {'paper_center_x': round((sum(m.x_range) / 2) - m.motor_spacing / 2, 1),
            'paper_top_y': round(top + max(0.0, (m.area_y_max - top - ph) / 2) - m.home_below_motors, 1)}


def parse_grbl_settings(text: str) -> dict[int, float]:
    """GRBL's answer to $$ ('$28=645.000 (comment)' lines) -> {number: value}."""
    out = {}
    for m in re.finditer(r'^\$(\d+)=(-?[\d.]+)', text, re.M):
        out[int(m.group(1))] = float(m.group(2))
    return out


def grbl_differences(values: Mapping[int, float], s: Mapping[str, Any]) -> list[tuple[str, float, float]]:
    """[(label, tool value, GRBL value)] where the tool's settings differ from GRBL's $$."""
    diffs = []
    for key, n in GRBL_KEYS.items():
        if n in values and abs(float(s[key]) - values[n]) > 1e-6:
            diffs.append((f'${n} ({key})', float(s[key]), values[n]))
    for n in (GRBL_MAX_FEED, GRBL_MAX_FEED + 1):
        if n in values and max(float(s['feed']), float(s['feed_dark'])) > values[n]:
            diffs.append((f'${n} max speed is below the plot speed', max(float(s['feed']),
                                                                         float(s['feed_dark'])), values[n]))
    return diffs
