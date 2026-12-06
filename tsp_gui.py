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
import threading
import time
import tkinter as tk
import traceback
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageTk

import borders
import cncjs
import gallery
import plot_sim
import project_file
import tips
import tsp_core as core
import ui_prefs
import win_drop
from history import History, Ref, describe_change
from machine import GRBL_KEYS, MachineConfig, grbl_differences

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
LABELLED = {'start_at': core.ENDPOINTS, 'end_at': core.ENDPOINTS, 'line_style': core.LINE_STYLE_LABELS,
            'line_style2': core.LINE_STYLE2_LABELS,
            'smooth': core.SMOOTH_LABELS, 'tone_model': core.TONE_LABELS, 'border': borders.LABELS}
TONE_KEYS = ('soft', 'brightness', 'contrast', 'sharpen', 'black', 'white')  # picture tone sliders
# settings that move the line on the board: a result needs Re-export after a change
PLACEMENT_KEYS = ('paper', 'orientation', 'custom_w', 'custom_h', 'margin', 'paper_center_x',
                  'paper_top_y', 'm28', 'm29', 'border', 'border_gap')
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
DARK = {'bg': '#2b2d31', 'panel': '#1f2023', 'field': '#383a40', 'fg': '#e6e6e6', 'muted': '#a0a4ab',
        'accent': '#7ab7ff', 'select': '#3d6fb4', 'canvas': '#3a3c42', 'board': '#4a473f'}

try:  # sharp text on Windows high-DPI screens
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass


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
            parts.append((f'Note: {r["gcode_path"]} is from an earlier export, not this one.\n', 'err'))
    else:
        parts.append(('Inside the firmware drawing area.\n', 'ok'))
    parts += [(' - ' + w + '\n', 'warn') for w in info['area_warnings']]
    if changed:
        parts.append((f'Note: {", ".join(changed)} changed since the line was computed - '
                      'press Generate to apply those.\n', 'warn'))
    detail = 'detail' if s['line_style'] in core.PATTERN_STYLES else 'dots'
    parts.append((f'{info["stipples"]:,} {detail}, drawing {info["drawing_size_mm"]} mm on {info["paper_mm"]}. '
                  f'Line {info["line_length_m"]} m, longest jump {info["longest_jump_mm"]} mm, '
                  f'{info["long_jumps"]} long jumps ({info["long_jumps_m"]} m, red in the Result view). '
                  f'Starts at {info["start_point"]}, ends at {info["end_point"]}.\n'
                  f'Estimated plot time: about {info["estimated_plot_min"]} min at F{s["feed"]:.0f} '
                  '(real plots usually take somewhat longer).\n', None))
    if info.get('pens'):
        parts.append((f'Colour layers, one G-code file per pen, in this order: {info["pens"]}. '
                      'Plot them one after the other without moving the paper; change the pen at '
                      'the pause at the start of each file. Times and line are for all pens.\n', 'warn'))
    parts += [(f'  {p}\n', None) for p in r['files'].values()]
    return parts


