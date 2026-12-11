#!/usr/bin/env python3
"""
tsp_gui.py - TSP art for the polargraph: picture in, finished G-code out.

    python tsp_gui.py

Keep tsp_core.py in the same folder.
Needs: pip install numpy scipy pillow opencv-python   (tkinter comes with Python)
Optional: pip install rembg   (enables the automatic AI cut-out button)
"""
import io
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, ttk
from tkinter import messagebox as _messagebox
from tkinter import simpledialog as _simpledialog

from PIL import Image, ImageTk

from engine import borders
from engine import cncjs
from gui import gallery
from gui import translate
from gui import plot_sim
from engine import project_file
from gui import tips
import tsp_core as core
from gui import ui_prefs
from gui import win_drop
from gui.history import History, Ref, describe_change
from gui.translate import T
from engine.machine import GRBL_KEYS, MachineConfig, grbl_differences

HOME = os.path.expanduser('~')
CONFIG = os.path.join(HOME, '.tsp_gui_settings.json')
PRESETS = os.path.join(HOME, '.tsp_gui_presets.json')
GALLERY = gallery.DEFAULT_DIR
# variants run side by side; each one already spreads its nearest-dot search over every core
VARIANT_THREADS = max(2, min(6, (os.cpu_count() or 2) - 1))
LEFT_MIN, LEFT_MAX = 410, 560    # settings panel width in px
FOLLOW_MS = 3000             # how often 'Follow the plotter' asks CNCjs
TITLE = 'TSP art for the polargraph'
# settings shown in a drop-down by a readable label but stored as a short key
BASE_LABELLED = {'start_at': core.ENDPOINTS, 'end_at': core.ENDPOINTS, 'line_style': core.LINE_STYLE_LABELS,
            'line_style2': core.LINE_STYLE2_LABELS,
            'smooth': core.SMOOTH_LABELS, 'tone_model': core.TONE_LABELS, 'border': borders.LABELS,
            'signature_font': {'Handwriting': 'script', 'Plain': 'plain'},
            'signature_at': {'Bottom right': 'right', 'Bottom left': 'left'}}
LABELLED = dict(BASE_LABELLED)   # the labels in the window's language (set when the window opens)
# dialogs with their title and message in the window's language
messagebox = translate.Dialogs(_messagebox)
simpledialog = translate.Dialogs(_simpledialog)
TONE_KEYS = ('soft', 'brightness', 'contrast', 'sharpen', 'black', 'white')  # picture tone sliders
# settings that move the line on the board: a result needs Re-export after a change
PLACEMENT_KEYS = ('paper', 'orientation', 'custom_w', 'custom_h', 'margin', 'paper_center_x',
                  'paper_top_y', 'm28', 'm29', 'border', 'border_gap', 'signature', 'signature_size',
                  'signature_font', 'signature_at')
PRESET_KEYS = [k for k in core.DEFAULTS if k not in ('image', 'name')]
BUILTIN_PRESETS = {
    'A4 - 0.1 mm pen': {},
    'A3 - 0.1 mm pen': {'paper': 'A3', 'stipples': 60000},
    'A5 - quick test': {'paper': 'A5', 'stipples': 15000, 'generations': 30},
}
FONT = ('Segoe UI', 9)
BOLD = ('Segoe UI', 9, 'bold')
ERR_COLOUR, WARN_COLOUR, OK_COLOUR = '#b00020', '#a15c00', '#1b6e20'
POLL_MS = 100            # how often the window reads messages from the worker threads
QUICK_DELAY_MS = 700     # quiet time after a change before the quick preview starts
DRAFT_DELAY_MS = 80      # the draft preview (about 0.1 s of work) follows changes this fast
UNDO_DELAY_MS = 600      # quiet time after a change before it becomes one undo step
BAR_MAX = 1000           # progress bar steps
MIN_BOX = 0.02           # crop / subject boxes smaller than this (fraction) are clicks
STROKE_COLOURS = {'keep': '#1b9e3a', 'remove': '#d0021b', 'more': '#0057b7', 'less': '#f5a623',
                  'none': '#555555', core.REGION_KIND: '#00897b'}
BOARD_LINE_POINTS = 4000  # the board view draws at most about this many points of the line
SHORTCUTS = (('Ctrl+O', 'Open picture'), ('Ctrl+Shift+O', 'Open project'), ('Ctrl+S', 'Save project'),
             ('Ctrl+G or F5', 'Generate'), ('Ctrl+E', 'Re-export'), ('Esc', 'Cancel the running job'),
             ('Ctrl+T', 'Auto-tune tone'), ('Ctrl+1 ... Ctrl+8', 'Show view 1 ... 8'),
             ('Ctrl+Z / Ctrl+Y', 'Undo / Redo'))
SHORTCUTS += (('Mouse wheel on a view', 'Zoom (dots, quick preview, result)'),
              ('Drag / double-click', 'Move the zoomed view / fit it again'))
# the two looks (idea 6, 10): both are the clam theme, in these colours
LIGHT = {'bg': '#f4f5f7', 'panel': '#e6e8ec', 'field': '#ffffff', 'fg': '#1d1f23', 'muted': '#6b7078',
         'accent': '#1e6fd9', 'accent_hover': '#2f7fe6', 'accent_down': '#1559b3', 'accent_fg': '#ffffff',
         'heading': '#1a5bb5', 'select': '#cfe0fa', 'border': '#c8ccd3', 'hover': '#e3e8f0',
         'canvas': '#e3e5e9', 'board': '#f4f1ea', 'info': '#fbfbfc',
         'ok': '#1b6e20', 'warn': '#a15c00', 'err': '#b00020',
         'ok_bg': '#e6f4ea', 'warn_bg': '#fff3e0', 'err_bg': '#fde7ea'}
DARK = {'bg': '#2b2d31', 'panel': '#1f2023', 'field': '#383a40', 'fg': '#e6e6e6', 'muted': '#a0a4ab',
        'accent': '#3d7fd9', 'accent_hover': '#4b8de6', 'accent_down': '#2f68b5', 'accent_fg': '#ffffff',
        'heading': '#7ab7ff', 'select': '#3d6fb4', 'border': '#4a4d55', 'hover': '#44474e',
        'canvas': '#3a3c42', 'board': '#4a473f', 'info': '#1f2023',
        'ok': '#7fd18b', 'warn': '#f0b45c', 'err': '#ff7b86',
        'ok_bg': '#1e3a24', 'warn_bg': '#3d3020', 'err_bg': '#43222a'}
