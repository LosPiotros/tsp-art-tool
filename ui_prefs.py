"""ui_prefs.py - window preferences that are not drawing settings: recent files, theme,
language, folded sections, window size and place. Kept in ~/.tsp_gui_ui.json (UTF-8), apart from the drawing settings, so presets,
projects and the gallery never carry them. No GUI."""
import json
import os

PATH = os.path.join(os.path.expanduser('~'), '.tsp_gui_ui.json')
RECENT_MAX = 12
PICTURE_EXT = ('.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff', '.webp')
PROJECT_EXT = ('.tspart',)
DEFAULTS = {'recent': [], 'theme': 'light', 'language': 'en', 'folded': [], 'geometry': '',
            'zoomed': False, 'sash': 0}


def load(path=None):
    """The preferences, with defaults for anything missing or unreadable."""
    try:
        with open(path or PATH, encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    out = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    out['recent'] = [p for p in out['recent'] if isinstance(p, str)][:RECENT_MAX]
    for k in ('folded', 'geometry', 'zoomed', 'sash'):        # wrong type in the file: default
        if type(out[k]) is not type(DEFAULTS[k]):
            out[k] = DEFAULTS[k]
    out['folded'] = [s for s in out['folded'] if isinstance(s, str)]
    return out


def save(prefs, path=None):
    """Write the preferences. Returns '' or why it failed (never raises)."""
    path = path or PATH
    try:
        part = path + '.part'
        with open(part, 'w', encoding='utf-8') as f:
            json.dump({k: prefs.get(k, v) for k, v in DEFAULTS.items()}, f, indent=1, ensure_ascii=False)
        os.replace(part, path)
        return ''
    except OSError as e:
        return str(e)


def add_recent(prefs, file_path):
    """prefs with file_path first in the recent list (no repeats, case-insensitive on Windows)."""
    full = os.path.abspath(file_path)
    key = os.path.normcase(full)
    rest = [p for p in prefs.get('recent', []) if os.path.normcase(p) != key]
    return {**prefs, 'recent': [full] + rest[:RECENT_MAX - 1]}


def kind_of(file_path):
    """'picture', 'project' or None, from the file name."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext in PICTURE_EXT:
        return 'picture'
    if ext in PROJECT_EXT:
        return 'project'
    return None