def setting_var(key, value):
    """tkinter variable for one setting (drop-down settings hold their label)."""
    if isinstance(core.DEFAULTS[key], bool):
        return tk.BooleanVar(value=bool(value))
    if key in LABELLED:
        return tk.StringVar(value=to_label(key, value))
    return tk.StringVar(value=str(value))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self.geometry('1360x900')
        self.minsize(1100, 720)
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

        self.ui = ui_prefs.load()        # recent files, theme, language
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
        var_keys = {str(var): k for k, var in list(self.v.items()) + list(self.pv.items())}
        tips.attach_all(self, var_keys, tool_var=self.tool)
        self._light = {'theme': ttk.Style(self).theme_use(),
                       'canvas': {c: c.cget('background') for c in self._canvases()},
                       'info': self.info.cget('background'),
                       'form': self._forms[0][1].cget('background')}
        if self.ui.get('theme') == 'dark':
            self._apply_theme(True)
        self.after(POLL_MS, self._poll)
        # files dropped from Explorer: handled on the next poll, not inside the Windows hook
        self.after(200, lambda: win_drop.enable(self, lambda paths: self.q.put(('call', (self._dropped, paths)))))
        self.after_idle(self._draw_board)            # also sets the safe-to-plot label
        if CONFIG_PROBLEM:
            self.status.configure(text=CONFIG_PROBLEM)
        last = self.v['image'].get()
        if last and os.path.isfile(last):
            self.after(300, lambda: self._open_picture(last))

    # ================================================================== layout
    def _build(self):
        top = ttk.Frame(self, padding=(8, 6))
        top.pack(fill='x')
        ttk.Button(top, text='Open picture...', command=self._browse_image).pack(side='left')
        ttk.Button(top, text='Blank page', command=self._blank_page).pack(side='left', padx=(4, 0))
        ttk.Button(top, text='Open project...', command=self._open_project).pack(side='left', padx=(4, 0))
        ttk.Button(top, text='Save project...', command=self._save_project).pack(side='left', padx=4)
        self.recent_mb = ttk.Menubutton(top, text='Recent')
        self.recent_menu = tk.Menu(self.recent_mb, tearoff=False, postcommand=self._fill_recent)
        self.recent_mb.configure(menu=self.recent_menu)
        self.recent_mb.pack(side='left')
        self.undo_btn = ttk.Button(top, text='Undo', width=6, command=self._undo, state='disabled')
        self.undo_btn.pack(side='left', padx=(8, 0))
        self.redo_btn = ttk.Button(top, text='Redo', width=6, command=self._redo, state='disabled')
        self.redo_btn.pack(side='left', padx=4)
        self.dark_var = tk.BooleanVar(value=self.ui.get('theme') == 'dark')
        ttk.Checkbutton(top, text='Dark mode', variable=self.dark_var,
                        command=lambda: self._apply_theme(self.dark_var.get(), save=True)).pack(
            side='left', padx=(8, 0))
        ttk.Button(top, text='Keys', width=5, command=self._show_keys).pack(side='left', padx=(4, 0))
        self.pic_label = ttk.Label(top, text='No picture yet', foreground='#666')
        self.pic_label.pack(side='left', padx=8)
        ttk.Button(top, text='Delete', command=self._preset_delete).pack(side='right')
        ttk.Button(top, text='Save as preset...', command=self._preset_save).pack(side='right', padx=4)
        self.preset_cb = ttk.Combobox(top, width=24, state='readonly')
        self.preset_cb.pack(side='right')
        self.preset_cb.bind('<<ComboboxSelected>>', lambda e: self._preset_load())
        ttk.Label(top, text='Preset:').pack(side='right', padx=4)

        body = ttk.Frame(self)
        body.pack(fill='both', expand=True)
        left = ttk.Frame(body, padding=(8, 0, 8, 8), width=LEFT_MIN)
        left.pack(side='left', fill='y')
        left.pack_propagate(False)
        right = ttk.Frame(body, padding=(0, 0, 8, 8))
        right.pack(side='left', fill='both', expand=True)

        tabs = ttk.Notebook(left)
        tabs.pack(fill='both', expand=True)
        self._forms = []                 # (inner frame, its scroll canvas) of the settings tabs
        self._tab_picture(tabs)
        self._tab_drawing(tabs)
        self._tab_board(tabs)
        self._tab_output(tabs)
        self._tab_history(tabs)
        self._tab_gallery(tabs)
        # the panel is as wide as the widest settings tab needs (fonts and Windows scaling differ)
        self.update_idletasks()
        outers = {str(f.outer) for f, _ in self._forms}
        need = max([f.winfo_reqwidth() + 18 for f, _ in self._forms]
                   + [tabs.nametowidget(t).winfo_reqwidth() for t in tabs.tabs() if str(t) not in outers]) + 24
        left.configure(width=max(LEFT_MIN, min(LEFT_MAX, need)))

        run = ttk.Frame(left)
        run.pack(fill='x', pady=(6, 0))
        ttk.Style(self).configure('Accent.TButton', font=BOLD, foreground='#0b4a8b', padding=(6, 6))
        self.go_btn = ttk.Button(run, text='Generate', command=self._start, style='Accent.TButton')
        self.go_btn.pack(side='left', fill='x', expand=True)
        self.stop_btn = ttk.Button(run, text='Cancel', command=self.cancel.set, state='disabled')
        self.stop_btn.pack(side='left', padx=(6, 0))
        self.reexp_btn = ttk.Button(left, text='Re-export with the current paper / placement / machine',
                                    command=self._reexport, state='disabled')
        self.reexp_btn.pack(fill='x', pady=(4, 0))
        self.safe_lbl = ttk.Label(left, text='', font=BOLD, wraplength=390)
        self.safe_lbl.pack(fill='x', pady=(4, 0))
        self.bar = ttk.Progressbar(left, maximum=BAR_MAX)
        self.bar.pack(fill='x', pady=(6, 2))
        self.status = ttk.Label(left, text='Open a picture to start', wraplength=390)
        self.status.pack(fill='x')
        self.eta = ttk.Label(left, text='', foreground='#666')
        self.eta.pack(fill='x')

        self.views = ttk.Notebook(right)
        self.views.pack(fill='both', expand=True)
        self.cv_pic = tk.Canvas(self.views, background='#d9d9d9', highlightthickness=0, cursor='crosshair')
        self.cv_dots = tk.Canvas(self.views, background='#e8e8e8', highlightthickness=0)
        self.cv_quick = tk.Canvas(self.views, background='#e8e8e8', highlightthickness=0)
        self.cv_result = tk.Canvas(self.views, background='#e8e8e8', highlightthickness=0)
        self.cv_board = tk.Canvas(self.views, background='#f4f1ea', highlightthickness=0)
        self.cv_ba = tk.Canvas(self.views, background='#e8e8e8', highlightthickness=0, cursor='sb_h_double_arrow')
        self.sim = plot_sim.PlotSimulator(self.views)
        self.var_box = self._variants_view(self.views)
        for c, t in ((self.cv_pic, 'Picture'), (self.cv_dots, 'What the dots see'),
                     (self.cv_quick, 'Quick preview'), (self.var_box, 'Variants'), (self.cv_result, 'Result'),
                     (self.cv_ba, 'Before / after'),
                     (self.cv_board, 'Board placement'), (self.sim, 'Plot simulator')):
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

        self.info = tk.Text(right, height=8, wrap='word', relief='flat', background='#fafafa', font=FONT)
        self.info.pack(fill='x', pady=(6, 0))
        for tag, col in (('err', ERR_COLOUR), ('warn', WARN_COLOUR), ('ok', OK_COLOUR)):
            self.info.tag_configure(tag, foreground=col)
        self._info([('1. Open a picture.  2. Crop it and cut out the background (Picture tab).  '
                     '3. Adjust the Drawing settings while watching "What the dots see" and the '
                     'quick preview.  4. Choose paper and placement.  5. Generate.\n', None)])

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

    def _form(self, parent):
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
        f = ttk.Frame(cv, padding=8)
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
        self._forms.append((f, cv))
        return f

    def _row(self, f, r, label, key, width=8, tip=None):
        ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', padx=(0, 6), pady=2)
        e = ttk.Entry(f, textvariable=self.v[key], width=width)
        e.grid(row=r, column=1, sticky='w', pady=2)
        if tip:
            ttk.Label(f, text=tip, foreground='#777').grid(row=r, column=2, sticky='w', padx=4)
        return e

    def _section(self, f, r, text):
        ttk.Label(f, text=text, font=BOLD).grid(row=r, column=0, columnspan=3, sticky='w', pady=(10, 2))

    def _slider(self, f, r, label, var, lo, hi):
        ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', pady=2)
        ttk.Scale(f, from_=lo, to=hi, variable=var, orient='horizontal', length=170).grid(
            row=r, column=1, sticky='we')
        lab = ttk.Label(f, width=5)
        lab.grid(row=r, column=2, sticky='w', padx=4)

        def upd(*_):
            lab.configure(text=f'{var.get():.0f}')
        var.trace_add('write', upd)
        upd()

    # ------------------------------------------------------------------ tab: picture
    def _tab_picture(self, nb):
        f = self._form(nb)
        nb.add(f.outer, text='Picture')
        self._section(f, 0, 'Turn')
        tf = ttk.Frame(f)
        tf.grid(row=1, column=0, columnspan=3, sticky='w')
        ttk.Button(tf, text='Rotate left', command=lambda: self._turn(90)).pack(side='left')
        ttk.Button(tf, text='Rotate right', command=lambda: self._turn(-90)).pack(side='left', padx=4)
        ttk.Button(tf, text='Mirror', command=lambda: self._turn(0, flip=True)).pack(side='left')
        ttk.Button(tf, text='Auto-crop', command=self._auto_crop).pack(side='left', padx=(12, 0))

        self._section(f, 2, 'Mouse tool on the picture')
        tools = (('crop', 'Crop - drag a rectangle'),
                 ('box', 'Subject - drag a box around it'),
                 ('keep', 'Keep brush - paint what must stay'),
                 ('remove', 'Remove brush - paint background'),
                 ('more', 'More detail brush - more dots here'),
                 ('less', 'Less detail brush - fewer dots here'),
                 ('none', 'No detail brush - leave this white'),
                 (core.REGION_KIND, 'Second style brush - paint where it goes'))
        tg = ttk.Frame(f)
        tg.grid(row=3, column=0, columnspan=3, sticky='w')
        for i, (val, text) in enumerate(tools):
            ttk.Radiobutton(tg, text=text, value=val, variable=self.tool).grid(
                row=i, column=0, sticky='w')
        ttk.Checkbutton(f, text='Face-aware detail (more dots on faces it finds)',
                        variable=self.pv['face_detail']).grid(row=4, column=0, columnspan=3, sticky='w')
        self._slider(f, 7, 'Brush size', self.brush, 1, 10)

        self._section(f, 8, 'Background')
        has_ai = core.rembg_available()
        bf = ttk.Frame(f)
        bf.grid(row=9, column=0, columnspan=3, sticky='we')
        self.cut_btn = ttk.Button(bf, text='Cut out background', command=self._cutout)
        self.cut_btn.pack(side='left')
        self.ai_btn = ttk.Button(bf, text='Automatic (AI)', command=lambda: self._cutout(ai=True))
        self.ai_btn.pack(side='left', padx=4)
        if not has_ai:
            self.ai_btn.configure(state='disabled')
        ttk.Checkbutton(f, text='Use the cut-out (white background)', variable=self.pv['cutout']).grid(
            row=10, column=0, columnspan=3, sticky='w')
        bf2 = ttk.Frame(f)
        bf2.grid(row=11, column=0, columnspan=3, sticky='w', pady=2)
        ttk.Button(bf2, text='Clear brush strokes', command=self._clear_strokes).pack(side='left')
        ttk.Button(bf2, text='Reset crop', command=self._reset_crop).pack(side='left', padx=4)
        ttk.Label(f, text='Drag a Subject box, press Cut out. If it gets something\n'
                          'wrong, paint Keep / Remove strokes and press Cut out\n'
                          'again. Removed areas show pale red.'
                          + ('' if has_ai else '\nAI button: pip install rembg'),
                  foreground='#777').grid(row=12, column=0, columnspan=3, sticky='w', pady=(2, 0))

        self._section(f, 13, 'Tone')
        self._slider(f, 14, 'Soft edge', self.pv['soft'], 0, 100)
        self._slider(f, 15, 'Brightness', self.pv['brightness'], -50, 50)
        self._slider(f, 16, 'Contrast', self.pv['contrast'], -50, 50)
        self._slider(f, 17, 'Sharpen', self.pv['sharpen'], 0, 100)
        self._slider(f, 18, 'Black point %', self.pv['black'], 0, 50)
        self._slider(f, 19, 'White point %', self.pv['white'], 50, 100)

    # ------------------------------------------------------------------ tab: drawing
    def _tab_drawing(self, nb):
        f = self._form(nb)
        nb.add(f.outer, text='Drawing')
        self._section(f, 0, 'Dots')
        self._row(f, 1, 'Pen width mm', 'pen_mm', 6)
        ttk.Label(f, text='Stipples').grid(row=2, column=0, sticky='w')
        self.stip_dv = tk.DoubleVar(value=float(core.DEFAULTS['stipples']))
        self._sync_stip_scale()
        ttk.Scale(f, from_=5000, to=100000, variable=self.stip_dv, orient='horizontal', length=170,
                  command=self._stip_scale_moved).grid(row=2, column=1, sticky='we')
        e = ttk.Entry(f, textvariable=self.v['stipples'], width=7)
        e.grid(row=2, column=2, sticky='w', padx=4)
        e.bind('<FocusOut>', lambda ev: self._sync_stip_scale())
        e.bind('<Return>', lambda ev: self._sync_stip_scale())
        sf = ttk.Frame(f)
        sf.grid(row=3, column=0, columnspan=3, sticky='w')
        ttk.Button(sf, text='Suggest for this paper and pen', command=self._suggest).pack(side='left')
        self.tune_btn = ttk.Button(sf, text='Auto-tune tone', command=self._auto_tune)
        self.tune_btn.pack(side='left', padx=(6, 0))
        self.suggest_lbl = ttk.Label(sf, text='', foreground='#777')
        self.suggest_lbl.pack(side='left', padx=6)

        self._section(f, 4, 'Tone')
        ttk.Label(f, text='Tone curve').grid(row=10, column=0, sticky='w', pady=2)
        ttk.Combobox(f, textvariable=self.v['tone_model'], values=list(LABELLED['tone_model']),
                     state='readonly', width=24).grid(row=10, column=1, columnspan=2, sticky='w')
        self._row(f, 5, 'Contrast (gamma)', 'gamma', 6, 'gamma curve only')
        self._row(f, 6, 'White cutoff', 'white_cutoff', 6, '0-1, lighter = no dots')
        self._row(f, 7, 'Darkness limit', 'max_dark', 6, '1 = off, 0.7 = softer blacks')
        ttk.Checkbutton(f, text='Detail boost (brings out eyes etc.)', variable=self.v['detail']).grid(
            row=8, column=0, columnspan=3, sticky='w')
        self._row(f, 9, 'Generations', 'generations', 6, 'stippling iterations')

        self._section(f, 11, 'Line')
        rows = (('Line style', 'line_style'), ('Start at', 'start_at'), ('End at', 'end_at'),
                ('Smooth curves', 'smooth'))
        for i, (lab, key) in enumerate(rows):
            ttk.Label(f, text=lab).grid(row=12 + i + (i > 0), column=0, sticky='w', pady=2)
            ttk.Combobox(f, textvariable=self.v[key], values=list(LABELLED[key]), state='readonly',
                         width=24).grid(row=12 + i + (i > 0), column=1, columnspan=2, sticky='w')
        ttk.Label(f, text='Second style').grid(row=13, column=0, sticky='w', pady=2)
        ttk.Combobox(f, textvariable=self.v['line_style2'], values=list(LABELLED['line_style2']),
                     state='readonly', width=24).grid(row=13, column=1, columnspan=2, sticky='w')
        ttk.Checkbutton(f, text='Skip white background (spiral, squiggle, Hilbert)',
                        variable=self.v['skip_white']).grid(row=17, column=0, columnspan=3, sticky='w')
        ttk.Label(f, text='Flowing: smooth parallel runs, shortest line. Classic: like earlier\n'
                          'versions. Circles / Voronoi cells: a loop round every 4th dot.\n'
                          'Tree: branches out and back. Scribble: loops, bigger where dark.\n'
                          'Spiral, Squiggle, Hilbert, Spiral of circles, Flow-field and Contour\n'
                          'are patterns: Stipples sets their detail.\n'
                          'A fixed start or end makes the line a little longer.\n'
                          'Smooth curves rounds the corners: faster plots (light about 13 %,\n'
                          'strong about 35 %) but 2x / 4x more G-code lines.\n'
                          'More styles: drop a .py file into the styles folder.',
                  foreground='#777').grid(row=18, column=0, columnspan=3, sticky='w')

        self._section(f, 19, 'Colour layers')
        self._row(f, 20, 'Pens, in order', 'pens', 22)
        ttk.Label(f, text='Empty = one pen. e.g. "black, red, blue" or #rrggbb: one drawing and\n'
                          'G-code file per pen, lined up; swap the pen between files.',
                  foreground='#777').grid(row=21, column=0, columnspan=3, sticky='w')

    # ------------------------------------------------------------------ tab: paper & board
    def _tab_board(self, nb):
        f = self._form(nb)
        nb.add(f.outer, text='Paper & board')
        self._section(f, 0, 'Paper')
        ttk.Label(f, text='Size').grid(row=1, column=0, sticky='w')
        ttk.Combobox(f, textvariable=self.v['paper'], width=8, state='readonly',
                     values=list(core.PAPERS) + ['Custom']).grid(row=1, column=1, sticky='w')
        of = ttk.Frame(f)
        of.grid(row=2, column=0, columnspan=3, sticky='w')
        for t in ('portrait', 'landscape'):
            ttk.Radiobutton(of, text=t.capitalize(), value=t, variable=self.v['orientation']).pack(
                side='left', padx=(0, 8))
        self.cw = self._row(f, 3, 'Custom width mm', 'custom_w', 7)
        self.ch = self._row(f, 4, 'Custom height mm', 'custom_h', 7)
        self._row(f, 5, 'Margin mm', 'margin', 7)
        ttk.Label(f, text='Border').grid(row=6, column=0, sticky='w', pady=2)
        ttk.Combobox(f, textvariable=self.v['border'], values=list(LABELLED['border']), state='readonly',
                     width=20).grid(row=6, column=1, columnspan=2, sticky='w')
        self._row(f, 7, 'Gap to border mm', 'border_gap', 7, 'frame hugs the picture')
        self.v['paper'].trace_add('write', lambda *_: self._update_paper_state())

        self._section(f, 8, 'Placement (G-code coordinates, home = 0,0)')
        self._row(f, 9, 'Paper centre X', 'paper_center_x', 7, '0 = under home')
        self._row(f, 10, 'Paper top edge Y', 'paper_top_y', 7, 'your translate: -37')

        self._section(f, 11, 'Machine')
        self._row(f, 12, '$28 motor spacing', 'm28', 7)
        self._row(f, 13, '$29 home below motors', 'm29', 7)
        self._row(f, 14, 'Area bottom (machine Y)', 'area_y_max', 7, 'firmware: 500')
        self._row(f, 15, 'Feed F mm/min', 'feed', 7)
        self._row(f, 16, 'Feed in darkest areas', 'feed_dark', 7, 'speed by area; = Feed: off')
        self._row(f, 17, '$120/$121 accel', 'accel', 7, 'time estimate')
        self._row(f, 18, '$11 junction dev.', 'jdev', 7, 'time estimate')
        ttk.Checkbutton(f, text='Pause at the start point to insert the pen (M0)',
                        variable=self.v['pause_before']).grid(row=19, column=0, columnspan=3, sticky='w')
        ttk.Checkbutton(f, text='At the end: pause, then go home (remove the pen)',
                        variable=self.v['home_at_end']).grid(row=20, column=0, columnspan=3, sticky='w')

    # ------------------------------------------------------------------ tab: output
    def _tab_output(self, nb):
        f = self._form(nb)
        nb.add(f.outer, text='Output')
        self._row(f, 0, 'Name', 'name', 26)
        ttk.Label(f, text='empty = picture name + dots + paper', foreground='#777').grid(
            row=1, column=1, columnspan=2, sticky='w')
        for r, (lab, key) in enumerate((('G-code folder', 'gcode_dir'), ('Other files folder', 'out_dir')), 2):
            ttk.Label(f, text=lab).grid(row=r, column=0, sticky='w', pady=2)
            ttk.Entry(f, textvariable=self.v[key], width=26).grid(row=r, column=1, sticky='we')
            ttk.Button(f, text='...', width=3, command=lambda k=key: self._browse_dir(k)).grid(
                row=r, column=2, padx=2)
        ttk.Label(f, text='Other files = SVG, preview, prepared picture, settings.\n'
                          'Empty = next to the picture.', foreground='#777').grid(
            row=4, column=0, columnspan=3, sticky='w', pady=(4, 0))

        # the plotter: kept apart from the settings above (never in presets, projects, gallery)
        cfg = cncjs.load_config()
        self.pl_vars = {k: tk.StringVar(value=cfg[k]) for k in ('share', 'url', 'secret')}
        ttk.Label(f, text='Plotter', font=BOLD).grid(row=5, column=0, sticky='w', pady=(14, 2))
        for r, (lab, key, show) in enumerate((('Plotter folder', 'share', ''), ('CNCjs address', 'url', ''),
                                              ('CNCjs secret', 'secret', '•')), 6):
            ttk.Label(f, text=lab).grid(row=r, column=0, sticky='w', pady=2)
            ttk.Entry(f, textvariable=self.pl_vars[key], width=26, show=show).grid(row=r, column=1, sticky='we')
        ttk.Label(f, text='Secret = the "secret" line of ~/.cncrc on the Pi. Saved in '
                          f'{os.path.basename(cncjs.CONFIG)} in your home folder, used only to read '
                          'the plotter\'s state. Nothing is sent to the Uno.',
                  foreground='#777', wraplength=360, justify='left').grid(row=9, column=0, columnspan=3, sticky='w')
        row = ttk.Frame(f)
        row.grid(row=10, column=0, columnspan=3, sticky='w', pady=(4, 0))
        ttk.Button(row, text='Save', command=self._save_plotter).pack(side='left')
        self.send_btn = ttk.Button(row, text='Send to plotter...', command=self._send_to_plotter,
                                   state='disabled')
        self.send_btn.pack(side='left', padx=4)
        ttk.Button(row, text='Check GRBL $$', command=self._check_grbl).pack(side='left')
        self.follow_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text='Follow the plotter in the Plot simulator', variable=self.follow_var,
                        command=self._follow_toggled).grid(row=11, column=0, columnspan=3, sticky='w', pady=(4, 0))
        self.plot_lbl = ttk.Label(f, text='', foreground='#555', wraplength=360, justify='left')
        self.plot_lbl.grid(row=12, column=0, columnspan=3, sticky='w')
        self._follow_after = None

    # ------------------------------------------------------------------ the plotter (31, 32, 57)
    def _plotter_cfg(self):
        return {k: var.get().strip() for k, var in self.pl_vars.items()}

    def _save_plotter(self):
        try:
            cncjs.save_config(self._plotter_cfg())
            self.plot_lbl.configure(text='Plotter connection saved.')
        except OSError as e:
            self.plot_lbl.configure(text=f'Could not save: {e}')

    def _in_background(self, job, done):
        """Run job() on a worker thread (the network can be slow); done(result_or_error) back here."""
        def work():
            try:
                res = job()
            except Exception as e:          # PlotterError, OSError ...: shown to the owner
                res = e
            self.q.put(('call', (done, res)))
        threading.Thread(target=work, daemon=True).start()

    def _send_to_plotter(self):
        r = self.result
        if r is None or 'gcode' not in r['files'] or r['info']['area_errors']:
            messagebox.showerror('Send to plotter', 'Generate a drawing that fits the drawing area first.')
            return
        gpaths = [p for k, p in r['files'].items() if k == 'gcode' or k.startswith('gcode_')]
        gpath, share = gpaths[0], self._plotter_cfg()['share']
        info = r['info']
        win = tk.Toplevel(self)
        win.title('Send to plotter')
        win.transient(self)
        thumb = r['files'].get('preview')
        try:
            im = Image.open(thumb).convert('RGB')
            im.thumbnail((320, 320))
            self._imgs['send'] = ImageTk.PhotoImage(im)
            ttk.Label(win, image=self._imgs['send']).pack(padx=10, pady=(10, 4))
        except Exception:
            thumb = None
        ttk.Label(win, justify='left', text=(
            '\n'.join(os.path.basename(p) for p in gpaths) + '\n'
            f'{info["drawing_size_mm"]} mm on {info["paper_mm"]}, line {info["line_length_m"]} m, '
            f'about {info["estimated_plot_min"]} min\n\nCopy it to {share}?\n'
            'A file with the same name there is replaced.')).pack(padx=10)
        row = ttk.Frame(win)
        row.pack(pady=10)

        def go():
            win.destroy()
            self.plot_lbl.configure(text='Copying to the plotter ...')
            self._in_background(lambda: ', '.join(os.path.basename(cncjs.send_to_share(p, share, thumb))
                                                  for p in gpaths),
                                self._sent)
        ttk.Button(row, text='Send', style='Accent.TButton', command=go).pack(side='left', padx=4)
        ttk.Button(row, text='Cancel', command=win.destroy).pack(side='left')
        win.grab_set()

    def _sent(self, res):
        if isinstance(res, Exception):
            self.plot_lbl.configure(text=f'Not sent: {res}')
            messagebox.showerror('Send to plotter', str(res))
        else:
            self.plot_lbl.configure(text=f'On the plotter: {res}. Load it in CNCjs.')
            self.status.configure(text=f'Sent to the plotter: {os.path.basename(res)}')

    def _plotter_status(self):
        cfg = self._plotter_cfg()
        return cncjs.first_port(cncjs.controllers(cfg['url'], cfg['secret']))

    def _check_grbl(self):
        self.plot_lbl.configure(text='Asking CNCjs for the GRBL settings ...')
        self._in_background(self._plotter_status, self._grbl_arrived)

    def _grbl_arrived(self, res):
        if isinstance(res, Exception):
            self.plot_lbl.configure(text=str(res))
            return
        values = cncjs.grbl_values(res)
        if not values:
            self.plot_lbl.configure(text='CNCjs has no $$ values: connect the Uno in CNCjs first '
                                         '(it reads them when it connects).')
            return
        try:
            s = self._settings()
        except ValueError as e:
            self.plot_lbl.configure(text=f'Check the settings first: {e}')
            return
        diffs = grbl_differences(values, s)
        if not diffs:
            self.plot_lbl.configure(text='The settings match GRBL ($28, $29, $120, $11, $110/$111).')
            return
        lines = [f'{lab}: tool {mine:g}, GRBL {theirs:g}' for lab, mine, theirs in diffs]
        self.plot_lbl.configure(text='Differs from GRBL:\n' + '\n'.join(lines))
        adopt = {k: values[n] for k, n in GRBL_KEYS.items() if n in values and
                 abs(float(s[k]) - values[n]) > 1e-6}
        if adopt and messagebox.askyesno('GRBL settings', '\n'.join(lines) + '\n\nUse the GRBL values '
                                         'in the tool? (Nothing is changed on the plotter.)'):
            self._apply({k: f'{val:g}' for k, val in adopt.items()})
            self.plot_lbl.configure(text='Now using the GRBL values: ' + ', '.join(
                f'${GRBL_KEYS[k]}={val:g}' for k, val in adopt.items()))

    def _follow_toggled(self):
        if self._follow_after is not None:
            self.after_cancel(self._follow_after)
            self._follow_after = None
        if self.follow_var.get():
            self._follow_poll()
        else:
            self.plot_lbl.configure(text='')

    def _follow_poll(self):
        self._follow_after = None
        if self.follow_var.get():
            self._in_background(self._plotter_status, self._follow_arrived)

    def _follow_arrived(self, res):
        if not self.follow_var.get():
            return
        self._follow_after = self.after(FOLLOW_MS, self._follow_poll)
        if isinstance(res, Exception):
            self.plot_lbl.configure(text=str(res))
            return
        p = cncjs.progress(res)
        if p is None:
            self.plot_lbl.configure(text='The plotter has no G-code loaded.')
            return
        text = (f'Plotter: {p["name"]} line {p["received"]:,} of {p["total"]:,} ({p["fraction"]:.0%}), '
                f'{p["state"] or p["machine"]}, {nice_time(p["remaining_s"])} left')
        self.plot_lbl.configure(text=text)
        mine = self.result['files'].get('gcode') if self.result else None
        if mine and os.path.basename(mine) == os.path.basename(p['name']):
            self.sim.follow(p['received'], text)

    # ================================================================== helpers
    def _info(self, parts):
        self.info.configure(state='normal')
        self.info.delete('1.0', 'end')
        for text, tag in parts:
            self.info.insert('end', text, tag)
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
        if img is None:
            canvas.create_text(cw / 2, ch / 2, text=note or '', fill='#888', font=('Segoe UI', 11))
            return
        k, w, h = fit_size(img.width, img.height, cw - 20, ch - 30)     # room for the note below
        small = img.resize((w, h), Image.Resampling.BOX if k < 1 else Image.Resampling.NEAREST)
        self._imgs[key] = ImageTk.PhotoImage(small)
        x0, y0 = (cw - w) / 2, (ch - 20 - h) / 2
        canvas.create_rectangle(x0 + 3, y0 + 3, x0 + w + 3, y0 + h + 3, fill='#bbbbbb', outline='')  # shadow
        canvas.create_image(x0, y0, image=self._imgs[key], anchor='nw')
        if note:
            canvas.create_text(cw - 8, ch - 4, anchor='se', fill='#666', text=note, font=FONT)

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
        self.status.configure(text=f'Preset "{name}" loaded')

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
        self.status.configure(text=f'Preset "{name}" saved')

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

    # ================================================================== picture
    def _browse_image(self):
        p = filedialog.askopenfilename(filetypes=[('Pictures', '*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp'),
                                                  ('All files', '*.*')])
        if p:
            self._open_picture(p)

    def _open_picture(self, path):
        if self.busy:
            self.status.configure(text='Wait until the current job is finished (or Cancel it), '
                                       'then open the picture.')
            return
        try:
            self.photo_raw = core.load_photo(path)
        except Exception as e:
            messagebox.showerror('Could not open the picture', str(e))
            return
        self.v['image'].set(path)
        self._remember(path)
        self.prep = dict(core.PREP_DEFAULTS, strokes=[])
        self.mask = None
        self.comp = None
        self.reexp_btn.configure(state='disabled')
        self.pv['cutout'].set(False)
        for k in TONE_KEYS:
            self.pv[k].set(core.PREP_DEFAULTS[k])
        self._orient()
        self._reset_history()
        self.sim.clear()
        self.pic_label.configure(text=f'{os.path.basename(path)}  '
                                      f'({self.photo_raw.width} x {self.photo_raw.height})')
        self.views.select(self.cv_pic)
        self.status.configure(text='Picture loaded. Crop it and cut out the background (Picture tab).')

    def _blank_page(self):
        """Open a white picture with the paper's shape and pick a pattern-art style."""
        try:
            s = self._settings()
        except ValueError as e:
            self.status.configure(text=f'Blank page: {e}')
            return
        folder = os.path.join(HOME, '.tsp_gui_blank')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f'blank page {s["paper"]} {s["orientation"]}.png')
        core.blank_page(s).save(path)
        self._open_picture(path)
        if self.v['image'].get() == path:
            if not s['line_style'].startswith('art_'):
                self.v['line_style'].set(to_label('line_style', 'art_spirograph'))
            self.status.configure(text='Blank page: pick an "Art:" line style in the Drawing tab; '
                                       'Stipples sets how intricate it is.')

    def _orient(self):
        """Apply rotate/mirror to the loaded photo and redo everything that depends on it."""
        self.pic_gen += 1
        self.photo_full = core.orient(self.photo_raw, self.prep['rotate'], self.prep['flip'])
        self.photo_small = core.shrink(self.photo_full, 1000)
        self._prep_changed()

    def _turn(self, angle, flip=False):
        if self.photo_raw is None:
            return
        if flip:
            self.prep['flip'] = not self.prep['flip']
        else:
            self.prep['rotate'] = core.next_rotation(self.prep['rotate'], self.prep['flip'], angle)
        # crop, box, strokes and cut-out belong to the old orientation
        self.prep.update(crop=None, box=None, strokes=[], faces=[])
        self.mask = None
        self.pv['cutout'].set(False)
        self._orient()
        self._checkpoint()

    def _clear_strokes(self):
        self.prep['strokes'] = []
        self._prep_changed()
        self._checkpoint()

    def _auto_crop(self):
        """Crop to the paper's shape round the largest face (head and shoulders), or else round
        the cut-out subject or the Subject box."""
        if self.photo_small is None:
            return
        try:
            aspect = core.drawing_aspect(self._settings())
        except ValueError as e:
            self.status.configure(text=f'Auto-crop: {e}')
            return
        if self.faces_gen != self.pic_gen or not self.prep['faces']:
            self.faces_gen = self.pic_gen
            self.prep['faces'] = core.find_faces(self.photo_small)
        box, face, what = None, False, ''
        if self.prep['faces']:
            box, face, what = self.prep['faces'][0], True, 'the face'
        elif self.mask is not None and self.pv['cutout'].get():
            box, what = core.mask_box(self.mask), 'the cut-out subject'
        if box is None and self.prep['box']:
            box, what = self.prep['box'], 'the Subject box'
        if box is None:
            why = core.face_detector_status()
            self.status.configure(text='Auto-crop: no face found' + (f' ({why})' if why else '')
                                  + '. Cut out the background or drag a Subject box first.')
            return
        W, H = self.photo_small.size
        self.prep['crop'] = core.auto_crop(box, W, H, aspect, face=face)
        self._prep_changed()
        self._checkpoint()
        self.status.configure(text=f'Cropped round {what} to the shape of the paper. '
                                   'Drag a new crop to change it, or Reset crop.')

    def _reset_crop(self):
        self.prep['crop'] = None
        self._prep_changed()
        self._checkpoint()

    def _prep_changed(self):
        if self.photo_small is None:
            return
        if self.pv['face_detail'].get() and self.faces_gen != self.pic_gen:
            self.faces_gen = self.pic_gen
            self.prep['faces'] = core.find_faces(self.photo_small)
            n = len(self.prep['faces'])
            why = core.face_detector_status()
            self.status.configure(text=why or (f'Face-aware detail: {n} face{"" if n == 1 else "s"} found.'
                                               if n else 'Face-aware detail: no face found in this picture.'))
        try:
            snap = self._prep_snapshot()
            self.prepared_small = core.prepare(self.photo_small, snap, self.mask)
            self.detail_small = core.prepare_detail(self.photo_small, snap)
            self.region_small = core.prepare_region(self.photo_small, snap)
            self.prepared_rgb_small = (core.prepare_rgb(self.photo_small, snap, self.mask)
                                       if self.v['pens'].get().strip() else None)
        except Exception as e:
            self.status.configure(text=f'Picture: {e}')
            return
        self._draw_picture()
        self._draw_dots()
        self._schedule_quick()

    def _drawing_changed(self):
        self._draw_dots()
        self._schedule_quick()

    # ---------------------------------------------------------------- editor canvas
    def _draw_picture(self):
        """The editor: picture (removed background pale red), strokes, subject box and crop."""
        c = self.cv_pic
        c.delete('all')
        if self.photo_small is None:
            self._disp = None
            self._show(c, None, 'pic', 'Open a picture (button at the top left)')
            return
        cw, ch = canvas_size(c)
        img = self._picture_with_cutout()
        _, w, h = fit_size(img.width, img.height, cw - 20, ch - 20)
        self._imgs['pic'] = ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS))
        x0, y0 = (cw - w) / 2, (ch - h) / 2
        self._disp = (x0, y0, w, h)
        c.create_image(x0, y0, image=self._imgs['pic'], anchor='nw')
        self._draw_strokes(c)
        if self.prep['box']:
            bx = self._to_canvas(self.prep['box'])
            c.create_rectangle(*bx, outline='#0057b7', width=2)
            c.create_text(min(bx[0], bx[2]) + 4, min(bx[1], bx[3]) + 4, anchor='nw', text='subject',
                          fill='#0057b7', font=FONT)
        if self.prep['crop']:
            cx = self._to_canvas(self.prep['crop'])
            c.create_rectangle(*cx, outline='#ffcc00', width=3, dash=(6, 4))
            c.create_text(min(cx[0], cx[2]) + 4, max(cx[1], cx[3]) - 4, anchor='sw', text='crop',
                          fill='#ffcc00', font=BOLD)

    def _picture_with_cutout(self):
        """The small picture, with the removed background tinted pale red when the cut-out is on."""
        img = self.photo_small
        if self.mask is not None and self.pv['cutout'].get():
            m = core.mask_image(self.mask, img.size)
            pale = Image.blend(img, Image.new('RGB', img.size, (255, 120, 120)), 0.65)
            img = Image.composite(img, pale, m)
        return img

    def _draw_strokes(self, c):
        x0, y0, w, h = self._disp
        if self.pv['face_detail'].get():
            for box in self.prep.get('faces', []):
                c.create_oval(*self._to_canvas(box), outline='#8e24aa', width=2, dash=(4, 3))
        for kind, rad, pts in self.prep['strokes']:
            col = STROKE_COLOURS.get(kind, '#d0021b')
            width = max(2, rad * max(w, h) * 2)
            xy = []
            for x, y in pts:
                xy += [x0 + x * w, y0 + y * h]
            if len(pts) >= 2:
                c.create_line(*xy, fill=col, width=width, capstyle='round', joinstyle='round')
            else:   # a single click: a dot
                r = width / 2
                c.create_oval(xy[0] - r, xy[1] - r, xy[0] + r, xy[1] + r, fill=col, outline='')

    def _to_canvas(self, box):
        """Box in picture fractions -> canvas coordinates (inverse of _to_img)."""
        x0, y0, w, h = self._disp
        return x0 + box[0] * w, y0 + box[1] * h, x0 + box[2] * w, y0 + box[3] * h

    def _to_img(self, ev):
        """Mouse position -> picture fractions (clamped to 0..1), None without a picture."""
        if not self._disp:
            return None
        x0, y0, w, h = self._disp
        return (min(max((ev.x - x0) / w, 0.0), 1.0), min(max((ev.y - y0) / h, 0.0), 1.0))

    def _mouse_down(self, ev):
        p = self._to_img(ev)
        if p is None:
            return
        t = self.tool.get()
        if t in ('crop', 'box'):
            self._drag = (t, p)
        else:
            self.prep['strokes'].append((t, self.brush.get() / 200.0, [p]))
            self._drag = ('stroke', p)
        self._draw_picture()

    def _mouse_move(self, ev):
        if not self._drag:
            return
        p = self._to_img(ev)
        if p is None:
            return
        kind, start = self._drag
        if kind in ('crop', 'box'):
            self.prep[kind] = (start[0], start[1], p[0], p[1])
        else:
            self.prep['strokes'][-1][2].append(p)
        self._draw_picture()

    def _mouse_up(self, ev):
        if not self._drag:
            return
        kind, start = self._drag
        self._drag = None
        self.after_idle(self._checkpoint)
        p = self._to_img(ev)
        if kind in ('crop', 'box'):
            if p is not None:
                self.prep[kind] = (start[0], start[1], p[0], p[1])
            b = self.prep[kind]
            if b is None or abs(b[2] - b[0]) < MIN_BOX or abs(b[3] - b[1]) < MIN_BOX:
                self.prep[kind] = None     # a click, not a drag
            else:   # store with the top-left corner first
                self.prep[kind] = (min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3]))
            if kind == 'crop':
                self._prep_changed()
            else:
                self._draw_picture()
                self.status.configure(text='Subject box set. Press "Cut out background".')
        else:
            if p is not None and self.prep['strokes'] and self.prep['strokes'][-1][2][-1] != p:
                self.prep['strokes'][-1][2].append(p)
                self._draw_picture()
            last = self.prep['strokes'][-1][0] if self.prep['strokes'] else None
            if last == core.REGION_KIND:
                self._prep_changed()
                self.status.configure(text='Second-style area painted. Choose the "Second style" in the '
                                           'Drawing tab; see the Quick preview.')
            elif last in core.DETAIL_FACTORS:
                self._prep_changed()               # detail brushes apply at once
                self.status.configure(text='Detail stroke added. See "What the dots see".')
            else:
                self.status.configure(text='Stroke added. Press "Cut out background" to apply it.')

    # ---------------------------------------------------------------- cut-out
    def _cutout(self, ai=False):
        if self.photo_full is None or self.busy:
            return
        if not ai and self.prep['box'] is None and not [st for st in self.prep['strokes']
                                                         if st[0] in ('keep', 'remove')]:
            messagebox.showinfo('Cut out', 'Choose the "Subject" tool and drag a box around the subject first.')
            return
        self._set_busy(self.cut_btn, self.go_btn)
        self.status.configure(text='Cutting out the background ... (a few seconds)')
        img, box, strokes = self.photo_full, self.prep['box'], self._prep_snapshot()['strokes']
        gen = self.pic_gen

        def work():
            try:
                m = core.compute_mask_ai(img) if ai else core.compute_mask(img, box, strokes)
                self.q.put(('mask', (gen, m)))
            except Exception as e:
                self.q.put(('mask_err', (gen, str(e))))
        threading.Thread(target=work, daemon=True).start()

    # ================================================================== previews
    def _draw_dots(self):
        if self.prepared_small is None:
            self._show(self.cv_dots, None, 'dots', 'Open a picture first')
            return
        try:
            img = core.density_view(self.prepared_small, self._settings(), detail_map=self.detail_small)
        except Exception as e:
            self._show(self.cv_dots, None, 'dots', f'No dots view: {e}')
            return
        self._show(self.cv_dots, img, 'dots', 'Black = most dots, white = no dots')

    def _schedule_quick(self):
        """A setting changed: a draft preview almost at once (it keeps up with a slider being
        dragged), then the proper quick preview once things are quiet."""
        self.quick_job += 1
        for key, delay, level in (('draft', DRAFT_DELAY_MS, 'draft'), ('quick', QUICK_DELAY_MS, True)):
            if self.preview_after.get(key) is not None:
                self.after_cancel(self.preview_after[key])
            self.preview_after[key] = self.after(delay, lambda k=key, lv=level: self._run_quick(k, lv))

    def _run_quick(self, key='quick', level=True):
        self.preview_after[key] = None
        if self.prepared_small is None:
            return
        try:
            s = self._settings()
        except ValueError:
            return
        job, gray, dmap, rmap = self.quick_job, self.prepared_small, self.detail_small, self.region_small
        rgb = self.prepared_rgb_small if s['pens'].strip() else None
        if self.preview_stop.get(key) is not None:
            self.preview_stop[key].set()              # the older preview is out of date: stop it
        stop = self.preview_stop[key] = threading.Event()

        def work():
            try:
                if rgb is not None:
                    img, n = core.quick_colour_image(rgb, s, stop, level, dmap, region_map=rmap)
                else:
                    img, n = core.quick_image(gray, s, stop, level, dmap, region_map=rmap)
                self.q.put(('quick', (job, img, n, key)))
            except core.Cancelled:
                pass
            except Exception as e:
                self.q.put(('quick', (job, None, str(e), key)))
        threading.Thread(target=work, daemon=True).start()

    def _quick_arrived(self, job, img, n, key):
        """Show a preview unless it is out of date: a draft never replaces the proper preview
        of the same or a newer change."""
        if job != self.quick_job or (key == 'draft' and self.quick_shown == (job, 'quick')):
            return                                   # settings changed since, or already better
        self.quick_shown = (job, key)
        self.quick = (img, n, key)
        self._draw_quick()

    def _draw_quick(self):
        if self.quick is None:
            self._show(self.cv_quick, None, 'quick', 'The quick preview appears here')
            return
        img, n, key = self.quick
        if img is None:
            self._show(self.cv_quick, None, 'quick', f'No quick preview: {n}')
        elif key == 'draft':
            self._show(self.cv_quick, img, 'quick', f'Draft with {n:,} dots while you adjust ...')
        else:
            self._show(self.cv_quick, img, 'quick',
                       f'Rough preview with {n:,} dots on the paper - Generate makes the real one')

    # ------------------------------------------------------------------ variants (39)
    def _variants_view(self, parent):
        box = ttk.Frame(parent)
        top = ttk.Frame(box, padding=(4, 4))
        top.pack(fill='x')
        ttk.Label(top, text='Compare').pack(side='left')
        self.var_kind = tk.StringVar(value=core.VARIANT_KINDS['style'])
        ttk.Combobox(top, textvariable=self.var_kind, values=list(core.VARIANT_KINDS.values()),
                     state='readonly', width=18).pack(side='left', padx=4)
        ttk.Button(top, text='Make variants', command=self._make_variants).pack(side='left')
        self.var_lbl = ttk.Label(top, foreground='#666')
        self.var_lbl.pack(side='left', padx=8)
        self.cv_var = tk.Canvas(box, background='#e8e8e8', highlightthickness=0, cursor='hand2')
        self.cv_var.pack(fill='both', expand=True)
        self.cv_var.bind('<Configure>', lambda e: self._draw_variants())
        self.cv_var.bind('<ButtonPress-1>', self._variant_click)
        self.var_job, self.var_items, self.var_cells, self.var_stop = 0, [], [], None
        return box

    def _variant_caption(self, field, value):
        if field == 'gamma':
            return f'gamma {value:g}'
        names = {v: k for k, v in LABELLED[field].items()}
        return names.get(value, str(value))

    def _make_variants(self):
        if self.prepared_small is None:
            self.var_lbl.configure(text='Open a picture first')
            return
        try:
            s = self._settings()
            kind = next(k for k, v in core.VARIANT_KINDS.items() if v == self.var_kind.get())
            todo = core.variants(s, kind)
        except (ValueError, StopIteration) as e:
            self.var_lbl.configure(text=str(e))
            return
        if self.var_stop is not None:
            self.var_stop.set()
        stop = self.var_stop = threading.Event()
        self.var_job += 1
        job, gray, dmap, rmap = self.var_job, self.prepared_small, self.detail_small, self.region_small
        self.var_items = [{'field': f, 'value': val, 'caption': self._variant_caption(f, val),
                           'img': None, 'note': 'working ...'} for f, val, _ in todo]
        self.var_lbl.configure(text=f'Making {len(todo)} previews on {VARIANT_THREADS} threads ...')
        self.var_t0 = time.time()
        self._draw_variants()

        def one(i, vs):
            if stop.is_set():
                return
            try:
                img, n = core.quick_image(gray, vs, stop, True, dmap, region_map=rmap)
                self.q.put(('variant', (job, i, img, f'{n:,} dots')))
            except core.Cancelled:
                pass
            except Exception as e:
                self.q.put(('variant', (job, i, None, str(e))))

        def work():
            with ThreadPoolExecutor(VARIANT_THREADS) as ex:
                for i, (_, _, vs) in enumerate(todo):
                    ex.submit(one, i, vs)
        threading.Thread(target=work, daemon=True).start()

    def _variant_arrived(self, job, i, img, note):
        if job != self.var_job:
            return
        self.var_items[i].update(img=img, note=note)
        if all(it['img'] is not None or it['note'] != 'working ...' for it in self.var_items):
            self.var_lbl.configure(text=f'{len(self.var_items)} previews in '
                                        f'{nice_time(time.time() - self.var_t0)}. Click one to use it.')
        self._draw_variants()

    def _draw_variants(self):
        c = self.cv_var
        c.delete('all')
        self.var_cells = []
        n = len(self.var_items)
        W, H = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        if not n:
            c.create_text(W // 2, H // 2, fill='#777', width=W - 40, text=(
                'Pick what to compare and press "Make variants": quick previews side by side. '
                'Click one to use its setting.'))
            return
        cols = min(n, max(1, round((n * W / H) ** 0.5)))
        rows = -(-n // cols)
        cw, ch = W / cols, H / rows
        try:
            s = self._settings()
            current = {f: s.get(f) for f in ('line_style', 'gamma', 'smooth')}
        except ValueError:
            current = {}
        for i, it in enumerate(self.var_items):
            x0, y0 = (i % cols) * cw, (i // cols) * ch
            self.var_cells.append((x0, y0, x0 + cw, y0 + ch))
            if current.get(it['field']) == it['value']:
                c.create_rectangle(x0 + 2, y0 + 2, x0 + cw - 2, y0 + ch - 2, outline='#2a6fdb', width=3)
            short = it['caption'].split(' (')[0]
            c.create_text(x0 + cw / 2, y0 + ch - 17, text=f'{short}\n{it["note"]}', fill='#333',
                          justify='center', width=cw - 8)
            img = it['img']
            if img is None:
                continue
            k = min((cw - 12) / img.width, (ch - 42) / img.height)
            if k <= 0:
                continue
            small = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))),
                               Image.Resampling.LANCZOS)
            self._imgs[f'var{i}'] = ImageTk.PhotoImage(small)
            c.create_image(x0 + cw / 2, y0 + (ch - 34) / 2, image=self._imgs[f'var{i}'])

    def _variant_click(self, ev):
        for i, (x0, y0, x1, y1) in enumerate(self.var_cells):
            if x0 <= ev.x < x1 and y0 <= ev.y < y1:
                it = self.var_items[i]
                f, val = it['field'], it['value']
                self.v[f].set(self._variant_caption(f, val) if f in LABELLED else f'{val:g}')
                self.status.configure(text=f'Using {it["caption"]}')
                self._draw_variants()
                return

    def _draw_result(self):
        if self.result is None:
            self._show(self.cv_result, None, 'result', 'The finished drawing appears here after Generate')
        else:
            r = self.result
            if r.get('colour_preview') is not None:
                self._show(self.cv_result, r['colour_preview'], 'result',
                           'All pens mixed. Each pen has its own _preview.png and G-code file')
                return
            img = core.mark_jumps(r['preview_image'], r['jump_segments'], 10,
                                  self.result_settings['pen_mm'])
            self._show(self.cv_result, img, 'result',
                       'Long jumps in red. Open the _preview.png at 100% to judge the real line density')

    def _ba_drag(self, ev):
        if self._ba_box is None:
            return
        x0, w = self._ba_box
        self.ba_split = min(max((ev.x - x0) / max(w, 1), 0.0), 1.0)
        self._draw_ba()

    def _draw_ba(self):
        """Before / after: the picture left of the divider, the drawing at its real pen width
        right of it (drag on the view to move the divider)."""
        c = self.cv_ba
        c.delete('all')
        self._ba_box = None
        ba = self.result.get('before_after') if self.result else None
        if not ba:
            self._show(c, None, 'ba', 'After Generate: drag across the picture to compare it with the drawing')
            return
        before, after = ba
        cw, ch = canvas_size(c)
        _, w, h = fit_size(before.width, before.height, cw - 20, ch - 40)
        x = int(round(self.ba_split * before.width))
        img = after.copy()
        img.paste(before.crop((0, 0, x, before.height)), (0, 0))
        self._imgs['ba'] = ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS))
        x0, y0 = (cw - w) / 2, 10
        self._ba_box = (x0, w)
        c.create_image(x0, y0, image=self._imgs['ba'], anchor='nw')
        sx = x0 + self.ba_split * w
        c.create_line(sx, y0, sx, y0 + h, fill='#0057b7', width=2)
        c.create_text(x0 + 6, y0 + 6, anchor='nw', text='picture', fill='#0057b7', font=BOLD)
        c.create_text(x0 + w - 6, y0 + 6, anchor='ne', text='drawing, real pen width', fill='#0057b7', font=BOLD)
        c.create_text(cw / 2, y0 + h + 14, text='Drag across the view to move the divider. Same size as on '
                      'the paper; the grey of the drawing is what the pen gives.', fill='#666', font=FONT)

    def _paper_changed(self):
        self._draw_board()
        self._schedule_quick()

    # ================================================================== generate
    def _start(self):
        if self.busy:
            return
        if self.photo_full is None:
            messagebox.showerror('No picture', 'Open a picture first.')
            return
        s = self._checked_settings()
        if s is None:
            return
        self.save_problem = save_settings(s)
        prep, mask, photo =self._prep_snapshot(), self.mask, self.photo_full
        self.cancel.clear()
        self._set_busy(self.go_btn, self.reexp_btn)
        self.stop_btn.configure(state='normal')
        self.bar['value'] = 0
        self.eta.configure(text='')
        self.t_start = time.time()
        self.title(f'{TITLE} - working ...')

        def work():
            try:
                gray = core.prepare(photo, prep, mask)
                args = dict(log=lambda m: self.q.put(('log', m)),
                            detail_map=core.prepare_detail(photo, prep),
                            region_map=core.prepare_region(photo, prep))
                prog = lambda f, t: self.q.put(('prog', (f, t)))   # noqa: E731
                if s['pens'].strip():                  # colour layers: one line per pen
                    rgb = core.prepare_rgb(photo, prep, mask)
                    comps = core.compute_layers(rgb, s, prog, self.cancel, **args)
                    self.q.put(('prog', (0.98, 'Writing files ...')))
                    r = core.export_layers(comps, s, prep, gray)
                    r['comps'], r['prepared_rgb'] = comps, rgb
                    r['before_after'] = before_after_colour(r, s, rgb)
                    comp = comps[0]
                else:
                    comp = core.compute(gray, s, prog, self.cancel, **args)
                    self.q.put(('prog', (0.98, 'Writing files ...')))
                    r = core.export(comp, s, prep, gray)
                    r['before_after'] = before_after(r, s, gray)
                r['prepared_gray'] = gray
                self.q.put(('done', (r, s, comp, prep)))
            except core.Cancelled:
                self.q.put(('cancelled', None))
            except Exception as e:
                self.q.put(('error', f'{e}\n\n{traceback.format_exc()}'))
        threading.Thread(target=work, daemon=True).start()

    def _checked_settings(self):
        """Settings for Generate, or None after telling the user what is wrong with them."""
        try:
            s = self._settings()
            problems = core.check_settings(s)
            if not problems:
                core.output_dirs(s)        # fail now, not after minutes of computing
        except ValueError as e:
            problems = [str(e)]
        if problems:
            messagebox.showerror('Check the settings', '\n'.join(problems))
            return None
        return s

    def _reexport(self):
        if self.comp is None or self.busy:
            return
        s = self._checked_settings()
        if s is None:
            return
        try:
            old = self.result or {}
            if self.comp_layers:                  # a colour drawing: every pen again
                r = core.export_layers(self.comp_layers, s, self.comp_prep)
                r['comps'] = self.comp_layers
                if old.get('prepared_rgb') is not None:
                    r['prepared_rgb'] = old['prepared_rgb']
                    r['before_after'] = before_after_colour(r, s, old['prepared_rgb'])
            else:
                r = core.export(self.comp, s, self.comp_prep)
            gray = old.get('prepared_gray')
            if gray is not None:
                r['prepared_gray'] = gray
                if not self.comp_layers:
                    r['before_after'] = before_after(r, s, gray)
        except Exception as e:
            messagebox.showerror('Re-export', str(e))
            return
        changed = [k for k, v in self.comp['compute_settings'].items() if s.get(k) != v]
        self._finished(r, s, self.comp, self.comp_prep, reexport=True, changed=changed)

    def _poll(self):
        try:
            while True:
                try:
                    kind, data = self.q.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle(kind, data)
                except Exception:
                    # never let one bad message stop the window from updating
                    traceback.print_exc()
                    self._idle()
                    self.status.configure(text=f'Internal error while handling "{kind}" - see the console')
        finally:
            self.after(POLL_MS, self._poll)

    def _handle(self, kind, data):
        """One message from a worker thread (see the `work` functions)."""
        if kind == 'prog':
            self._show_progress(*data)
        elif kind == 'log':
            self.status.configure(text=data)
        elif kind == 'done':
            self._finished(*data)
        elif kind == 'cancelled':
            self._job_stopped('Cancelled')
            self.bar['value'] = 0
            self.eta.configure(text='')
        elif kind == 'error':
            self._job_stopped('Error')
            messagebox.showerror('Error', data[:1500])
        elif kind in ('mask', 'mask_err'):
            self._cutout_done(kind, *data)
        elif kind == 'quick':
            self._quick_arrived(*data)
        elif kind == 'variant':
            self._variant_arrived(*data)
        elif kind == 'call':
            data[0](data[1])

    def _show_progress(self, f, text):
        self.bar['value'] = f * BAR_MAX
        self.status.configure(text=text)
        elapsed = time.time() - self.t_start
        left = f' - about {nice_time(elapsed / f - elapsed)} left' if f > 0.08 else ''   # early guesses jump
        self.eta.configure(text=f'{f * 100:.0f} %{left}')

    def _cutout_done(self, kind, gen, payload):
        """Result of a cut-out worker: kind 'mask' (payload = mask) or 'mask_err' (payload = message)."""
        self._idle()
        self.cut_btn.configure(state='normal')
        if gen != self.pic_gen:
            self.status.configure(text='Cut-out discarded: the picture changed while it was running. '
                                       'Press Cut out again.')
        elif kind == 'mask_err':
            self.status.configure(text='Cut-out failed.')
            messagebox.showerror('Cut out', payload)
        else:
            self.mask = payload
            self._checkpoint()
            if self.pv['cutout'].get():
                self._prep_changed()
            else:
                self.pv['cutout'].set(True)      # redraws via its trace
            self.status.configure(text='Background cut out. Check the pale red areas; fix them '
                                       'with Keep / Remove strokes and cut out again.')

    def _job_stopped(self, status):
        """Generate ended without a result."""
        self._idle()
        self.status.configure(text=status)
        self.title(TITLE)

    def _set_busy(self, *buttons):
        """A background job starts: no other job until _idle, and these buttons are off."""
        self.busy = True
        for button in buttons:
            button.configure(state='disabled')

    def _idle(self):
        self.busy = False
        self.go_btn.configure(state='normal')
        self.stop_btn.configure(state='disabled')
        if self.comp is not None:
            self.reexp_btn.configure(state='normal')

    def _finished(self, r, s, comp, prep, reexport=False, changed=()):
        self.comp, self.comp_prep, self.result, self.result_settings = comp, prep, r, s
        self.comp_layers = r.get('comps')
        self._idle()
        self.bar['value'] = BAR_MAX
        info = r['info']
        if reexport:
            self.status.configure(text='Re-exported with the current paper, placement and machine settings')
        else:
            self.status.configure(text=f'Done in {nice_time(time.time() - self.t_start)}'
                                  + (f'. {self.save_problem}' if getattr(self, 'save_problem', '') else ''))
            self.eta.configure(text='100 %')
            self._notify_done()
        self._info(result_report(r, s, changed))
        self._to_gallery(r, prep)
        self.send_btn.configure(state='normal' if 'gcode' in r['files'] else 'disabled')
        self.sim.load(r['P_paper'], r['P_work'], r['paper'],
                      s['feed'] if r['feeds'] is None else r['feeds'], s['accel'], s['jdev'],
                      core.gcode_line_numbers(r['P_work'], s))
        self._draw_result()
        self._draw_ba()
        self._draw_board()
        self.views.select(self.cv_board if info['area_errors'] else self.cv_result)
        if info['area_errors']:
            messagebox.showwarning('Outside the drawing area', '\n\n'.join(info['area_errors']))

    # ================================================================== suggestion
    def _suggest(self):
        try:
            s = self._settings()
        except ValueError as e:
            self.status.configure(text=f'Suggest: {e}')
            return
        aspect = (self.prepared_small.width / self.prepared_small.height) if self.prepared_small else 1.0
        n = core.suggest_stipples(s, aspect)
        self.v['stipples'].set(str(n))
        self._sync_stip_scale()
        self.suggest_lbl.configure(text=f'{n:,} for {s["paper"]}, {s["pen_mm"]} mm pen')

    def _auto_tune(self):
        """Try contrast and white cutoff values in the background and apply the best pair."""
        if self.prepared_small is None or self.busy:
            return
        try:
            s = self._settings()
        except ValueError as e:
            self.status.configure(text=f'Auto-tune: {e}')
            return
        gray, dmap, rmap = self.prepared_small, self.detail_small, self.region_small
        self.tune_btn.configure(state='disabled')
        self.status.configure(text='Auto-tune: trying contrast and white cutoff values ...')
        prog = lambda f, t: self.q.put(('log', t))      # noqa: E731
        self._in_background(lambda: core.auto_tune(gray, s, progress=prog, detail_map=dmap,
                                                    region_map=rmap), self._tuned)

    def _tuned(self, res):
        self.tune_btn.configure(state='normal')
        if isinstance(res, Exception):
            self.status.configure(text=f'Auto-tune: {res}')
            return
        best, table = res
        before = next((sc for sc, g, c in table if abs(g - self._settings()['gamma']) < 1e-9
                       and abs(c - self._settings()['white_cutoff']) < 1e-9), None)
        self.v['gamma'].set(f'{best["gamma"]:g}')
        self.v['white_cutoff'].set(f'{best["white_cutoff"]:g}')
        gain = f' (tone error {before:.3f} -> {table[0][0]:.3f})' if before is not None else ''
        self.status.configure(text=f'Auto-tune: contrast {best["gamma"]:g}, white cutoff '
                                   f'{best["white_cutoff"]:g}{gain}. Undo puts the old values back.')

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

    # ------------------------------------------------------------------ tab: history
    def _tab_history(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text='History')
        ttk.Label(f, text='Every change, oldest first. Click a step to go back (or forward) to it.',
                  foreground='#777', wraplength=360).pack(anchor='w')
        box = ttk.Frame(f)
        box.pack(fill='both', expand=True, pady=(4, 0))
        self.hist_list = tk.Listbox(box, activestyle='none', font=FONT, exportselection=False)
        sb = ttk.Scrollbar(box, command=self.hist_list.yview)
        self.hist_list.configure(yscrollcommand=sb.set)
        self.hist_list.pack(side='left', fill='both', expand=True)
        sb.pack(side='left', fill='y')
        self.hist_list.bind('<<ListboxSelect>>', lambda e: self._history_jump())

    def _history_panel(self):
        if not hasattr(self, 'hist_list') or not hasattr(self, 'history'):
            return
        lb = self.hist_list
        lb.delete(0, 'end')
        steps = self.history.timeline()
        cur = next(i for i, (_, current) in enumerate(steps) if current)
        for i, (label, _) in enumerate(steps):
            lb.insert('end', f'{i + 1:>3}. {label}')
            if i > cur:
                lb.itemconfigure(i, foreground='#999')      # undone steps (redo)
        lb.selection_clear(0, 'end')
        lb.selection_set(cur)
        lb.see(cur)

    def _history_jump(self):
        sel = self.hist_list.curselection()
        if not sel or self.busy:
            return
        self._flush()
        state = self.history.jump(sel[0])
        if state is not None:
            self._restore(state, f'Went to step {sel[0] + 1}')

    # ------------------------------------------------------------------ tab: gallery
    def _tab_gallery(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text='Gallery')
        self.gal_tab = f
        ttk.Label(f, text='Past drawings, newest first. Pick one to bring its settings back.',
                  foreground='#777', wraplength=360).pack(anchor='w')
        box = ttk.Frame(f)
        box.pack(fill='both', expand=True, pady=(4, 0))
        self.gal_list = tk.Listbox(box, activestyle='none', font=FONT, exportselection=False, height=8)
        sb = ttk.Scrollbar(box, command=self.gal_list.yview)
        self.gal_list.configure(yscrollcommand=sb.set)
        self.gal_list.pack(side='left', fill='both', expand=True)
        sb.pack(side='left', fill='y')
        self.gal_list.bind('<<ListboxSelect>>', lambda e: self._gallery_show())
        self.gal_thumb = ttk.Label(f)
        self.gal_thumb.pack(pady=(6, 0))
        self.gal_text = ttk.Label(f, foreground='#555', wraplength=360, justify='left')
        self.gal_text.pack(anchor='w')
        row = ttk.Frame(f)
        row.pack(fill='x', pady=(4, 0))
        ttk.Button(row, text='Use these settings', command=lambda: self._gallery_use(False)).pack(side='left')
        ttk.Button(row, text='Open picture too', command=lambda: self._gallery_use(True)).pack(side='left', padx=4)
        row2 = ttk.Frame(f)
        row2.pack(fill='x', pady=(4, 0))
        ttk.Button(row2, text='Show files', command=self._gallery_files).pack(side='left')
        ttk.Button(row2, text='Remove', command=self._gallery_remove).pack(side='left', padx=4)
        self.gal_entries = []
        nb.bind('<<NotebookTabChanged>>', lambda e: self._gallery_refresh()
                if nb.select() == str(self.gal_tab) else None, add='+')

    def _to_gallery(self, r, prep):
        """Keep the drawing in the gallery (only when its G-code was written)."""
        files = r.get('files', {})
        if 'gcode' not in files or 'preview' not in files:
            return
        name = os.path.splitext(os.path.basename(self.v['image'].get()))[0] or 'drawing'
        try:
            gallery.add(GALLERY, name, files['preview'], {k: var.get() for k, var in self.v.items()},
                        prep, r.get('info'), files)
        except Exception as e:
            self.status.configure(text=f'{self.status.cget("text")}. Not added to the gallery: {e}')
        self._gallery_refresh()

    def _gallery_refresh(self):
        if not hasattr(self, 'gal_list'):
            return
        keep = self._gallery_selected()
        self.gal_entries = gallery.entries(GALLERY)
        self.gal_list.delete(0, 'end')
        for e in self.gal_entries:
            self.gal_list.insert('end', gallery.describe(e))
        ids = [e['id'] for e in self.gal_entries]
        if keep is not None and keep['id'] in ids:
            self.gal_list.selection_set(ids.index(keep['id']))
        self._gallery_show()

    def _gallery_selected(self):
        sel = self.gal_list.curselection() if hasattr(self, 'gal_list') else ()
        return self.gal_entries[sel[0]] if sel and sel[0] < len(self.gal_entries) else None

    def _gallery_show(self):
        e = self._gallery_selected()
        if e is None:
            self.gal_thumb.configure(image='')
            self.gal_text.configure(text='' if self.gal_entries else 'Nothing yet: every Generate adds a drawing here.')
            return
        try:
            self._imgs['gal'] = ImageTk.PhotoImage(Image.open(e['thumb']))
            self.gal_thumb.configure(image=self._imgs['gal'])
        except Exception:
            self.gal_thumb.configure(image='')
        info, v = e.get('info', {}), e['v']
        lines = [f'Picture: {v.get("image", "?")}',
                 f'{v.get("line_style", "")}, {info.get("stipples", v.get("stipples", "?"))} dots, '
                 f'{v.get("paper", "")} {v.get("orientation", "")}, pen {v.get("pen_mm", "?")} mm',
                 f'Line {info.get("line_length_m", "?")} m, about {info.get("estimated_plot_min", "?")} min, '
                 f'drawing {info.get("drawing_size_mm", "?")} mm']
        if info.get('area_errors'):
            lines.append('Was outside the drawing area (no G-code).')
        self.gal_text.configure(text='\n'.join(lines))

    def _gallery_use(self, with_picture):
        e = self._gallery_selected()
        if e is None or self.busy:
            return
        self._flush()
        if with_picture:
            pic = e['v'].get('image', '')
            if not os.path.isfile(pic):
                messagebox.showerror('Gallery', f'The picture is not there any more:\n{pic}')
                return
            if pic != self.v['image'].get() or self.photo_raw is None:
                self._open_picture(pic)
                if self.v['image'].get() != pic:
                    return
            prep = gallery.prep_from_entry(e, self._prep_snapshot())
            had_cutout = bool(prep.get('cutout'))
            prep['cutout'] = False                      # the cut-out mask is not stored
            mask = None
        else:
            prep, mask, had_cutout = self._prep_snapshot(), self.mask, False
        keep = ('image', 'out_dir', 'gcode_dir')
        v = {k: var.get() for k, var in self.v.items()}
        v.update({k: val for k, val in e['v'].items() if k in v and k not in keep})
        word = f'Settings from the gallery ({e.get("name", "")})'
        if had_cutout:
            word += '. Make the cut-out again in the Picture tab if you want it.'
        self._restore({'v': v, 'prep': prep, 'mask': Ref(mask)}, word)
        self.history.record(self._state(), f'gallery: {e.get("name", "")}')
        self._undo_buttons()

    def _gallery_files(self):
        e = self._gallery_selected()
        if e is None:
            return
        path = e.get('files', {}).get('gcode') or e.get('files', {}).get('preview') or ''
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            messagebox.showinfo('Gallery', f'The files are not there any more:\n{folder}')
            return
        os.startfile(folder)

    def _gallery_remove(self):
        e = self._gallery_selected()
        if e is None or not messagebox.askyesno('Gallery', f'Remove "{gallery.describe(e)}" from the '
                                                'gallery? The drawing files stay where they are.'):
            return
        gallery.remove(GALLERY, e['id'])
        self._gallery_refresh()

    def _flush(self):
        if self._undo_after is not None:
            self.after_cancel(self._undo_after)
            self._record()

    def _reset_history(self):
        if self._undo_after is not None:
            self.after_cancel(self._undo_after)
            self._undo_after = None
        self.history.reset(self._state())
        self._undo_buttons()

    def _undo_buttons(self):
        self.undo_btn.configure(state='normal' if self.history.can_undo() else 'disabled')
        self.redo_btn.configure(state='normal' if self.history.can_redo() else 'disabled')
        self._history_panel()

    def _undo(self):
        if self.busy:
            return
        self._flush()
        self._restore(self.history.undo(), 'Undone')

    def _redo(self):
        if self.busy:
            return
        self._flush()
        self._restore(self.history.redo(), 'Redone')

    def _restore(self, state, word):
        if state is None:
            return
        for k, val in state['v'].items():
            if self.v[k].get() != val:
                self.v[k].set(val)
        self._sync_stip_scale()
        prep = dict(state['prep'])
        for k, var in self.pv.items():
            if var.get() != prep[k]:
                var.set(prep.pop(k))
            else:
                prep.pop(k)
        turned = (prep['rotate'], prep['flip']) != (self.prep['rotate'], self.prep['flip'])
        prep['strokes'] = [(kind, rad, list(pts)) for kind, rad, pts in prep['strokes']]
        self.prep, self.mask = prep, state['mask'].obj
        if turned and self.photo_raw is not None:
            self._orient()
        else:
            self._prep_changed()
        self._draw_picture()
        if self._undo_after is not None:            # the restore itself is not a new step
            self.after_cancel(self._undo_after)
            self._undo_after = None
        self._undo_buttons()
        self.status.configure(text=word)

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
        self.status.configure(text=f'Project saved: {os.path.basename(path)}')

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

    # ================================================================== keys and theme
    def _bind_keys(self):
        def key(seq, fn):
            self.bind_all(seq, lambda e: (fn(), 'break')[1])
        key('<Control-o>', self._browse_image)
        key('<Control-O>', self._open_project)          # Ctrl+Shift+O
        key('<Control-s>', self._save_project)
        for seq in ('<Control-g>', '<F5>'):
            key(seq, self._start)
        key('<Control-e>', self._reexport)
        key('<Control-t>', self._auto_tune)
        self.bind_all('<Escape>', lambda e: self.cancel.set() if self.busy else None)
        for i, tab in enumerate(self.views.tabs()[:9]):
            self.bind_all(f'<Control-Key-{i + 1}>', lambda e, tab=tab: self.views.select(tab))

    def _show_keys(self):
        messagebox.showinfo('Keyboard shortcuts',
                            '\n'.join(f'{k:<20}{what}' for k, what in SHORTCUTS)
                            + '\n\nFiles: drop a picture or .tspart project on the window.')

    def _canvases(self):
        return [self.cv_pic, self.cv_dots, self.cv_quick, self.cv_result, self.cv_board, self.cv_ba]

    def _apply_theme(self, dark, save=False):
        """Dark mode: the clam theme in dark colours; light mode: back to the normal theme."""
        st = ttk.Style(self)
        if dark:
            d = DARK
            st.theme_use('clam')
            st.configure('.', background=d['bg'], foreground=d['fg'], fieldbackground=d['field'],
                         bordercolor=d['panel'], lightcolor=d['bg'], darkcolor=d['panel'],
                         troughcolor=d['panel'], selectbackground=d['select'],
                         selectforeground=d['fg'], insertcolor=d['fg'])
            st.configure('TEntry', fieldbackground=d['field'], foreground=d['fg'])
            st.map('TCombobox', fieldbackground=[('readonly', d['field'])],
                   foreground=[('readonly', d['fg'])], background=[('readonly', d['bg'])])
            st.configure('TButton', background=d['field'])
            st.map('TButton', background=[('active', d['select']), ('disabled', d['bg'])],
                   foreground=[('disabled', d['muted'])])
            st.configure('TNotebook', background=d['panel'])
            st.configure('TNotebook.Tab', background=d['panel'], foreground=d['muted'])
            st.map('TNotebook.Tab', background=[('selected', d['bg'])],
                   foreground=[('selected', d['fg'])])
            st.map('TCheckbutton', background=[('active', d['bg'])])
            st.map('TRadiobutton', background=[('active', d['bg'])])
            st.configure('Accent.TButton', foreground=d['accent'])
            self.option_add('*TCombobox*Listbox.background', d['field'])
            self.option_add('*TCombobox*Listbox.foreground', d['fg'])
            for c in self._canvases():
                c.configure(background=d['board'] if c is self.cv_board else d['canvas'])
            for _, cv in self._forms:
                cv.configure(background=d['bg'])
            self.info.configure(background=d['panel'], foreground=d['fg'], insertbackground=d['fg'])
            self.recent_menu.configure(background=d['field'], foreground=d['fg'])
        else:
            st.theme_use(self._light['theme'])
            st.configure('Accent.TButton', foreground='#0b4a8b')
            for c, bg in self._light['canvas'].items():
                c.configure(background=bg)
            for _, cv in self._forms:
                cv.configure(background=self._light['form'])
            self.info.configure(background=self._light['info'], foreground='black')
            self.recent_menu.configure(background='SystemMenu', foreground='SystemMenuText')
        self.sim.set_dark(dark) if hasattr(self.sim, 'set_dark') else None
        if save:
            self.ui = {**self.ui, 'theme': 'dark' if dark else 'light'}
            ui_prefs.save(self.ui)

    # ================================================================== recent files, drop
    def _remember(self, path):
        self.ui = ui_prefs.add_recent(self.ui, path)
        ui_prefs.save(self.ui)

    def _fill_recent(self):
        m = self.recent_menu
        m.delete(0, 'end')
        recent = [p for p in self.ui['recent'] if os.path.isfile(p)]
        if not recent:
            m.add_command(label='(nothing yet)', state='disabled')
        for p in recent:
            m.add_command(label=os.path.basename(p) + '   ' + os.path.dirname(p),
                          command=lambda p=p: self._open_any(p))
        if recent:
            m.add_separator()
            m.add_command(label='Clear the list', command=self._clear_recent)

    def _clear_recent(self):
        self.ui = {**self.ui, 'recent': []}
        ui_prefs.save(self.ui)

    def _open_any(self, path):
        """Open a picture or a .tspart project, whichever the file is."""
        kind = ui_prefs.kind_of(path)
        if not os.path.isfile(path):
            messagebox.showerror('Open', f'The file is not there any more:\n{path}')
        elif kind == 'project':
            self._open_project(path)
        elif kind == 'picture':
            self._open_picture(path)
        else:
            self.status.configure(text=f'Not a picture or project: {os.path.basename(path)}')

    def _dropped(self, paths):
        """Files dropped on the window: open the first picture or project among them."""
        usable = [p for p in paths if ui_prefs.kind_of(p)]
        if not usable:
            self.status.configure(text='Drop a picture (png, jpg, ...) or a .tspart project.')
            return
        self._open_any(usable[0])

    # ================================================================== board diagram
    def _set_safe_label(self, paper_inside, s):
        """The always-visible plot safety line under Generate: the paper placement now, and the
        exported line when there is one."""
        if self.result is not None:
            errors = self.result['info']['area_errors']
            if errors:
                self.safe_lbl.configure(text='NOT SAFE: the last export leaves the drawing area '
                                             '(no G-code written).', foreground=ERR_COLOUR)
                return
        if paper_inside:
            self.safe_lbl.configure(text='Safe to plot: the paper is inside the firmware drawing area.',
                                    foreground=OK_COLOUR)
        else:
            self.safe_lbl.configure(text='Paper sticks out of the drawing area: a line near its edge '
                                         'would be refused. Move or shrink it.', foreground=WARN_COLOUR)

    def _draw_board(self):
        """To-scale sketch in machine coordinates (0,0 = left motor): motors, firmware drawing
        area, paper, home and, after Generate, the exported line."""
        c = self.cv_board
        c.delete('all')
        cw, ch = canvas_size(c)
        try:
            s = self._settings()
            pw, ph = core.paper_size(s)
            mc = MachineConfig.from_settings(s)
            if mc.problems():
                raise ValueError(mc.problems()[0])
            m28, m29 = mc.m28, mc.m29
        except Exception as e:
            c.create_text(cw / 2, ch / 2, text=f'Check the number fields\n{e}', fill=ERR_COLOUR,
                          justify='center')
            self.safe_lbl.configure(text=f'Cannot check plot safety: {e}', foreground=ERR_COLOUR)
            return
        px0 = s['paper_center_x'] - pw / 2 + m28 / 2      # paper top-left corner
        py0 = s['paper_top_y'] + m29
        bottom = max(py0 + ph, m29, s['area_y_max']) + 40
        k = min((cw - 60) / m28, (ch - 50) / bottom)
        ox, oy = (cw - m28 * k) / 2, 25

        def P(x, y):     # machine mm -> canvas px
            return ox + x * k, oy + y * k

        x_lo, x_hi = mc.x_range
        ymax = s['area_y_max']
        c.create_rectangle(*P(x_lo, s['area_y_min']), *P(x_hi, ymax), fill='#ffffff', outline='#9a9a9a',
                           dash=(4, 3))
        c.create_rectangle(*P(x_lo, s['area_y_min']), *P(x_hi, s['tension_y']), fill='#fde9cf', outline='')
        c.create_text(*P(m28 / 2, (s['area_y_min'] + s['tension_y']) / 2),
                      text='steep belts - motors may skip', fill=WARN_COLOUR, font=FONT)
        c.create_text(*P(x_lo + 4, ymax - 4), anchor='sw', text='firmware drawing area', fill='#777', font=FONT)
        c.create_line(*P(0, 0), *P(m28, 0), fill='#bbb')
        for mx in (0, m28):     # the motors
            x, y = P(mx, 0)
            c.create_rectangle(x - 7, y - 7, x + 7, y + 7, fill='#444', outline='')
        inside = mc.inside(px0, py0, px0 + pw, py0 + ph)
        self._set_safe_label(inside, s)
        col = OK_COLOUR if inside else ERR_COLOUR
        c.create_rectangle(*P(px0, py0), *P(px0 + pw, py0 + ph), fill='#ffffff', outline=col, width=2)
        c.create_text(*P(px0 + pw / 2, py0 + ph + 4), anchor='n', text=f'paper {pw:.0f} x {ph:.0f} mm',
                      fill=col, font=FONT)
        if self.result is not None:
            if any(self.result_settings.get(key) != s[key] for key in PLACEMENT_KEYS):
                c.create_text(cw / 2, 6, anchor='n', fill=WARN_COLOUR, font=BOLD,
                              text='Changed since the last export - press Re-export to apply '
                                   '(the line shows the current G-code)')
            self._draw_board_line(c, P, m28, m29)
        hx, hy = P(m28 / 2, m29)
        c.create_line(hx - 9, hy, hx + 9, hy, fill='#0057b7', width=2)
        c.create_line(hx, hy - 9, hx, hy + 9, fill='#0057b7', width=2)
        c.create_text(hx + 12, hy - 10, anchor='w', text='home (0,0)', fill='#0057b7', font=FONT)
        if not inside:
            c.create_text(cw / 2, ch - 8, anchor='s', fill=ERR_COLOUR, font=('Segoe UI', 10, 'bold'),
                          text='The paper reaches outside the drawing area')

    def _draw_board_line(self, c, to_canvas, m28, m29):
        """The last exported line (thinned out) and its start point."""
        W = self.result['P_work']
        step = max(1, len(W) // BOARD_LINE_POINTS)
        pts = []
        for x, y in W[::step]:
            pts += to_canvas(x + m28 / 2, y + m29)
        if len(pts) >= 4:
            c.create_line(*pts, fill='#333', width=1)
        sx, sy = to_canvas(W[0, 0] + m28 / 2, W[0, 1] + m29)
        c.create_oval(sx - 5, sy - 5, sx + 5, sy + 5, fill='#1b9e3a', outline='')
        c.create_text(sx + 8, sy, anchor='w', text='start', fill='#1b9e3a', font=FONT)


if __name__ == '__main__':
    App().mainloop()