STEPS = (('picture', '1  Picture'), ('drawing', '2  Drawing'), ('paper', '3  Paper'),
         ('generate', '4  Generate'), ('send', '5  Send'))
# mouse tools: value, palette symbol, swatch colour (None = plain), name (idea 3)
TOOLS = (('crop', '✂', None, 'Crop - drag a rectangle'),
         ('box', '▣', None, 'Subject - drag a box around it'),
         ('keep', '+', STROKE_COLOURS['keep'], 'Keep brush - paint what must stay'),
         ('remove', '−', STROKE_COLOURS['remove'], 'Remove brush - paint background'),
         ('more', '▲', STROKE_COLOURS['more'], 'More detail brush - more dots here'),
         ('less', '▼', STROKE_COLOURS['less'], 'Less detail brush - fewer dots here'),
         ('none', '○', STROKE_COLOURS['none'], 'No detail brush - leave this white'),
         (core.REGION_KIND, '2', STROKE_COLOURS[core.REGION_KIND], 'Second style brush - paint where it goes'))
CARDS = (('time', 'Plot time'), ('line', 'Line'), ('jumps', 'Long jumps'), ('board', 'Board'))
ZOOM_STEP, ZOOM_MAX = 1.5, 16.0
START_RECENT = 6          # recent files on the start screen

try:  # sharp text on Windows high-DPI screens
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass


# The window is split over these modules (one mixin class each); they read this module's
# names through G at call time.
from gui.tabs import TabsMixin  # noqa: E402
from gui.picture import PictureMixin  # noqa: E402
from gui.render import DrawingMixin  # noqa: E402
from gui.library import LibraryMixin  # noqa: E402
from gui.look import LookMixin  # noqa: E402
from gui.style_picker import StylePickerMixin  # noqa: E402
for _mixin in (TabsMixin, PictureMixin, DrawingMixin, LibraryMixin, LookMixin, StylePickerMixin):
    sys.modules[_mixin.__module__].G = sys.modules[__name__]


def nice_time(sec):
    return f'{sec:.0f} s' if sec < 60 else f'{sec / 60:.1f} min'


def to_label(setting, key):
    """Stored key -> label shown in the drop-down (unknown keys fall back to the default)."""
    labels = {v: k for k, v in LABELLED[setting].items()}
    return labels.get(key, labels[core.DEFAULTS[setting]])


def from_label(setting, label):
    """Drop-down label -> stored key."""
    return LABELLED[setting].get(label, core.DEFAULTS[setting])


def canvas_size(canvas):
    """Width and height of a canvas, at least 50 px each (also before it is shown)."""
    return max(canvas.winfo_width(), 50), max(canvas.winfo_height(), 50)


def fit_size(w, h, max_w, max_h):
    """Scale factor that fits w x h inside max_w x max_h, and the fitted size (at least 1 px)."""
    k = min(max_w / w, max_h / h)
    return k, max(1, int(w * k)), max(1, int(h * k))


def with_one_speed(values):
    """Settings saved before speed by area existed have a feed but no feed_dark: give them
    feed_dark = feed, so speed by area stays off for them."""
    if 'feed' in values and 'feed_dark' not in values:
        values = {**values, 'feed_dark': values['feed']}
    return values


def read_json(path):
    """A JSON file written by this tool. New files are UTF-8; files written before
    2026-12-05 used the Windows code page, so fall back to that."""
    with open(path, 'rb') as f:
        raw = f.read()
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        text = raw.decode('cp1252', errors='replace')
    return json.loads(text)


