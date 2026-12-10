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
from typing import Any, Callable, NamedTuple, Optional, Protocol

import numpy as np

from engine.types import CancelToken, Endpoint, JumpMask, Points, ProgressFn, Settings, StyleKind

KINDS: tuple[StyleKind, ...] = ('tsp', 'loop', 'pattern')


class TspFn(Protocol):
    """inputs.tsp(pts, style='flowing', fixed_ends=True) -> visiting order (indices of pts)."""

    def __call__(self, pts: Points, style: str = ..., fixed_ends: bool = ...) -> np.ndarray: ...


class StyleResult(NamedTuple):
    """What make() returns. A plain (path, jumps) tuple is accepted as well."""
    path: Points                 # (N, 2) pixel points on inputs.dens
    jumps: Optional[JumpMask]    # (N-1,) True on long jumps, or None when there are none


@dataclass
class StyleInputs:
    """What a style gets to work with. The helpers report progress and honour Stop."""
    dens: np.ndarray                     # H x W dot density 0..1 (darker picture = more)
    n: int                               # detail: number of dots (or their equivalent)
    settings: Settings                   # all settings (DEFAULTS merged)
    gray_px: Callable[[], np.ndarray]    # the picture as uint8 H x W (0 = black), made on demand
    stipple: Callable[[int], Points]     # dots -> (dots, 2) points
    tsp: TspFn
    jump_mask: Callable[[Points], JumpMask]
    endpoint: Callable[[Points, Endpoint], Optional[int]] = lambda pts, where: None
    # endpoint(pts, settings['start_at']) -> index of the dot to start from, None = anywhere
    progress: ProgressFn = lambda f, t: None   # 0..1 within the style's step
    cancel: Optional[CancelToken] = None # check_cancel() raises Cancelled once it is set
    check_cancel: Callable[[], None] = lambda: None
    extra: dict[str, Any] = field(default_factory=dict)   # e.g. 'region' map (see tsp_core)

    @property
    def shape(self) -> tuple[int, int]:
        return self.dens.shape


# make(inputs) -> (path, jumps): a StyleResult or any (array-like, array-like or None) pair
MakeFn = Callable[[StyleInputs], tuple[Any, Optional[Any]]]


@dataclass(frozen=True)
class LineStyle:
    key: str
    label: str
    kind: StyleKind
    make: MakeFn
    description: str = ''
    order: int = 100                     # position in the list (built-ins 0..99)

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f'Line style {self.key!r}: kind must be one of {KINDS}')
        if not self.key.isidentifier():
            raise ValueError(f'Line style key {self.key!r} must be a plain word')

    @property
    def count_word(self) -> str:
        return 'detail' if self.kind == 'pattern' else 'dots'


class _Registry:
    """The registered styles. Plugins are imported on first use (ensure_loaded), not when this
    module is imported, so importing the engine stays cheap and has no hidden side effects."""

    def __init__(self) -> None:
        self.styles: dict[str, LineStyle] = {}
        self.loaded = False
        self.load_errors: list[tuple[str, str]] = []   # (module, message) for broken plugins


_REGISTRY = _Registry()
LOAD_ERRORS = _REGISTRY.load_errors     # the same list object; reset() empties it in place


def register(style: LineStyle) -> LineStyle:
    """Add a style. A second style with the same key replaces the first one."""
    _REGISTRY.styles[style.key] = style
    return style


def load_plugins() -> None:
    """Import styles/builtin.py, then every other module in styles/ (once). A plugin that
    fails to import is skipped and listed in LOAD_ERRORS instead of stopping the tool."""
    if _REGISTRY.loaded:
        return
    _REGISTRY.loaded = True
    import styles
    importlib.import_module('styles.builtin')
    names = sorted(m.name for m in pkgutil.iter_modules(styles.__path__)
                   if m.name != 'builtin' and not m.name.startswith('_'))   # _x.py = helpers
    names += [n for n in getattr(styles, 'BUNDLED', ()) if n not in names]   # frozen exe
    for name in names:
        try:
            importlib.import_module('styles.' + name)
        except Exception as e:      # one broken plugin must not stop the tool
            _REGISTRY.load_errors.append((name, f'{type(e).__name__}: {e}'))


ensure_loaded = load_plugins


def unregister(key: str) -> None:
    """Remove a style (for tests that register a temporary one)."""
    _REGISTRY.styles.pop(key, None)


def reset() -> None:
    """Forget every registered style and load error (for tests). The next lookup loads the
    plugins again; modules already imported are re-run so their register() calls happen again."""
    import sys
    _REGISTRY.styles.clear()
    _REGISTRY.load_errors.clear()
    _REGISTRY.loaded = False
    for name in [m for m in sys.modules if m.startswith('styles.')]:
        del sys.modules[name]


def all_styles() -> list[LineStyle]:
    """Every style in list order (loads the plugins on first use)."""
    ensure_loaded()
    return sorted(_REGISTRY.styles.values(), key=lambda st: (st.order, st.label))


def get(key: str) -> LineStyle:
    """The style with this key (loads the plugins on first use). Raises ValueError if unknown."""
    ensure_loaded()
    try:
        return _REGISTRY.styles[key]
    except KeyError:
        raise ValueError(f'Unknown line style {key!r}. Known: ' + ', '.join(keys())) from None


def keys(kind: Optional[StyleKind] = None) -> tuple[str, ...]:
    """Style keys in list order, optionally only those of one kind."""
    return tuple(st.key for st in all_styles() if kind is None or st.kind == kind)


def labels() -> dict[str, str]:
    """{label: key} in list order, for choice lists."""
    return {st.label: st.key for st in all_styles()}


def finish(path: Any, jumps: Optional[Any]) -> StyleResult:
    """Check a style's result and fill in jumps=None. Raises ValueError if it breaks the rules."""
    P = np.asarray(path, float)
    if P.ndim != 2 or P.shape[1] != 2 or len(P) < 2:
        raise ValueError('The line style made no line (fewer than 2 points).')
    if not np.isfinite(P).all():
        raise ValueError('The line style made points that are not numbers.')
    J = np.zeros(len(P) - 1, bool) if jumps is None else np.asarray(jumps, bool)
    if J.shape != (len(P) - 1,):
        raise ValueError('The line style returned the wrong number of jump flags.')
    return StyleResult(P, J)
