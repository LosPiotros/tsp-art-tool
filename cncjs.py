"""cncjs.py - the link to the plotter: CNCjs on the Pi and its G-code share.

Read-only on CNCjs: one GET of /api/controllers, which CNCjs answers from what it already knows
(the sender's progress and the $$ values it asked GRBL for when it connected). Nothing is ever
written to the serial port from here, so a running plot cannot be disturbed, and no port is
opened (opening one would reset the Uno).

The access token is made from the 'secret' in ~/.cncrc on the Pi, which the owner pastes in.
It travels in an Authorization header, never in the address. The connection details live in
their own file, not in the window's settings, so they never end up in presets, project files or
the gallery."""
import base64
import hashlib
import hmac
import json
import os
import shutil
import time
import urllib.error
import urllib.request

from PIL import Image

DEFAULT_URL = 'http://polargraph:8000'      # CNCjs over Tailscale (PROJECT_STATE.md)
DEFAULT_SHARE = r'\\polargraph\gcode'
CONFIG = os.path.join(os.path.expanduser('~'), '.tsp_gui_cncjs.json')
THUMBS = '.thumbs'                              # hidden: CNCjs's file list skips dot names


class PlotterError(Exception):
    """Something the owner can fix (address, secret, Pi switched off); the text says what."""


# ------------------------------------------------------------------ connection details
def load_config(path=None):
    path = path or CONFIG
    cfg = {'url': DEFAULT_URL, 'secret': '', 'share': DEFAULT_SHARE}
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        cfg.update({k: str(v) for k, v in data.items() if k in cfg})
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg, path=None):
    path = path or CONFIG
    tmp = path + '.part'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({k: cfg.get(k, '') for k in ('url', 'secret', 'share')}, f, indent=1)
    os.replace(tmp, path)


# ------------------------------------------------------------------ CNCjs web API
def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def make_token(secret, name='tsp-art', now=None, days=30):
    """JSON web token (HS256) as CNCjs expects, signed with the ~/.cncrc secret."""
    now = int(time.time() if now is None else now)
    head = _b64(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    body = _b64(json.dumps({'id': '', 'name': name, 'iat': now, 'exp': now + days * 86400},
                           separators=(',', ':')).encode())
    sig = hmac.new(secret.encode('utf-8'), f'{head}.{body}'.encode('ascii'), hashlib.sha256).digest()
    return f'{head}.{body}.{_b64(sig)}'


def controllers(url, secret, timeout=5.0, opener=None):
    """GET /api/controllers: one status dict per serial port CNCjs has open."""
    if not secret.strip():
        raise PlotterError('Paste the CNCjs secret first (the "secret" line in ~/.cncrc on the Pi).')
    req = urllib.request.Request(url.rstrip('/') + '/api/controllers',
                                 headers={'Authorization': 'Bearer ' + make_token(secret.strip())})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
            data = json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise PlotterError('CNCjs refused the secret. Copy it again from ~/.cncrc on the Pi.')
        raise PlotterError(f'CNCjs answered {e.code} {e.reason}.')
    except (urllib.error.URLError, OSError) as e:
        raise PlotterError(f'Cannot reach CNCjs at {url}: is the Pi on and Tailscale connected? ({e})')
    except ValueError:
        raise PlotterError(f'{url} did not answer like CNCjs.')
    if not isinstance(data, list):
        raise PlotterError(f'{url} did not answer like CNCjs.')
    return data


def first_port(statuses):
    """The status of the plotter's port, or None when CNCjs has no port open."""
    return next((s for s in statuses if isinstance(s, dict) and s.get('port')), None)


def progress(status):
    """What the plotter is doing: {'name', 'received', 'total', 'fraction', 'state',
    'elapsed_s', 'remaining_s'}; None when no G-code is loaded."""
    if not status:
        return None
    snd = status.get('sender') or {}
    total = int(snd.get('total') or 0)
    if not snd.get('name') or not total:
        return None
    received = int(snd.get('received') or 0)
    return {'name': str(snd['name']), 'received': received, 'total': total,
            'fraction': min(1.0, received / total),
            'state': str((status.get('workflow') or {}).get('state', '')),
            'machine': str((((status.get('controller') or {}).get('state') or {}).get('status') or {})
                           .get('activeState', '')),
            'elapsed_s': (snd.get('elapsedTime') or 0) / 1000,
            'remaining_s': (snd.get('remainingTime') or 0) / 1000}


def grbl_values(status):
    """GRBL's $$ values as CNCjs read them when it connected: {number: value}."""
    out = {}
    table = (((status or {}).get('controller') or {}).get('settings') or {}).get('settings') or {}
    for name, val in table.items():
        try:
            out[int(str(name).lstrip('$'))] = float(val)
        except ValueError:
            pass
    return out


# ------------------------------------------------------------------ the share
def send_to_share(gcode_path, share, thumb=None):
    """Copy the G-code into the plotter's watched folder. It appears there whole or not at all
    (hidden temporary name, then renamed). An existing file of that name is replaced. A
    thumbnail goes into the hidden .thumbs folder next to it. Returns the new path."""
    if not os.path.isdir(share):
        raise PlotterError(f'The plotter folder is not reachable: {share}')
    name = os.path.basename(gcode_path)
    dest = os.path.join(share, name)
    if os.path.normcase(os.path.abspath(dest)) != os.path.normcase(os.path.abspath(gcode_path)):
        tmp = os.path.join(share, '.' + name + '.part')
        try:
            shutil.copyfile(gcode_path, tmp)
            os.replace(tmp, dest)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
    if thumb is not None:
        try:
            folder = os.path.join(share, THUMBS)
            os.makedirs(folder, exist_ok=True)
            im = thumb if isinstance(thumb, Image.Image) else Image.open(thumb)
            im = im.convert('RGB')
            im.thumbnail((400, 400))
            im.save(os.path.join(folder, os.path.splitext(name)[0] + '.png'))
        except OSError:
            pass            # the drawing matters, the thumbnail does not
    return dest
