"""Golden regression test: a fixed small picture must give exactly the same dots, line and
G-code as recorded in golden.json. Refactors must keep this passing unchanged.
Intentional algorithm changes: regenerate with  python tests/test_golden.py --update
and write down the before/after line length.

Exact checksums are only compared when numpy/scipy versions match the recorded ones
(random-number and float details can differ between versions); otherwise the line
length must match within 1 %."""
import hashlib
import json
import os
import sys

import numpy as np
import scipy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import tsp_core as core  # noqa: E402
from conftest import make_face  # noqa: E402

GOLDEN = os.path.join(HERE, 'golden.json')
CASES = {
    'auto_ends': {'stipples': 3000, 'generations': 12},
    'fixed_ends': {'stipples': 3000, 'generations': 12, 'start_at': 'bottom', 'end_at': 'home'},
    'classic': {'stipples': 3000, 'generations': 12, 'line_style': 'classic'},
}
# History of intentional changes (line length of 'auto_ends'):
#   2026-12-04 v2 as delivered ............................ 7269.80 mm
#   2026-12-04 step 6: coarse-to-fine stippling + greedy start / pruned 2-opt ('flowing')
#              ............................................ see golden.json


def run_case(extra):
    s = {**core.DEFAULTS, 'margin': 0, **extra}
    comp = core.compute(make_face(400), s)
    pl = core.place(comp, s)
    gcode = '\n'.join(core.gcode_lines(pl['P_work'], s)) + '\n'
    pts = np.round(np.sort(comp['path_px'].view('f8,f8'), axis=0).view('f8'), 3)
    return {
        'dots_sha': hashlib.sha256(pts.tobytes()).hexdigest()[:16],
        'gcode_sha': hashlib.sha256(gcode.encode()).hexdigest()[:16],
        'line_mm': round(float(np.linalg.norm(np.diff(pl['P_paper'], axis=0), axis=1).sum()), 2),
    }


def versions():
    return {'numpy': np.__version__, 'scipy': scipy.__version__}


def test_golden():
    gold = json.load(open(GOLDEN))
    exact = gold['versions'] == versions()
    for name, extra in CASES.items():
        got, want = run_case(extra), gold['cases'][name]
        assert abs(got['line_mm'] - want['line_mm']) <= 0.01 * want['line_mm'], (name, got, want)
        if exact:
            assert got == want, (name, got, want)


if __name__ == '__main__' and '--update' in sys.argv:
    data = {'versions': versions(), 'cases': {k: run_case(v) for k, v in CASES.items()}}
    json.dump(data, open(GOLDEN, 'w'), indent=1)
    print(json.dumps(data, indent=1))
