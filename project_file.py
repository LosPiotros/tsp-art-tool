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

import numpy as np

VERSION = 1
EXT = '.tspart'


def save_project(path, fields, prep, picture_path, mask=None, comp=None, comp_prep=None):
    """fields: form values (JSON-able); prep: picture preparation (strokes may be tuples)."""
    meta = {'version': VERSION, 'fields': fields, 'prep': _jsonable(prep),
            'picture_name': os.path.basename(picture_path), 'picture_path': picture_path}
    if comp is not None:
        meta['line'] = {'W': comp['W'], 'H': comp['H'], 'stipples': comp['stipples'],
                        'compute_settings': comp['compute_settings'],
                        'prep': _jsonable(comp_prep) if comp_prep is not None else None}
    tmp = path + '.part'
    try:
        _write_zip(tmp, meta, picture_path, mask, comp)
        os.replace(tmp, path)          # never leave a half-written project behind
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _write_zip(tmp, meta, picture_path, mask, comp):
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('project.json', json.dumps(meta, indent=1))
        z.write(picture_path, 'picture' + os.path.splitext(picture_path)[1].lower())
        if mask is not None:
            z.writestr('mask.npy', _npy(np.asarray(mask, np.float32)))
        if comp is not None:
            buf = io.BytesIO()
            arrays = {'path_px': comp['path_px']}
            for k in ('tone', 'jumps'):
                if comp.get(k) is not None:
                    arrays[k] = comp[k]
            np.savez_compressed(buf, **arrays)
            z.writestr('line.npz', buf.getvalue())


def load_project(path):
    """Returns {'fields', 'prep', 'picture_name', 'picture_path', 'picture' (bytes),
    'mask' (or None), 'comp' (or None), 'comp_prep' (or None)}."""
    with zipfile.ZipFile(path) as z:
        meta = json.loads(z.read('project.json'))
        if meta.get('version', 0) > VERSION:
            raise ValueError('This project was saved by a newer version of the tool.')
        names = z.namelist()
        pic = next((n for n in names if n.startswith('picture')), None)
        if pic is None:
            raise ValueError('This project file has no picture in it (damaged file?).')
        out = {'fields': meta['fields'], 'prep': _prep_back(meta['prep']),
               'picture_name': meta['picture_name'], 'picture_path': meta.get('picture_path', ''),
               'picture': z.read(pic), 'mask': None, 'comp': None, 'comp_prep': None}
        if 'mask.npy' in names:
            out['mask'] = np.load(io.BytesIO(z.read('mask.npy')))
        if 'line.npz' in names and 'line' in meta:
            arr = np.load(io.BytesIO(z.read('line.npz')))
            line = meta['line']
            comp = {'path_px': arr['path_px'], 'W': line['W'], 'H': line['H'],
                    'stipples': line['stipples'], 'compute_settings': line['compute_settings']}
            for k in ('tone', 'jumps'):
                if k in arr:
                    comp[k] = arr[k]
            out['comp'] = comp
            out['comp_prep'] = _prep_back(line['prep']) if line.get('prep') else None
    return out


def _npy(a):
    buf = io.BytesIO()
    np.save(buf, a)
    return buf.getvalue()


def _jsonable(prep):
    p = dict(prep)
    p['strokes'] = [[kind, rad, [list(pt) for pt in pts]] for kind, rad, pts in prep.get('strokes', [])]
    for k in ('crop', 'box'):
        if p.get(k) is not None:
            p[k] = list(p[k])
    return p


def _prep_back(p):
    """JSON lists back to the tuples the window uses."""
    p = dict(p)
    p['strokes'] = [(kind, rad, [tuple(pt) for pt in pts]) for kind, rad, pts in p.get('strokes', [])]
    for k in ('crop', 'box'):
        if p.get(k) is not None:
            p[k] = tuple(p[k])
    return p
