"""gallery.py - past drawings with the settings that made them.

Every Generate (and Re-export) adds an entry: a small thumbnail of the drawing and a JSON file
with the form fields, the picture edits and a few numbers from the result. The window lists the
entries newest first and can bring the settings back. Nothing here touches tkinter."""
import json
import os
import shutil
import time

from PIL import Image

DEFAULT_DIR = os.path.join(os.path.expanduser('~'), '.tsp_gui_gallery')
THUMB_SIDE = 240
LIMIT = 300                     # oldest entries are removed beyond this many
INFO_KEYS = ('stipples', 'line_length_m', 'estimated_plot_min', 'drawing_size_mm', 'paper_mm',
             'long_jumps', 'area_errors')


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    try:
        return x.item()          # numpy scalars
    except AttributeError:
        return str(x)


def add(folder, name, thumb, v, prep, info=None, files=None, limit=LIMIT, now=None):
    """Store one drawing. thumb is a PIL image or a picture file. Returns the entry's id."""
    now = time.time() if now is None else now
    stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(now))
    safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in name)[:40] or 'drawing'
    os.makedirs(folder, exist_ok=True)
    eid, k = f'{stamp}_{safe}', 1
    while os.path.exists(os.path.join(folder, eid)):
        k += 1
        eid = f'{stamp}_{safe}_{k}'
    tmp = os.path.join(folder, '.' + eid + '.part')
    os.makedirs(tmp)
    try:
        im = thumb if isinstance(thumb, Image.Image) else Image.open(thumb)
        im = im.convert('RGB')
        im.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.Resampling.LANCZOS)
        im.save(os.path.join(tmp, 'thumb.png'))
        data = {'name': name, 'time': now, 'v': _jsonable(v), 'prep': _jsonable(prep),
                'info': _jsonable({k: (info or {}).get(k) for k in INFO_KEYS}),
                'files': _jsonable(files or {})}
        with open(os.path.join(tmp, 'entry.json'), 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(folder, eid))
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    prune(folder, limit)
    return eid


def entries(folder):
    """[entry dict] newest first. Each has 'id', 'thumb' (path) and the stored fields.
    Damaged entries are skipped."""
    out = []
    if not os.path.isdir(folder):
        return out
    for eid in os.listdir(folder):
        if eid.startswith('.'):
            continue
        e = load(folder, eid)
        if e is not None:
            out.append(e)
    out.sort(key=lambda e: (e.get('time', 0), e['id']), reverse=True)
    return out


def load(folder, eid):
    path = os.path.join(folder, eid, 'entry.json')
    try:
        with open(path, encoding='utf-8') as f:
            e = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(e, dict) or not isinstance(e.get('v'), dict):
        return None
    e['id'] = eid
    e['thumb'] = os.path.join(folder, eid, 'thumb.png')
    e.setdefault('prep', {})
    e.setdefault('info', {})
    e.setdefault('files', {})
    return e


def remove(folder, eid):
    if eid and not eid.startswith('.') and os.sep not in eid and '/' not in eid:
        shutil.rmtree(os.path.join(folder, eid), ignore_errors=True)


def prune(folder, limit=LIMIT):
    for e in entries(folder)[limit:]:
        remove(folder, e['id'])


def prep_from_entry(e, defaults):
    """Picture edits of an entry in the window's form (tuples where the window keeps tuples)."""
    prep = dict(defaults)
    for k, val in e.get('prep', {}).items():
        if k in prep:
            prep[k] = val
    for k in ('crop', 'box'):
        if prep.get(k) is not None:
            prep[k] = tuple(prep[k])
    prep['faces'] = [tuple(b) for b in prep.get('faces') or []]
    prep['strokes'] = [(kind, rad, [tuple(p) for p in pts])
                       for kind, rad, pts in e.get('prep', {}).get('strokes', [])]
    return prep


def describe(e):
    """One line for the list: date, picture, style, dots, line length."""
    v, info = e['v'], e.get('info', {})
    when = time.strftime('%d %b %H:%M', time.localtime(e.get('time', 0)))
    bits = [when, e.get('name', '?'), v.get('line_style', '')]
    if v.get('stipples'):
        bits.append(f'{v["stipples"]} dots')
    if info.get('line_length_m'):
        bits.append(f'{info["line_length_m"]:.0f} m')
    return '  '.join(str(b) for b in bits if b)
