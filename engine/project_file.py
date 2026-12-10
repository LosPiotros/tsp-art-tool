"""project_file.py - save and open a whole drawing as one .tspart file.

A .tspart file is a zip with:
  project.json   format version, the form fields, the picture preparation, picture name
  picture.<ext>  the original picture, byte for byte
  mask.npy       the cut-out mask (when there is one)
  line.npz       the computed line (when there is one), so Re-export works without Generate
Nothing here touches tkinter."""
import io
import json
import os
import zipfile
from typing import Any, Optional

import numpy as np

from engine.types import Computed, PrepSettings

VERSION = 1
EXT = '.tspart'
LINE_ARRAYS = ('tone', 'jumps')    # optional per-point arrays saved with the line


def save_project(path: str, fields: dict[str, Any], prep: PrepSettings, picture_path: str,
                 mask: Optional[np.ndarray] = None, comp: Optional[Computed] = None,
                 comp_prep: Optional[PrepSettings] = None) -> None:
    """fields: form values (JSON-able); prep: picture preparation (strokes may be tuples).
    The file is written next to `path` first and moved into place, so a failed save never
    leaves a half-written project behind. Raises OSError when it cannot be written."""
    meta = {'version': VERSION, 'fields': fields, 'prep': prep_to_json(prep),
            'picture_name': os.path.basename(picture_path), 'picture_path': picture_path}
    if comp is not None:
        meta['line'] = {'W': comp['W'], 'H': comp['H'], 'stipples': comp['stipples'],
                        'compute_settings': comp['compute_settings'],
                        'prep': prep_to_json(comp_prep) if comp_prep is not None else None}
    tmp = path + '.part'
    try:
        _write_zip(tmp, meta, picture_path, mask, comp)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass            # nothing was written, or it is already gone: the real error follows
        raise


def _write_zip(tmp: str, meta: dict[str, Any], picture_path: str, mask: Optional[np.ndarray],
               comp: Optional[Computed]) -> None:
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('project.json', json.dumps(meta, indent=1))
        z.write(picture_path, 'picture' + os.path.splitext(picture_path)[1].lower())
        if mask is not None:
            z.writestr('mask.npy', _npy(np.asarray(mask, np.float32)))
        if comp is not None:
            buf = io.BytesIO()
            arrays = {'path_px': comp['path_px']}
            for k in LINE_ARRAYS:
                if comp.get(k) is not None:
                    arrays[k] = comp[k]
            np.savez_compressed(buf, **arrays)
            z.writestr('line.npz', buf.getvalue())


def load_project(path: str) -> dict[str, Any]:
    """Returns {'fields', 'prep', 'picture_name', 'picture_path', 'picture' (bytes),
    'mask' (or None), 'comp' (or None), 'comp_prep' (or None)}. Raises ValueError when the
    file is not a project this version can read, OSError when it cannot be opened."""
    try:
        with zipfile.ZipFile(path) as z:
            return _read_zip(z)
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as e:
        raise ValueError(f'This is not a readable project file ({type(e).__name__}: {e}).') from e


def _read_zip(z: zipfile.ZipFile) -> dict[str, Any]:
    meta = json.loads(z.read('project.json'))
    if meta.get('version', 0) > VERSION:
        raise ValueError('This project was saved by a newer version of the tool.')
    names = z.namelist()
    pic = next((n for n in names if n.startswith('picture')), None)
    if pic is None:
        raise ValueError('This project file has no picture in it (damaged file?).')
    mask = np.load(io.BytesIO(z.read('mask.npy'))) if 'mask.npy' in names else None
    comp, comp_prep = None, None
    if 'line.npz' in names and 'line' in meta:
        comp, comp_prep = _read_line(meta['line'], np.load(io.BytesIO(z.read('line.npz'))))
    return {'fields': meta['fields'], 'prep': prep_from_json(meta['prep']),
            'picture_name': meta['picture_name'], 'picture_path': meta.get('picture_path', ''),
            'picture': z.read(pic), 'mask': mask, 'comp': comp, 'comp_prep': comp_prep}


def _read_line(line: dict[str, Any], arr: Any) -> tuple[Computed, Optional[PrepSettings]]:
    """The saved line as a computed result, and the photo edits it was made with."""
    comp: Computed = {'path_px': arr['path_px'], 'W': line['W'], 'H': line['H'],
                      'stipples': line['stipples'], 'compute_settings': line['compute_settings']}
    for k in LINE_ARRAYS:
        if k in arr:
            comp[k] = arr[k]
    return comp, (prep_from_json(line['prep']) if line.get('prep') else None)


def _npy(a: np.ndarray) -> bytes:
    buf = io.BytesIO()
    np.save(buf, a)
    return buf.getvalue()


def prep_to_json(prep: PrepSettings) -> dict[str, Any]:
    """Photo edits with their tuples turned into lists, ready for json.dumps."""
    p = dict(prep)
    p['strokes'] = [[kind, rad, [list(pt) for pt in pts]] for kind, rad, pts in prep.get('strokes', [])]
    for k in ('crop', 'box'):
        if p.get(k) is not None:
            p[k] = list(p[k])
    return p


def prep_from_json(p: dict[str, Any]) -> PrepSettings:
    """JSON lists back to the tuples the window uses."""
    p = dict(p)
    p['strokes'] = [(kind, rad, [tuple(pt) for pt in pts]) for kind, rad, pts in p.get('strokes', [])]
    for k in ('crop', 'box'):
        if p.get(k) is not None:
            p[k] = tuple(p[k])
    return p


_jsonable = prep_to_json      # the old name; the phone app's tspapp.py still uses it
