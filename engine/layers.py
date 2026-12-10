"""engine/layers.py - colour layers: one drawing and G-code file per pen.
Part of the TSP engine; tsp_core re-exports everything here, so use core.<name> from outside."""
import datetime
import os
from typing import Any, Optional

import numpy as np
from PIL import Image

from engine import colour
from engine.colour import Pen

from engine.defaults import DEFAULTS, noop
from engine.export import (
    compute, gcode_lines, output_dirs, place, render, render_true, write_svg, write_text_atomic,
)
from engine.types import (
    CancelToken, Computed, LogFn, Placed, Points, PrepSettings, ProgressFn, Quality, Settings,
)

MIN_LAYER_DOTS = 1000      # a pen layer never gets fewer dots than this



# =========================================================================== colour layers
def compute_layers(rgb: Image.Image, s: Settings, progress: ProgressFn = noop,
                   cancel: Optional[CancelToken] = None, quick: Quality = False, log: LogFn = noop,
                   detail_map: Optional[np.ndarray] = None, region_map: Optional[np.ndarray] = None
                   ) -> list[Computed]:
    """One computed line per pen of s['pens'] for a prepared colour picture. The dots are
    shared out by how much ink each pen's layer carries; nearly empty layers are left out.
    Returns [comp, ...], each with 'pen' (name, rgb) and 'layer_gray' (its grey picture)."""
    s = {**DEFAULTS, **s}
    pens = colour.parse_pens(s['pens'])
    if not pens:
        raise ValueError('No pens given for colour layers.')
    greys = colour.layer_images(rgb, pens)
    shares = colour.ink_shares(greys, float(s['gamma']))
    used = [i for i, sh in enumerate(shares) if sh >= colour.MIN_LAYER_SHARE]
    if not used:
        raise ValueError('The picture has no ink in any of these pen colours.')
    out = []
    for j, i in enumerate(used):
        n = max(MIN_LAYER_DOTS, int(round(int(s['stipples']) * shares[i] / sum(shares[k] for k in used))))
        a, b = j / len(used), (j + 1) / len(used)
        name = pens[i][0]
        comp = compute(greys[i], {**s, 'stipples': n},
                       progress=lambda f, t, a=a, b=b, name=name: progress(a + (b - a) * f, f'Pen {name}: {t}'),
                       cancel=cancel, quick=quick, log=log, detail_map=detail_map, region_map=region_map)
        comp['pen'], comp['layer_gray'] = pens[i], greys[i]
        out.append(comp)
    return out


def layer_name(base: str, i: int, pen_name: str) -> str:
    """File name of pen layer i (from 0): NAME_1-black, NAME_2-red, ..."""
    return f'{base}_{i + 1}-{pen_name}'


def mix_render(placed: list[Points], pens: list[Pen], pw: float, ph: float, pen_mm: float,
               px_per_mm: float = 10) -> Image.Image:
    """The placed layers ([P_paper, ...]) drawn in their pen colours, mixed like inks."""
    greys = [render_true(P, pw, ph, pen_mm, px_per_mm) for P in placed]
    return colour.mix(greys, pens)


def export_layers(comps: list[Computed], s: Settings, prep: Optional[PrepSettings] = None,
                  prepared: Optional[Image.Image] = None) -> dict[str, Any]:
    """Export every pen layer (its own .gcode, .svg, previews) plus, with s['save_preview'],
    NAME_colour.png, the layers mixed in their colours. Returns the first layer's result with 'layers' (every result),
    'colour_preview', the total line and time, and every layer's area errors; files has
    'gcode', 'gcode_2', ... in plotting order."""
    s = {**DEFAULTS, **s}
    base = s['name'].strip() or default_name(s, sum(c['stipples'] for c in comps))
    results = []
    for i, comp in enumerate(comps):
        r = export(comp, {**s, 'name': layer_name(base, i, comp['pen'][0])}, prep,
                   prepared if i == 0 else None)
        results.append(r)
    pw, ph = results[0]['paper']
    img = mix_render([r['P_paper'] for r in results], [c['pen'] for c in comps], pw, ph,
                     float(s['pen_mm']))
    out_dir, _ = output_dirs(s)
    files = {}
    for i, r in enumerate(results):
        if 'gcode' in r['files']:
            files['gcode' if i == 0 else f'gcode_{i + 1}'] = r['files']['gcode']
    if s['save_preview']:
        files['preview'] = os.path.join(out_dir, base + '_colour.png')
        img.save(files['preview'])
    info = dict(results[0]['info'])
    info['area_errors'] = [f'{c["pen"][0]}: {e}' for c, r in zip(comps, results)
                           for e in r['info']['area_errors']]
    info['line_length_m'] = round(sum(r['info']['line_length_m'] for r in results), 1)
    info['estimated_plot_min'] = sum(r['info']['estimated_plot_min'] for r in results)
    info['stipples'] = sum(c['stipples'] for c in comps)
    info['pens'] = ', '.join(c['pen'][0] for c in comps)
    return {**results[0], 'info': info, 'files': files, 'layers': results, 'colour_preview': img,
            'gcode_refused': any(r['gcode_refused'] for r in results)}


