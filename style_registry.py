"""style_registry.py - the line style plugin system.

A line style is one LineStyle record: a key (saved in settings and projects), a label for
the window, a kind, and a make(inputs) function that returns one continuous line.

    kind 'tsp'      stippled dots joined by a TSP route (the count is "dots")
    kind 'loop'     a TSP route with a shape drawn round each dot (the count is "dots")
    kind 'pattern'  a line drawn straight from the picture, no stippling (the count is "detail")

make(inputs) gets a StyleInputs and returns (path, jumps):
    path   (N, 2) float array of pixel points on the inputs.dens map (x right, y down)
    jumps  (N-1,) bool array, True where a move is a long jump across white paper,
           or None when the line has no jumps

Every style must keep to the polargraph rules: ONE continuous line (no pen lift), and
every point inside the picture (0..W, 0..H). tsp_core places and checks the line against
the machine's drawing area afterwards, so a style never deals with millimetres.

Adding a style: drop a .py file into the styles/ folder that calls register(LineStyle(...)).
It is picked up the next time the tool starts. styles/builtin.py holds the original styles
and is a good example.
"""
import importlib
import pkgutil
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import numpy as np

KINDS = ('tsp', 'loop', 'pattern')


@dataclass
class StyleInputs:
    """What a style gets to work with. The helpers report progress and honour Stop."""
    dens: np.ndarray                     # H x W dot density 0..1 (darker picture = more)
    n: int                               # detail: number of dots (or their equivalent)
    settings: dict                       # all settings (DEFAULTS merged)
    gray_px: Callable[[], np.ndarray]    # the picture as uint8 H x W (0 = black), made on demand
    stipple: Callable[[int], np.ndarray]                   # dots -> (dots, 2) points
    tsp: Callable[..., np.ndarray]       # tsp(pts, style='flowing', fixed_ends=True) -> order
    jump_mask: Callable[[np.ndarray], np.ndarray]          # path -> (N-1,) bool
    endpoint: Callable[[np.ndarray, str], Optional[int]] = lambda pts, where: None
    # endpoint(pts, settings['start_at']) -> index of the dot to start from, None = anywhere
    progress: Callable[[float, str], None] = lambda f, t: None   # 0..1 within the style's step
    cancel: Any = None                   # threading.Event or None; check_cancel() raises
    check_cancel: Callable[[], None] = lambda: None
    extra: dict = field(default_factory=dict)   # e.g. 'region' map (see tsp_core)

    @property
    def shape(self):
        return self.dens.shape


@dataclass(frozen=True)
class LineStyle:
    key: str
    label: str
    kind: str
    make: Callable[[StyleInputs], tuple]
    description: str = ''
    order: int = 100                     # position in the list (built-ins 0..99)

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f'Line style {self.key!r}: kind must be one of {KINDS}')
        if not self.key.isidentifier():
            raise ValueError(f'Line style key {self.key!r} must be a plain word')

    @property
    def count_word(self):
        return 'detail' if self.kind == 'pattern' else 'dots'


_STYLES: dict = {}
_LOADED = False
LOAD_ERRORS: list = []      # (module, message) for plugins that failed to load


def register(style: LineStyle):
    """Add a style. A second style with the same key replaces the first one."""
    _STYLES[style.key] = style
    return style


def load_plugins():
    """Import styles/builtin.py, then every other module in styles/ (once). A plugin that
    fails to import is skipped and listed in LOAD_ERRORS instead of stopping the tool."""
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    import styles
    importlib.import_module('styles.builtin')
    names = sorted(m.name for m in pkgutil.iter_modules(styles.__path__)
                   if m.name != 'builtin' and not m.name.startswith('_'))   # _x.py = helpers
    names += [n for n in getattr(styles, 'BUNDLED', ()) if n not in names]   # frozen exe
    for name in names:
        try:
            importlib.import_module('styles.' + name)
        except Exception as e:      # one broken plugin must not stop the tool
            LOAD_ERRORS.append((name, f'{type(e).__name__}: {e}'))


def all_styles():
    load_plugins()
    return sorted(_STYLES.values(), key=lambda st: (st.order, st.label))


def get(key) -> LineStyle:
    load_plugins()
    try:
        return _STYLES[key]
    except KeyError:
        raise ValueError(f'Unknown line style {key!r}. Known: ' + ', '.join(keys())) from None


def keys():
    return tuple(st.key for st in all_styles())


def finish(path, jumps: Optional[np.ndarray]):
    """Check a style's result and fill in jumps=None. Raises ValueError if it breaks the rules."""
    P = np.asarray(path, float)
    if P.ndim != 2 or P.shape[1] != 2 or len(P) < 2:
        raise ValueError('The line style made no line (fewer than 2 points).')
    if not np.isfinite(P).all():
        raise ValueError('The line style made points that are not numbers.')
    J = np.zeros(len(P) - 1, bool) if jumps is None else np.asarray(jumps, bool)
    if J.shape != (len(P) - 1,):
        raise ValueError('The line style returned the wrong number of jump flags.')
    return P, J
