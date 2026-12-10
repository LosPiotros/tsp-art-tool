"""Plotter link (31 send to share, 32 follow the plot, 57 GRBL $$ check) against a fake CNCjs."""
import base64
import hashlib
import hmac
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PIL import Image

from engine import cncjs
STATUS = [{
    'port': '/dev/ttyACM0', 'baudrate': 115200,
    'controller': {'type': 'Grbl', 'settings': {'version': '0.9j', 'parameters': {}, 'settings': {
        '$28': '645.000', '$29': '174.400', '$100': '80.000', '$110': '1200.000', '$111': '1200.000',
        '$120': '100.000', '$11': '0.010', '$N0': ''}},
        'state': {'status': {'activeState': 'Run'}}},
    'sender': {'sp': 1, 'hold': False, 'name': 'kot.gcode', 'size': 9999, 'total': 4000,
               'sent': 1300, 'received': 1200, 'startTime': 1, 'finishTime': 0,
               'elapsedTime': 600000, 'remainingTime': 1400000},
    'workflow': {'state': 'running'}}]


@pytest.fixture
def fake_cncjs():
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get('Authorization', '')))
            token = self.headers.get('Authorization', '').removeprefix('Bearer ')
            head, body, sig = (token.split('.') + ['', '', ''])[:3]
            good = base64.urlsafe_b64encode(hmac.new(b's3cret', f'{head}.{body}'.encode(), hashlib.sha256)
                                            .digest()).rstrip(b'=').decode()
            if sig != good:
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b'Forbidden Access')
                return
            data = json.dumps(STATUS).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = HTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{srv.server_address[1]}', seen
    srv.shutdown()


def test_token_is_a_valid_hs256_jwt():
    tok = cncjs.make_token('s3cret', now=1000, days=1)
    head, body, sig = tok.split('.')
    pad = lambda s: s + '=' * (-len(s) % 4)
    assert json.loads(base64.urlsafe_b64decode(pad(head))) == {'alg': 'HS256', 'typ': 'JWT'}
    assert json.loads(base64.urlsafe_b64decode(pad(body)))['exp'] == 1000 + 86400
    want = hmac.new(b's3cret', f'{head}.{body}'.encode(), hashlib.sha256).digest()
    assert base64.urlsafe_b64decode(pad(sig)) == want


def test_reads_status_with_the_token_in_a_header(fake_cncjs):
    url, seen = fake_cncjs
    st = cncjs.first_port(cncjs.controllers(url, 's3cret'))
    path, auth = seen[-1]
    assert path == '/api/controllers' and auth.startswith('Bearer ')    # nothing secret in the address
    p = cncjs.progress(st)
    assert p['name'] == 'kot.gcode' and p['received'] == 1200 and p['fraction'] == 0.3
    assert p['state'] == 'running' and p['machine'] == 'Run' and p['remaining_s'] == 1400
    v = cncjs.grbl_values(st)
    assert v[28] == 645.0 and v[29] == 174.4 and v[120] == 100.0 and 'N0' not in v


def test_wrong_secret_and_no_pi_give_plain_messages(fake_cncjs):
    url, _ = fake_cncjs
    with pytest.raises(cncjs.PlotterError, match='refused the secret'):
        cncjs.controllers(url, 'wrong')
    with pytest.raises(cncjs.PlotterError, match='Paste the CNCjs secret'):
        cncjs.controllers(url, '  ')
    with pytest.raises(cncjs.PlotterError, match='Cannot reach CNCjs'):
        cncjs.controllers('http://127.0.0.1:9', 's3cret', timeout=2)


def test_progress_and_values_when_nothing_is_loaded():
    assert cncjs.progress(None) is None
    assert cncjs.progress({'sender': {'name': '', 'total': 0}}) is None
    assert cncjs.grbl_values({}) == {}


def test_send_to_share_is_whole_and_leaves_no_temp(tmp_path):
    src = tmp_path / 'out' / 'Zażółć.gcode'
    src.parent.mkdir()
    src.write_text('G21\nG90\nG1 X1 Y1\nM2\n', encoding='utf-8')
    share = tmp_path / 'share'
    share.mkdir()
    (share / 'Zażółć.gcode').write_text('old', encoding='utf-8')
    dest = cncjs.send_to_share(str(src), str(share), Image.new('RGB', (900, 600), 'white'))
    assert open(dest, encoding='utf-8').read() == src.read_text(encoding='utf-8')
    assert sorted(os.listdir(share)) == ['.thumbs', 'Zażółć.gcode']
    assert Image.open(share / '.thumbs' / 'Zażółć.png').size == (400, 267)
    assert cncjs.send_to_share(dest, str(share)) == dest            # already there: no copy onto itself
    with pytest.raises(cncjs.PlotterError, match='not reachable'):
        cncjs.send_to_share(str(src), str(tmp_path / 'nope'))


def test_connection_file_round_trip(tmp_path):
    assert cncjs.load_config()['url'] == cncjs.DEFAULT_URL
    cncjs.save_config({'url': 'http://x:8000', 'secret': 'abc', 'share': 'S:/g'})
    assert cncjs.load_config() == {'url': 'http://x:8000', 'secret': 'abc', 'share': 'S:/g'}
    assert cncjs.CONFIG.startswith(str(tmp_path))


@pytest.fixture
def app(tmp_path, monkeypatch):
    import tsp_gui
    monkeypatch.setattr(tsp_gui, 'CONFIG', str(tmp_path / 'config.json'))
    monkeypatch.setattr(tsp_gui, 'PRESETS', str(tmp_path / 'presets.json'))
    a = tsp_gui.App()
    a.withdraw()
    yield a
    a.destroy()


def test_gui_grbl_values_can_be_adopted(app, monkeypatch):
    import tsp_gui
    app.v['m28'].set('640')
    asked = []
    monkeypatch.setattr(tsp_gui.messagebox, 'askyesno', lambda t, m: asked.append(m) or True)
    app._grbl_arrived(STATUS[0])
    assert asked and '$28' in asked[0] and app.v['m28'].get() == '645'
    app._grbl_arrived(STATUS[0])
    assert 'match GRBL' in app.plot_lbl.cget('text')
    app._grbl_arrived(cncjs.PlotterError('Cannot reach CNCjs'))
    assert 'Cannot reach' in app.plot_lbl.cget('text')


def test_gui_secret_stays_out_of_the_settings(app):
    app.pl_vars['secret'].set('s3cret')
    app._save_plotter()
    assert 'secret' not in app.v and 's3cret' not in json.dumps({k: str(v.get()) for k, v in app.v.items()})
    assert cncjs.load_config()['secret'] == 's3cret'


def test_gui_follow_shows_the_plotters_line(app):
    app.follow_var.set(True)
    app._follow_arrived(STATUS[0])
    assert 'line 1,200 of 4,000 (30%)' in app.plot_lbl.cget('text')
    app.follow_var.set(False)
    app._follow_toggled()
    assert app._follow_after is None and app.plot_lbl.cget('text') == ''