def quick_colour_image(rgb: Image.Image, s: Settings, cancel: Optional[CancelToken] = None,
                       level: Quality = True, detail_map: Optional[np.ndarray] = None,
                       px_per_mm: float = 4, region_map: Optional[np.ndarray] = None
                       ) -> tuple[Image.Image, int]:
    """Rough colour preview of the pen layers on their paper: (RGB image, dots used)."""
    comps = compute_layers(rgb, s, cancel=cancel, quick=level, detail_map=detail_map,
                           region_map=region_map)
    placed = [place(c, s) for c in comps]
    pw, ph = placed[0]['paper']
    greys = [render(pl['P_paper'], pw, ph, s['pen_mm'], px_per_mm,
                    tone_from=(s['stipples'] * 1.0, sum(c['stipples'] for c in comps)))
             for pl in placed]
    return colour.mix(greys, [c['pen'] for c in comps]), sum(c['stipples'] for c in comps)


def default_name(s: Settings, comp_stipples: int) -> str:
    """File name for a drawing: PHOTO_tsp30k_A4."""
    base = os.path.splitext(os.path.basename(s['image'] or 'drawing'))[0]
    return f'{base}_tsp{round(comp_stipples / 1000)}k_{s["paper"]}'


def _settings_text(s: Settings, comp: Computed, prep: Optional[PrepSettings], pl: Placed,
                   gcode_path: str, refused: bool) -> str:
    """The NAME_settings.txt that goes with a drawing: every setting, what shaped the line,
    the photo edits, the result facts and whether the G-code was written."""
    lines = [f'TSP art settings - {datetime.datetime.now():%Y-%m-%d %H:%M}', '', '[settings]']
    lines += [f'{k} = {s[k]}' for k in DEFAULTS]
    lines += ['', '[path computed with]'] + [f'{k} = {v}' for k, v in comp['compute_settings'].items()]
    if prep:
        lines += ['', '[image preparation]'] + [f'{k} = {v}' for k, v in prep.items() if k != 'strokes']
        lines.append(f'strokes = {len(prep.get("strokes", []))}')
    lines += ['', '[result]'] + [f'{k} = {v}' for k, v in pl['info'].items()]
    lines += ['', '[g-code]', f'{gcode_path} = ' + ('NOT WRITTEN (outside the drawing area)' if refused
                                                    else 'written')]
    return '\n'.join(lines) + '\n'


def export(comp: Computed, s: Settings, prep: Optional[PrepSettings] = None,
           prepared: Optional[Image.Image] = None) -> dict[str, Any]:
    """Write NAME.svg and, last, NAME.gcode; NAME_preview.png and NAME_prepared.png only with
    s['save_preview'], NAME_settings.txt only with s['save_settings']. Returns the result dict
    (its 'preview_image' is always there, written or not). When the line leaves the firmware drawing area the G-code is NOT written
    (result['gcode_refused'] is True and files has no 'gcode'), so nothing unsafe reaches
    the CNCjs folder."""
    s = {**DEFAULTS, **s}
    pl = place(comp, s)
    name = s['name'].strip() or default_name(s, comp['stipples'])
    out_dir, gc_dir = output_dirs(s)
    pw, ph = pl['paper']
    gcode_path = os.path.join(gc_dir, name + '.gcode')
    files = {'svg': os.path.join(out_dir, name + '.svg')}
    write_svg(files['svg'], pl['P_paper'], pw, ph, float(s['pen_mm']))
    preview = render(pl['P_paper'], pw, ph, float(s['pen_mm']))
    if s['save_preview']:
        files['preview'] = os.path.join(out_dir, name + '_preview.png')
        preview.save(files['preview'])
        if prepared is not None:
            files['prepared'] = os.path.join(out_dir, name + '_prepared.png')
            prepared.save(files['prepared'])
    refused = bool(pl['info']['area_errors'])
    if s['save_settings']:
        files['settings'] = os.path.join(out_dir, name + '_settings.txt')
        with open(files['settings'], 'w', encoding='utf-8') as f:
            f.write(_settings_text(s, comp, prep, pl, gcode_path, refused))
    if not refused:
        write_text_atomic(gcode_path, '\n'.join(gcode_lines(pl['P_work'], s, pl['feeds'])) + '\n')
        files = {'gcode': gcode_path, **files}
    return {**pl, 'files': files, 'preview_image': preview, 'gcode_refused': refused,
            'gcode_path': gcode_path}