def write_json(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


CONFIG_PROBLEM = ''     # why the remembered settings could not be read ('' = fine)


def saved_settings():
    """DEFAULTS, updated with the settings remembered by the last Generate. A damaged file
    gives the defaults and sets CONFIG_PROBLEM, so the window can say so (the G-code folder
    may then not be the plotter share)."""
    global CONFIG_PROBLEM
    s = dict(core.DEFAULTS)
    try:
        s.update({k: v for k, v in with_one_speed(read_json(CONFIG)).items() if k in core.DEFAULTS})
    except FileNotFoundError:
        pass
    except Exception as e:
        CONFIG_PROBLEM = (f'Could not read the remembered settings ({e}), so the defaults are '
                          'used. Check the folders in the Output tab.')
    return s


def save_settings(s):
    """Remember the settings for the next start. Returns '' or why it failed."""
    try:
        write_json(CONFIG, s)
        return ''
    except Exception as e:
        return f'Settings not remembered for next time: {e}'


def read_user_presets():
    """The presets the user saved ({} when there is no file yet). Raises ValueError when the
    file exists but cannot be read, so it is never overwritten by mistake."""
    try:
        user = read_json(PRESETS)
    except FileNotFoundError:
        return {}
    except Exception as e:
        raise ValueError(f'Your presets file could not be read ({e}). It was left as it is: '
                         f'{PRESETS}') from e
    if not isinstance(user, dict):
        raise ValueError(f'Your presets file is not a list of presets. It was left as it is: {PRESETS}')
    return user


def write_user_presets(user):
    write_json(PRESETS, user)


BA_PX_PER_MM = 3        # before / after images: paper mm -> px (A4 = 630 x 891)


def before_after(r, s, gray):
    """(picture, drawing at real pen width) on the paper, same size, for the Before / after view."""
    pw, ph = r['paper']
    return (core.picture_on_paper(gray, s, BA_PX_PER_MM),
            core.render_true(r['P_paper'], pw, ph, float(s['pen_mm']), BA_PX_PER_MM))


def before_after_colour(r, s, rgb):
    """Before / after for colour layers: the colour picture and the pens' inks mixed."""
    pw, ph = r['paper']
    before = Image.merge('RGB', [core.picture_on_paper(ch, s, BA_PX_PER_MM) for ch in rgb.split()])
    after = core.mix_render([lr['P_paper'] for lr in r['layers']], [c['pen'] for c in r['comps']],
                            pw, ph, float(s['pen_mm']), BA_PX_PER_MM)
    return before, after


def result_report(r, s, changed=()):
    """Text for the info box after Generate or Re-export, as (text, tag) parts."""
    info = r['info']
    parts = []
    if info['area_errors']:
        parts.append(('NOT SAFE TO PLOT as placed, so no G-code was written:\n', 'err'))
        parts += [(' - ' + e + '\n', 'err') for e in info['area_errors']]
        parts.append(('Move or shrink the paper (Paper & board tab), then press Re-export.\n', 'err'))
        if r.get('gcode_path') and os.path.isfile(r['gcode_path']):
            parts.append((T('Note: {path} is from an earlier export, not this one.').format(
                path=r['gcode_path']) + '\n', 'err'))
    else:
        parts.append(('Inside the firmware drawing area.\n', 'ok'))
    parts += [(' - ' + w + '\n', 'warn') for w in info['area_warnings']]
    if changed:
        parts.append((T('Note: {names} changed since the line was computed - press Generate to apply '
                        'those.').format(names=', '.join(changed)) + '\n', 'warn'))
    detail = 'detail' if s['line_style'] in core.PATTERN_STYLES else 'dots'
    parts.append((T('{n} {what}, drawing {size} mm on {paper}. Line {m} m, longest jump {j} mm, {k} long jumps '
                    '({km} m, red in the Result view). Starts at {a}, ends at {b}.').format(
                        n=f'{info["stipples"]:,}', what=T(detail), size=info['drawing_size_mm'],
                        paper=info['paper_mm'], m=info['line_length_m'], j=info['longest_jump_mm'],
                        k=info['long_jumps'], km=info['long_jumps_m'], a=info['start_point'],
                        b=info['end_point']) + '\n'
                  + T('Estimated plot time: about {t} min at F{f} (real plots usually take somewhat '
                      'longer).').format(t=info['estimated_plot_min'], f=f'{s["feed"]:.0f}') + '\n', None))
    if info.get('pens'):
        parts.append((T('Colour layers, one G-code file per pen, in this order: {pens}. Plot them one after '
                        'the other without moving the paper; change the pen at the pause at the start of each '
                        'file. Times and line are for all pens.').format(pens=info['pens']) + '\n', 'warn'))
    parts += [(f'  {p}\n', None) for p in r['files'].values()]
    return parts


def window_geometry(saved, screen_w, screen_h, default='1360x900'):
    """The remembered window size and place, when it is sane and still on this screen."""
    import re
    m = re.fullmatch(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', saved or '')
    if not m:
        return default
    w, h, x, y = map(int, m.groups())
    if w < 600 or h < 400 or x < -50 or y < -50 or x > screen_w - 150 or y > screen_h - 150:
        return default
    return f'{min(w, screen_w)}x{min(h, screen_h)}+{x}+{y}'


def setting_var(key, value):
    """tkinter variable for one setting (drop-down settings hold their label)."""
    if isinstance(core.DEFAULTS[key], bool):
        return tk.BooleanVar(value=bool(value))
    if key in LABELLED:
        return tk.StringVar(value=to_label(key, value))
    return tk.StringVar(value=str(value))


class App(TabsMixin, PictureMixin, DrawingMixin, LibraryMixin, LookMixin, StylePickerMixin, tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self.ui = ui_prefs.load()        # recent files, theme, language, window size, folds
        translate.set_language(self.ui.get('language', 'en'))          # Polish interface (idea 13)
        global LABELLED
        LABELLED = {k: translate.labelled(table) for k, table in BASE_LABELLED.items()}
        self.title(TITLE)
        self.geometry(window_geometry(self.ui.get('geometry', ''), self.winfo_screenwidth(),
                                      self.winfo_screenheight()))
        self.minsize(1100, 720)
        if self.ui.get('zoomed'):
            self.after_idle(lambda: self.state('zoomed'))
        self.protocol('WM_DELETE_WINDOW', self._close)
        self.pal = DARK if self.ui.get('theme') == 'dark' else LIGHT
        self._style(self.pal)            # before building: the sizes depend on the paddings
        self.q = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self.t_start = time.time()
        self.comp = None             # last computed line (kept for re-export)
        self.comp_prep = None
        self.result = None
        self.result_settings = {}
        self.photo_raw = None
        self.photo_full = None       # turned picture, up to 3000 px (used by Generate)
        self.photo_small = None      # turned picture, up to 1000 px (editor and previews)
        self.mask = None             # cut-out mask, 0..1
        self.prep = dict(core.PREP_DEFAULTS, strokes=[])
        self.prepared_small = None
        self.pic_gen = 0             # bumps whenever the picture or its orientation changes
        self.quick = None
        self.quick_job = 0
        self.ba_split = 0.5          # before / after divider, 0..1 from the left
        self._ba_box = None
        self.preview_after = {}      # 'draft' / 'quick' -> pending after() id
        self.preview_stop = {}       # 'draft' / 'quick' -> threading.Event of the running one
        self.quick_shown = (0, '')   # (change number, 'draft' or 'quick') on screen
        self._imgs = {}
        self._drag = None
        self._disp = None
        self._undo_after = None

        self.v = {k: setting_var(k, val) for k, val in saved_settings().items()}
        self.pv = {'cutout': tk.BooleanVar(value=False), 'soft': tk.DoubleVar(value=0),
                   'face_detail': tk.BooleanVar(value=False)}
        for k in TONE_KEYS:
            self.pv[k] = tk.DoubleVar(value=core.PREP_DEFAULTS[k])
        self.detail_small = None     # detail map for the previews (core.prepare_detail)
        self.region_small = None     # second-style area for the previews (core.prepare_region)
        self.prepared_rgb_small = None   # colour version for the colour-layer preview
        self.comp_layers = None      # computed pen layers of the last colour drawing (re-export)
        self.faces_gen = -1          # pic_gen the face boxes in self.prep were found for
        self.tool = tk.StringVar(value='crop')
        self.brush = tk.DoubleVar(value=3.0)

        self._safe_state = ('ok', '')    # for the Board card: ok / warn / err
        self._link = T('CNCjs: not checked yet')
        self._sent_ok = False
        self._ticks = 0
        self._build()
        self._update_paper_state()
        self._refresh_presets()
        self.history = History(self._state())
        for var in list(self.v.values()) + list(self.pv.values()):
            var.trace_add('write', lambda *_: self._checkpoint())
        for seq in ('<Control-z>', '<Control-Z>'):
            self.bind_all(seq, lambda e: self._undo())
        for seq in ('<Control-y>', '<Control-Y>', '<Control-Shift-Z>', '<Control-Shift-z>'):
            self.bind_all(seq, lambda e: self._redo())
        self._bind_keys()
        translate.translate_tree(self)
        for w in (self.status, self.safe_lbl, self.plot_lbl, self.suggest_lbl, self.eta, self.var_lbl,
                  self.tool_lbl, self.sim.play_btn, self.sim.label):
            translate.translating(w)
        var_keys = {str(var): k for k, var in list(self.v.items()) + list(self.pv.items())}
        tips.attach_all(self, var_keys, translate=T, tool_var=self.tool)
        self._apply_theme(self.ui.get('theme') == 'dark')
        self._restore_folds()
        self._palette_refresh()
        sash = int(self.ui.get('sash') or 0)
        if sash:
            self.after_idle(lambda: self.body.sashpos(0, min(max(sash, 300), 900)))
        self.after(POLL_MS, self._poll)
        # files dropped from Explorer: handled on the next poll, not inside the Windows hook
        self.after(200, lambda: win_drop.enable(self, lambda paths: self.q.put(('call', (self._dropped, paths)))))
        self.after_idle(self._draw_board)            # also sets the safe-to-plot label
        if CONFIG_PROBLEM:
            self.status.configure(text=CONFIG_PROBLEM)
        last = self.v['image'].get()
        if last and os.path.isfile(last):
            self.after(300, lambda: self._open_picture(last))

    def title(self, string=None):
        """The window title, in the window's language."""
        return super().title(string if string is None else T(TITLE) + string[len(TITLE):]
                             if string.startswith(TITLE) else T(string))

    # ================================================================== layout
    def _build(self):
        top = ttk.Frame(self, padding=(10, 6, 10, 4))
        top.pack(fill='x')
        self.undo_btn = ttk.Button(top, text='↶ Undo', width=8, command=self._undo, state='disabled')
        self.undo_btn.pack(side='left')
        self.redo_btn = ttk.Button(top, text='↷ Redo', width=8, command=self._redo, state='disabled')
        self.redo_btn.pack(side='left', padx=(4, 0))
        self.pic_label = ttk.Label(top, text='No picture yet', style='Hint.TLabel')
        self.pic_label.pack(side='left', padx=12)
        self.dark_var = tk.BooleanVar(value=self.ui.get('theme') == 'dark')
        ttk.Checkbutton(top, text='Dark mode', variable=self.dark_var,
                        command=lambda: self._apply_theme(self.dark_var.get(), save=True)).pack(
            side='right', padx=(12, 0))
        self.preset_mb = ttk.Menubutton(top, text='⋯', width=2)
        self.preset_menu = tk.Menu(self.preset_mb, tearoff=False)
        self.preset_menu.add_command(label='Save as preset...', command=self._preset_save)
        self.preset_menu.add_command(label='Delete this preset', command=self._preset_delete)
        self.preset_mb.configure(menu=self.preset_menu)
        self.preset_mb.pack(side='right', padx=(4, 0))
        self.preset_cb = ttk.Combobox(top, width=24, state='readonly')
        self.preset_cb.pack(side='right')
        self.preset_cb.bind('<<ComboboxSelected>>', lambda e: self._preset_load())
        ttk.Label(top, text='Preset').pack(side='right', padx=6)

        self.step_bar = tk.Frame(self, padx=10, pady=4)       # 1 Picture > 2 Drawing > ... (idea 2)
        self.step_bar.pack(fill='x')
        self.step_items = {}
        for i, (key, text) in enumerate(STEPS):
            if i:
                tk.Label(self.step_bar, text='›', font=('Segoe UI', 11)).pack(side='left', padx=2)
            lab = tk.Label(self.step_bar, text=text, font=FONT, padx=10, pady=2, cursor='hand2')
            lab.pack(side='left')
            lab.bind('<Button-1>', lambda e, k=key: self._step_go(k))
            self.step_items[key] = lab
        self._steps_last = None
        self._seen_tabs = set()

        self.status_bar = ttk.Frame(self, style='Status.TFrame', padding=(10, 3))   # idea 8
        self.status_bar.pack(side='bottom', fill='x')
        self.sb_left = ttk.Label(self.status_bar, style='Status.TLabel')
        self.sb_left.pack(side='left')
        self.sb_link = ttk.Label(self.status_bar, style='Status.TLabel', text='CNCjs: not checked yet')
        self.sb_link.pack(side='right')
        self.sb_mid = ttk.Label(self.status_bar, style='Status.TLabel')
        self.sb_mid.pack(side='right', padx=16)
        self._status_last = None

        self.body = ttk.PanedWindow(self, orient='horizontal')    # drag the divider (idea 11)
        self.body.pack(fill='both', expand=True, padx=6, pady=(2, 4))
        left = ttk.Frame(self.body, padding=(4, 0, 8, 4), width=LEFT_MIN)
        left.pack_propagate(False)
        right = ttk.Frame(self.body, padding=(6, 0, 4, 4))
        self.body.add(left, weight=0)
        self.body.add(right, weight=1)
        self.left = left

        self.tabs = tabs = ttk.Notebook(left)
        tabs.pack(fill='both', expand=True)
        self._forms = []                 # (inner frame, its scroll canvas) of the settings tabs
        self.tab_frames = {}
        self._tab_picture(tabs)
        self._tab_drawing(tabs)
        self._tab_board(tabs)
        self._tab_output(tabs)
        self._tab_history(tabs)
        self._tab_gallery(tabs)
        tabs.bind('<<NotebookTabChanged>>', lambda e: self._seen_tabs.add(tabs.select()), add='+')
        translate.translate_tree(left)        # (Polish texts are longer: translate before measuring)
        # the panel is as wide as the widest settings tab needs (fonts and Windows scaling differ)
        self.update_idletasks()
        outers = {str(f.outer) for f, _ in self._forms}
        need = max([f.winfo_reqwidth() + 18 for f, _ in self._forms]
                   + [tabs.nametowidget(t).winfo_reqwidth() for t in tabs.tabs() if str(t) not in outers]) + 24
        self.left_width = max(LEFT_MIN, min(LEFT_MAX, need))
        left.configure(width=self.left_width)

        run = ttk.Frame(left)
        run.pack(fill='x', pady=(8, 0))
        self.go_btn = ttk.Button(run, text='Generate   (F5)', command=self._start, style='Accent.TButton')
        self.go_btn.pack(side='left', fill='x', expand=True)
        self.stop_btn = ttk.Button(run, text='Cancel', command=self.cancel.set, state='disabled')
        self.stop_btn.pack(side='left', padx=(6, 0), fill='y')
        self.reexp_btn = ttk.Button(left, text='Re-export with the current paper / placement / machine',
                                    command=self._reexport, state='disabled')
        self.reexp_btn.pack(fill='x', pady=(4, 0))
        self.safe_lbl = ttk.Label(left, text='', font=BOLD, wraplength=390)
        self.safe_lbl.pack(fill='x', pady=(6, 0))
        self.bar = ttk.Progressbar(left, maximum=BAR_MAX)
        self.bar.pack(fill='x', pady=(6, 2))
        self.status = ttk.Label(left, text='Open a picture to start', wraplength=390)
        self.status.pack(fill='x')
        self.eta = ttk.Label(left, text='', style='Hint.TLabel')
        self.eta.pack(fill='x')

        self.views = ttk.Notebook(right)
        self.views.pack(fill='both', expand=True)
        self.cv_pic = tk.Canvas(self.views, highlightthickness=0, cursor='crosshair')
        self.cv_dots = tk.Canvas(self.views, highlightthickness=0)
        self.cv_quick = tk.Canvas(self.views, highlightthickness=0)
        self.cv_result = tk.Canvas(self.views, highlightthickness=0)
        self.cv_board = tk.Canvas(self.views, highlightthickness=0)
        self.cv_ba = tk.Canvas(self.views, highlightthickness=0, cursor='sb_h_double_arrow')
        self.sim = plot_sim.PlotSimulator(self.views)
        self.var_box = self._variants_view(self.views)
        # (tab, full name for the View menu, widget)
        self.view_names = (('Picture', 'Picture', self.cv_pic), ('Dots', 'What the dots see', self.cv_dots),
                           ('Preview', 'Quick preview', self.cv_quick), ('Variants', 'Variants', self.var_box),
                           ('Result', 'Result', self.cv_result), ('Before/after', 'Before / after', self.cv_ba),
                           ('Board', 'Board placement', self.cv_board),
                           ('Simulator', 'Plot simulator', self.sim))
        for t, _, c in self.view_names:
            self.views.add(c, text=t)
        self.cv_ba.bind('<Configure>', lambda e: self._draw_ba())
        for seq in ('<ButtonPress-1>', '<B1-Motion>'):
            self.cv_ba.bind(seq, self._ba_drag)
        self.cv_pic.bind('<Configure>', lambda e: self._draw_picture())
        self.cv_dots.bind('<Configure>', lambda e: self._draw_dots())
        self.cv_quick.bind('<Configure>', lambda e: self._draw_quick())
        self.cv_result.bind('<Configure>', lambda e: self._draw_result())
        self.cv_board.bind('<Configure>', lambda e: self._draw_board())
        self.cv_pic.bind('<ButtonPress-1>', self._mouse_down)
        self.cv_pic.bind('<B1-Motion>', self._mouse_move)
        self.cv_pic.bind('<ButtonRelease-1>', self._mouse_up)
        self._zoom, self._shown, self._view, self._pan = {}, {}, {}, None
        for c in self._zoomable():                                   # zoom and pan (idea 9)
            c.bind('<MouseWheel>', lambda e, c=c: self._wheel_zoom(c, e))
            c.bind('<ButtonPress-1>', lambda e, c=c: self._pan_start(c, e))
            c.bind('<B1-Motion>', lambda e, c=c: self._pan_move(c, e))
            c.bind('<Double-Button-1>', lambda e, c=c: self._zoom_fit(c))
        self._start_screen()

        below = ttk.Frame(right)
        below.pack(fill='x', pady=(6, 0))
        self.cards = {}                                              # result cards (idea 7)
        self.card_row = tk.Frame(below)
        self.card_row.pack(side='left', fill='x', expand=True)
        for key, title in CARDS:
            box = tk.Frame(self.card_row, highlightthickness=1, padx=10, pady=4)
            box.pack(side='left', padx=(0, 6), fill='y')
            t = tk.Label(box, text=title, font=FONT, anchor='w')
            t.pack(anchor='w')
            v = tk.Label(box, text='—', font=('Segoe UI', 11, 'bold'), anchor='w')
            v.pack(anchor='w')
            self.cards[key] = (box, t, v)
        zf = ttk.Frame(below)
        zf.pack(side='right')
        ttk.Label(zf, text='Zoom', style='Hint.TLabel').pack(side='left', padx=(0, 4))
        ttk.Button(zf, text='−', width=3, command=lambda: self._zoom_by(1 / ZOOM_STEP)).pack(side='left')
        ttk.Button(zf, text='+', width=3, command=lambda: self._zoom_by(ZOOM_STEP)).pack(side='left', padx=2)
        ttk.Button(zf, text='Fit', command=lambda: self._zoom_fit(None)).pack(side='left')

        self.info = tk.Text(right, height=5, wrap='word', relief='flat', font=FONT, padx=8, pady=6,
                            highlightthickness=0)
        self.info.pack(fill='x', pady=(6, 0))
        self._info([('1. Open a picture.  2. Crop it and cut out the background (Picture tab).  '
                     '3. Adjust the Drawing settings while watching the Dots view and the '
                     'Preview.  4. Choose paper and placement.  5. Generate.\n', None)])
        self._menus()

        # live updates
        for k in ('gamma', 'white_cutoff', 'detail', 'max_dark', 'tone_model'):  # dots view + preview
            self.v[k].trace_add('write', lambda *_: self._drawing_changed())
        for k in ('stipples', 'start_at', 'end_at', 'line_style', 'line_style2', 'pen_mm', 'smooth',
                  'skip_white'):                                         # quick preview
            self.v[k].trace_add('write', lambda *_: self._schedule_quick())
        for k in PLACEMENT_KEYS + ('area_y_max',):                      # board + quick preview
            self.v[k].trace_add('write', lambda *_: self.after_idle(self._paper_changed))
        self.v['pens'].trace_add('write', lambda *_: self._prep_changed())   # colour preview
        for var in self.pv.values():                                     # cut-out and tone
            var.trace_add('write', lambda *_: self._prep_changed())

    def _menus(self):
        """Menu bar (idea 1): everything the old row of buttons did, plus the views."""
        mb = tk.Menu(self, tearoff=False)
        fm = tk.Menu(mb, tearoff=False)
        fm.add_command(label='Open picture...', accelerator='Ctrl+O', command=self._browse_image)
        fm.add_command(label='Blank page', command=self._blank_page)
        fm.add_separator()
        fm.add_command(label='Open project...', accelerator='Ctrl+Shift+O', command=self._open_project)
        fm.add_command(label='Save project...', accelerator='Ctrl+S', command=self._save_project)
        self.recent_menu = tk.Menu(fm, tearoff=False, postcommand=self._fill_recent)
        fm.add_cascade(label='Recent', menu=self.recent_menu)
        fm.add_separator()
        fm.add_command(label='Send to plotter...', command=self._send_to_plotter)
        fm.add_separator()
        fm.add_command(label='Exit', command=self._close)
        em = tk.Menu(mb, tearoff=False)
        em.add_command(label='Undo', accelerator='Ctrl+Z', command=self._undo)
        em.add_command(label='Redo', accelerator='Ctrl+Y', command=self._redo)
        em.add_separator()
        em.add_command(label='Auto-crop', command=self._auto_crop)
        em.add_command(label='Auto-tune tone', accelerator='Ctrl+T', command=self._auto_tune)
        em.add_command(label='Suggest dots for this paper and pen', command=self._suggest)
        em.add_separator()
        em.add_command(label='Save as preset...', command=self._preset_save)
        em.add_command(label='Delete this preset', command=self._preset_delete)
        dm = tk.Menu(mb, tearoff=False)
        dm.add_command(label='Generate', accelerator='F5', command=self._start)
        dm.add_command(label='Re-export', accelerator='Ctrl+E', command=self._reexport)
        dm.add_command(label='Cancel', accelerator='Esc', command=self.cancel.set)
        dm.add_separator()
        dm.add_command(label='Make variants', command=self._make_variants)
        vm = tk.Menu(mb, tearoff=False)
        for i, (_, t, c) in enumerate(self.view_names):
            vm.add_command(label=t, accelerator=f'Ctrl+{i + 1}', command=lambda c=c: self.views.select(c))
        vm.add_separator()
        vm.add_command(label='Zoom in', command=lambda: self._zoom_by(ZOOM_STEP))
        vm.add_command(label='Zoom out', command=lambda: self._zoom_by(1 / ZOOM_STEP))
        vm.add_command(label='Fit', command=lambda: self._zoom_fit(None))
        vm.add_separator()
        vm.add_checkbutton(label='Dark mode', variable=self.dark_var,
                           command=lambda: self._apply_theme(self.dark_var.get(), save=True))
        vm.add_command(label='Reset the panel width', command=self._reset_layout)
        lm = tk.Menu(vm, tearoff=False)
        self.lang_var = tk.StringVar(value=translate.LANG)
        for code, name in translate.LANGUAGES.items():
            lm.add_radiobutton(label=name, value=code, variable=self.lang_var,
                               command=lambda: self._set_language(self.lang_var.get()))
        vm.add_cascade(label='Language', menu=lm)
        hm = tk.Menu(mb, tearoff=False)
        hm.add_command(label='Getting started', command=self._show_steps_help)
        hm.add_command(label='Keyboard shortcuts', command=self._show_keys)
        for label, menu in (('File', fm), ('Edit', em), ('Drawing', dm), ('View', vm), ('Help', hm)):
            mb.add_cascade(label=label, menu=menu)
        self.configure(menu=mb)
        self.menubar = mb
        self._all_menus = [fm, em, dm, vm, hm, lm, self.recent_menu, self.preset_menu]

    def _form(self, parent, name=''):
        """A settings page that scrolls when it is taller than the window (so Generate below the
        tabs always stays in view). Returns the inner frame; add f.outer to the notebook."""
        outer = ttk.Frame(parent)
        outer.rowconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        cv = tk.Canvas(outer, highlightthickness=0, borderwidth=0)
        sb = ttk.Scrollbar(outer, orient='vertical', command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.grid(row=0, column=0, sticky='nsew')
        sb.grid(row=0, column=1, sticky='ns')
        sb.grid_remove()
        f = ttk.Frame(cv, padding=(10, 8))
        # when the panel is too narrow, grid squeezes the column with weight first: let that be
        # the grey hints (column 2), never the input boxes (column 1)
        f.columnconfigure(2, weight=1)
        win = cv.create_window(0, 0, window=f, anchor='nw')

        def sync(_=None):
            cv.configure(scrollregion=(0, 0, f.winfo_reqwidth(), f.winfo_reqheight()))
            if f.winfo_reqheight() > cv.winfo_height() > 1:
                sb.grid()
            else:
                sb.grid_remove()
                cv.yview_moveto(0)

        def wheel(e):
            if sb.winfo_ismapped():
                cv.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), 'units')

        f.bind('<Configure>', sync)
        cv.bind('<Configure>', lambda e: (cv.itemconfigure(win, width=e.width), sync()))
        outer.bind('<Enter>', lambda e: self.bind_all('<MouseWheel>', wheel))
        outer.bind('<Leave>', lambda e: self.unbind_all('<MouseWheel>'))
        f.outer = outer
        f.name = name
        f.sections = {}                 # header row -> [header label, title, folded widgets or None]
        self._forms.append((f, cv))
        return f

    def _row(self, f, r, label, key, width=8, tip=None):
        ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', padx=(0, 6), pady=2)
        e = ttk.Entry(f, textvariable=self.v[key], width=width)
        e.grid(row=r, column=1, sticky='w', pady=2)
        if tip:
            ttk.Label(f, text=tip, style='Hint.TLabel').grid(row=r, column=2, sticky='w', padx=4)
        return e

    def _section(self, f, r, text):
        """A section heading; click it to fold the rows under it away (idea 4)."""
        lab = ttk.Label(f, text='▾  ' + T(text), style='Section.TLabel', cursor='hand2')
        lab.grid(row=r, column=0, columnspan=3, sticky='w', pady=(10, 3))
        lab.bind('<Button-1>', lambda e: self._fold(f, r))
        f.sections[r] = [lab, text, None]

    def _fold(self, f, r, save=True):
        """Fold or unfold the rows between section r and the next section of the page."""
        lab, text, hidden = f.sections[r]
        if hidden is None:
            nxt = min([k for k in f.sections if k > r], default=10 ** 6)
            hidden = [w for w in f.grid_slaves() if r < int(w.grid_info()['row']) < nxt]
            for w in hidden:
                w.grid_remove()
            f.sections[r][2] = hidden
            lab.configure(text='▸  ' + T(text))
        else:
            for w in hidden:
                w.grid()
            f.sections[r][2] = None
            lab.configure(text='▾  ' + T(text))
        if save:
            self.ui = {**self.ui, 'folded': self._folded_names()}
            ui_prefs.save(self.ui)

    def _folded_names(self):
        return sorted(f'{f.name}/{sec[1]}' for f, _ in self._forms for sec in f.sections.values()
                      if sec[2] is not None)

    def _restore_folds(self):
        want = set(self.ui.get('folded', []))
        for f, _ in self._forms:
            for r, sec in sorted(f.sections.items()):
                if f'{f.name}/{sec[1]}' in want and sec[2] is None:
                    self._fold(f, r, save=False)

    def _slider(self, f, r, label, var, lo, hi, default=None):
        """Slider with a number box beside it (type a value, Enter); double-click the slider to
        put it back to its default (idea 5)."""
        ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', pady=2)
        sc = ttk.Scale(f, from_=lo, to=hi, variable=var, orient='horizontal', length=170)
        sc.grid(row=r, column=1, sticky='we')
        box = tk.StringVar()
        e = ttk.Entry(f, textvariable=box, width=5, justify='right')
        e.grid(row=r, column=2, sticky='w', padx=4)

        def upd(*_):
            try:
                box.set(f'{var.get():.0f}')
            except tk.TclError:
                pass

        def typed(_=None):
            try:
                val = float(box.get().replace(',', '.'))
            except ValueError:
                upd()
                return
            var.set(min(max(val, lo), hi))
            upd()

        e.bind('<Return>', typed)
        e.bind('<FocusOut>', typed)
        if default is not None:
            sc.bind('<Double-Button-1>', lambda ev: self.after_idle(lambda: var.set(default)))
        var.trace_add('write', upd)
        upd()
        e.typed = typed                    # (for the tests: no key events without window focus)
        return e

    # ================================================================== helpers
    def _info(self, parts):
        self.info.configure(state='normal')
        self.info.delete('1.0', 'end')
        for text, tag in parts:
            self.info.insert('end', T(text), tag)
        self.info.configure(state='disabled')

    def _settings(self):
        """Settings dict read from the form. Raises ValueError when a number field is not a number."""
        s = {}
        for k, default in core.DEFAULTS.items():
            raw = self.v[k].get()
            if k in LABELLED:
                s[k] = from_label(k, raw)
            elif isinstance(default, bool):
                s[k] = bool(raw)
            elif isinstance(default, int):
                s[k] = core.parse_number(raw, int)
            elif isinstance(default, float):
                s[k] = core.parse_number(raw, float)
            else:
                s[k] = str(raw)
        return s

    def _apply(self, values):
        for k, val in values.items():
            if k not in self.v:
                continue
            if k in LABELLED:
                self.v[k].set(to_label(k, val))
            elif isinstance(self.v[k], tk.BooleanVar):
                self.v[k].set(bool(val))
            else:
                self.v[k].set(str(val))
        self._sync_stip_scale()

    def _sync_stip_scale(self):
        """Stipples box -> slider (when the box holds a number)."""
        try:
            self.stip_dv.set(float(self.v['stipples'].get()))
        except ValueError:
            pass

    def _stip_scale_moved(self, val):
        """Slider -> stipples box, in steps of 1000."""
        self.v['stipples'].set(str(int(round(float(val) / 1000)) * 1000))

    def _prep_snapshot(self):
        """Copy of the picture preparation (with the tone sliders), safe to hand to a worker."""
        p = dict(self.prep)
        for k, var in self.pv.items():
            p[k] = var.get()
        p['strokes'] = [(kind, rad, list(pts)) for kind, rad, pts in self.prep['strokes']]
        return p

    def _update_paper_state(self):
        st = 'normal' if self.v['paper'].get() == 'Custom' else 'disabled'
        self.cw.configure(state=st)
        self.ch.configure(state=st)

    def _browse_dir(self, key):
        p = filedialog.askdirectory()
        if p:
            self.v[key].set(p)

    def _show(self, canvas, img, key, note=None):
        """Fit a PIL image onto a canvas, with an optional note in the corner.
        Without an image the note is shown in the middle."""
        canvas.delete('all')
        cw, ch = canvas_size(canvas)
        muted = self.pal['muted']
        self._view.pop(canvas, None)
        if img is None:
            self._shown.pop(canvas, None)
            canvas.create_text(cw / 2, ch / 2, text=T(note) or '', fill=muted, font=('Segoe UI', 11))
            return
        note = T(note)
        self._shown[canvas] = (img, key, note)
        z, fx, fy = self._zoom.get(canvas, (1.0, 0.5, 0.5))
        k0, _, _ = fit_size(img.width, img.height, cw - 20, ch - 30)     # room for the note below
        k = k0 * z
        vw, vh = min(img.width, (cw - 20) / k), min(img.height, (ch - 30) / k)   # visible part, image px
        ix = min(max(fx * img.width - vw / 2, 0), img.width - vw)
        iy = min(max(fy * img.height - vh / 2, 0), img.height - vh)
        if z > 1:
            self._zoom[canvas] = (z, (ix + vw / 2) / img.width, (iy + vh / 2) / img.height)
            part = img.crop((int(ix), int(iy), int(ix + vw), int(iy + vh)))
        else:
            part = img
        w, h = max(1, int(part.width * k)), max(1, int(part.height * k))
        small = part.resize((w, h), Image.Resampling.BOX if k < 1 else Image.Resampling.NEAREST)
        self._imgs[key] = ImageTk.PhotoImage(small)
        x0, y0 = (cw - w) / 2, (ch - 20 - h) / 2
        canvas.create_rectangle(x0 + 3, y0 + 3, x0 + w + 3, y0 + h + 3, fill=self.pal['border'], outline='')
        canvas.create_image(x0, y0, image=self._imgs[key], anchor='nw')
        self._view[canvas] = (x0, y0, w, h, int(ix), int(iy), part.width, part.height, img.width, img.height)
        if z > 1:
            note = T('Zoom x{z} (drag to move, double-click to fit)   ').format(z=f'{z:.1f}') + (note or '')
        if note:
            canvas.create_text(cw - 8, ch - 4, anchor='se', fill=muted, text=note, font=FONT)

    def _notify_done(self):
        self.bell()
        self.title(f'{TITLE} - done')
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            ctypes.windll.user32.FlashWindow(hwnd, True)
        except Exception:
            pass

    # ================================================================== presets
    def _load_presets(self):
        """Built-in presets plus the user's own (which win on equal names)."""
        presets = {k: dict(v) for k, v in BUILTIN_PRESETS.items()}
        try:
            presets.update(read_user_presets())
        except ValueError as e:
            self.status.configure(text=str(e))
        return presets

    def _refresh_presets(self):
        self.preset_cb.configure(values=list(self._load_presets()))

    def _preset_load(self):
        name = self.preset_cb.get()
        p = self._load_presets().get(name)
        if p is None:
            return
        # back to the defaults (except the folders) first, so the preset is complete
        vals = {k: core.DEFAULTS[k] for k in PRESET_KEYS if k not in ('out_dir', 'gcode_dir')}
        vals.update(with_one_speed(p))
        self._apply(vals)
        self.status.configure(text=T('Preset "{name}" loaded').format(name=name))

    def _preset_save(self):
        try:
            s = self._settings()
        except ValueError as e:
            messagebox.showerror('Invalid value', str(e))
            return
        name = simpledialog.askstring('Save preset', 'Preset name:', initialvalue=self.preset_cb.get(),
                                      parent=self)
        if not name:
            return
        try:
            user = read_user_presets()
        except ValueError as e:
            messagebox.showerror('Save preset', str(e))
            return
        user[name] = {k: s[k] for k in PRESET_KEYS}
        write_user_presets(user)
        self._refresh_presets()
        self.preset_cb.set(name)
        self.status.configure(text=T('Preset "{name}" saved').format(name=name))

    def _preset_delete(self):
        name = self.preset_cb.get()
        try:
            user = read_user_presets()
        except ValueError as e:
            messagebox.showerror('Delete preset', str(e))
            return
        if name not in user:
            messagebox.showinfo('Delete preset', 'Only presets you saved yourself can be deleted.')
            return
        if not messagebox.askyesno('Delete preset', f'Delete the preset "{name}"?'):
            return
        del user[name]
        write_user_presets(user)
        self.preset_cb.set('')
        self._refresh_presets()

    # ================================================================== undo / redo
    def _state(self):
        """Everything Undo brings back: the form fields, the picture edits and the cut-out."""
        return {'v': {k: var.get() for k, var in self.v.items()}, 'prep': self._prep_snapshot(),
                'mask': Ref(self.mask)}

    def _checkpoint(self):
        """A change happened: it becomes an undo step once things are quiet for a moment."""
        if not hasattr(self, 'history'):
            return
        if self._undo_after is not None:
            self.after_cancel(self._undo_after)
        self._undo_after = self.after(UNDO_DELAY_MS, self._record)

    def _record(self):
        self._undo_after = None
        if self._drag is None:                      # not in the middle of a mouse drag
            new = self._state()
            self.history.record(new, describe_change(self.history.done[-1], new))
        self._undo_buttons()

    # ================================================================== project files
    def _save_project(self):
        pic = self.v['image'].get()
        if self.photo_raw is None or not os.path.isfile(pic):
            messagebox.showerror('Save project', 'Open a picture first.')
            return
        path = filedialog.asksaveasfilename(defaultextension=project_file.EXT,
                                            filetypes=[('TSP art project', '*' + project_file.EXT)],
                                            initialfile=os.path.splitext(os.path.basename(pic))[0])
        if not path:
            return
        try:
            project_file.save_project(path, {k: var.get() for k, var in self.v.items()},
                                      self._prep_snapshot(), pic, self.mask, self.comp, self.comp_prep)
        except Exception as e:
            messagebox.showerror('Save project', str(e))
            return
        self._remember(path)
        self.status.configure(text=T('Project saved: {name}').format(name=os.path.basename(path)))

    def _open_project(self, path=None):
        if self.busy:
            self.status.configure(text='Wait until the current job is finished (or Cancel it), '
                                       'then open the project.')
            return
        path = path or filedialog.askopenfilename(filetypes=[('TSP art project', '*' + project_file.EXT),
                                                             ('All files', '*.*')])
        if not path:
            return
        try:
            d = project_file.load_project(path)
            photo = core.load_photo(io.BytesIO(d['picture']))
        except Exception as e:
            messagebox.showerror('Open project', str(e))
            return
        pic = d['picture_path']
        if not os.path.isfile(pic) or read_bytes(pic) != d['picture']:
            # the picture moved or changed: use the copy saved in the project, next to it
            pic = os.path.splitext(path)[0] + '_picture' + os.path.splitext(d['picture_name'])[1]
            with open(pic, 'wb') as f:
                f.write(d['picture'])
        self.photo_raw = photo
        for k, val in d['fields'].items():
            if k in self.v:
                self.v[k].set(val)
        self.v['image'].set(pic)
        self._sync_stip_scale()
        prep = dict(d['prep'])
        for k, var in self.pv.items():
            var.set(prep.pop(k, core.PREP_DEFAULTS.get(k, var.get())))
        self.prep, self.mask = dict(core.PREP_DEFAULTS, **prep), d['mask']
        self.comp, self.comp_prep, self.result = d['comp'], d['comp_prep'], None
        self.reexp_btn.configure(state='normal' if self.comp is not None else 'disabled')
        self.sim.clear()
        self._orient()
        self._reset_history()
        self._draw_result()
        self.pic_label.configure(text=f'{os.path.basename(path)}  ({photo.width} x {photo.height})')
        self.views.select(self.cv_pic)
        self._remember(path)
        self.status.configure(text='Project opened.' + (' Re-export writes its line without Generate.'
                                                        if self.comp is not None else ''))

if __name__ == '__main__':
    App().mainloop()
