"""gui/look.py - part of the TSP art window (tsp_gui.App): Keys, theme and look, step bar, result cards, zoom, start screen, window, recent files, board diagram.

Module-level names of tsp_gui (settings files, labels, dialogs, constants) are used as
G.<name>: G is the running tsp_gui module, set by tsp_gui when it imports this file, so
tests that patch tsp_gui.CONFIG and friends see the same values here."""
import os
import tkinter as tk
from tkinter import filedialog, ttk
from tkinter import messagebox as _messagebox
import tsp_core as core
from gui import ui_prefs
from gui.translate import T
from engine.machine import GRBL_KEYS, MachineConfig, grbl_differences

G = None


class LookMixin:
    """Keys, theme and look, step bar, result cards, zoom, start screen, window, recent files, board diagram."""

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

    def _set_language(self, lang):
        """Remember the language; it applies at the next start (every label is made then)."""
        if lang == self.ui.get('language', 'en'):
            return
        self.ui = {**self.ui, 'language': lang}
        ui_prefs.save(self.ui)
        _messagebox.showinfo('Language / Język', 'Restart the tool to switch the language.\n'
                                                 'Uruchom narzędzie ponownie, aby zmienić język.')

    def _show_keys(self):
        G.messagebox.showinfo('Keyboard shortcuts',
                            '\n'.join(f'{T(k):<20}{T(what)}' for k, what in G.SHORTCUTS)
                            + '\n\n' + T('Files: drop a picture or .tspart project on the window.'))

    def _canvases(self):
        return [self.cv_pic, self.cv_dots, self.cv_quick, self.cv_result, self.cv_board, self.cv_ba]

    # ================================================================== look (ideas 6, 10)
    def _style(self, p):
        """The ttk styles in palette p: one clam theme for light and dark."""
        st = ttk.Style(self)
        st.theme_use('clam')
        st.configure('.', background=p['bg'], foreground=p['fg'], fieldbackground=p['field'],
                     bordercolor=p['border'], lightcolor=p['bg'], darkcolor=p['bg'], troughcolor=p['panel'],
                     selectbackground=p['select'], selectforeground=p['fg'], insertcolor=p['fg'],
                     focuscolor=p['accent'], font=G.FONT)
        st.configure('TButton', background=p['field'], lightcolor=p['field'], darkcolor=p['field'],
                     bordercolor=p['border'], padding=(8, 3))
        st.map('TButton', background=[('disabled', p['bg']), ('pressed', p['select']), ('active', p['hover'])],
               lightcolor=[('active', p['hover'])], darkcolor=[('active', p['hover'])],
               foreground=[('disabled', p['muted'])])
        st.configure('Accent.TButton', background=p['accent'], foreground=p['accent_fg'],
                     lightcolor=p['accent'], darkcolor=p['accent'], bordercolor=p['accent'],
                     font=('Segoe UI', 10, 'bold'), padding=(8, 7))
        st.map('Accent.TButton',
               background=[('disabled', p['panel']), ('pressed', p['accent_down']), ('active', p['accent_hover'])],
               lightcolor=[('disabled', p['panel']), ('active', p['accent_hover'])],
               darkcolor=[('disabled', p['panel']), ('active', p['accent_hover'])],
               bordercolor=[('disabled', p['border'])], foreground=[('disabled', p['muted'])])
        st.configure('Link.TButton', background=p['bg'], lightcolor=p['bg'], darkcolor=p['bg'],
                     bordercolor=p['bg'], foreground=p['heading'], padding=(2, 1), anchor='w')
        st.map('Link.TButton', background=[('active', p['hover'])], lightcolor=[('active', p['hover'])],
               darkcolor=[('active', p['hover'])], bordercolor=[('active', p['hover'])])
        st.configure('TMenubutton', background=p['field'], arrowcolor=p['fg'], padding=(6, 3))
        st.map('TMenubutton', background=[('active', p['hover'])])
        st.configure('TEntry', fieldbackground=p['field'], foreground=p['fg'], padding=(4, 2),
                     lightcolor=p['field'], darkcolor=p['field'])
        st.map('TEntry', fieldbackground=[('disabled', p['bg'])], foreground=[('disabled', p['muted'])],
               bordercolor=[('focus', p['accent'])], lightcolor=[('focus', p['accent'])])
        st.configure('TCombobox', background=p['field'], arrowcolor=p['fg'], padding=(4, 2),
                     lightcolor=p['field'], darkcolor=p['field'])
        st.map('TCombobox', fieldbackground=[('readonly', p['field']), ('disabled', p['bg'])],
               foreground=[('readonly', p['fg']), ('disabled', p['muted'])],
               background=[('active', p['hover']), ('readonly', p['field'])],
               selectbackground=[('readonly', p['field'])], selectforeground=[('readonly', p['fg'])],
               bordercolor=[('focus', p['accent'])], arrowcolor=[('disabled', p['muted'])])
        for w in ('TCheckbutton', 'TRadiobutton'):
            st.configure(w, indicatorbackground=p['field'], indicatorforeground=p['accent'],
                         upperbordercolor=p['border'], lowerbordercolor=p['border'], indicatormargin=(0, 0, 6, 0))
            st.map(w, background=[('active', p['bg'])],
                   indicatorbackground=[('pressed', p['hover']), ('disabled', p['bg'])],
                   indicatorforeground=[('disabled', p['muted'])])
        st.configure('Horizontal.TScale', background=p['accent'], troughcolor=p['panel'],
                     bordercolor=p['border'], lightcolor=p['accent'], darkcolor=p['accent'],
                     sliderlength=12, gripsize=0, arrowsize=14)
        st.map('Horizontal.TScale', background=[('active', p['accent_hover'])])
        st.configure('TNotebook', background=p['bg'], bordercolor=p['border'], tabmargins=(0, 4, 0, 0))
        st.configure('TNotebook.Tab', background=p['panel'], foreground=p['muted'], padding=(7, 3),
                     bordercolor=p['border'], lightcolor=p['panel'])
        st.map('TNotebook.Tab', background=[('selected', p['bg']), ('active', p['hover'])],
               foreground=[('selected', p['fg'])], lightcolor=[('selected', p['accent'])])
        st.configure('Horizontal.TProgressbar', background=p['accent'], troughcolor=p['panel'],
                     bordercolor=p['panel'], lightcolor=p['accent'], darkcolor=p['accent'], thickness=8)
        for o in ('Vertical', 'Horizontal'):
            st.configure(f'{o}.TScrollbar', background=p['panel'], troughcolor=p['bg'], bordercolor=p['bg'],
                         arrowcolor=p['muted'], lightcolor=p['panel'], darkcolor=p['panel'])
            st.map(f'{o}.TScrollbar', background=[('active', p['hover'])])
        st.configure('TPanedwindow', background=p['panel'])
        st.configure('Sash', sashthickness=6, gripcount=0, background=p['panel'], lightcolor=p['panel'],
                     bordercolor=p['panel'])
        st.configure('TSeparator', background=p['border'])
        st.configure('Hint.TLabel', foreground=p['muted'])
        st.configure('Section.TLabel', foreground=p['heading'], font=('Segoe UI', 10, 'bold'))
        st.configure('Title.TLabel', font=('Segoe UI', 15, 'bold'))
        st.configure('Status.TFrame', background=p['panel'])
        st.configure('Status.TLabel', background=p['panel'], foreground=p['muted'])
        self.option_add('*TCombobox*Listbox.background', p['field'])
        self.option_add('*TCombobox*Listbox.foreground', p['fg'])
        self.option_add('*TCombobox*Listbox.selectBackground', p['select'])
        self.option_add('*TCombobox*Listbox.selectForeground', p['fg'])

    def _apply_theme(self, dark, save=False):
        """Light or dark look: the ttk styles, then the plain tk widgets by hand."""
        self.pal = p = G.DARK if dark else G.LIGHT
        self._style(p)
        self.configure(background=p['bg'])
        for c in self._canvases():
            c.configure(background=p['board'] if c is self.cv_board else p['canvas'])
        for _, cv in self._forms:
            cv.configure(background=p['bg'])
        self.info.configure(background=p['info'], foreground=p['fg'], insertbackground=p['fg'])
        for tag in ('err', 'warn', 'ok'):
            self.info.tag_configure(tag, foreground=p[tag])
        for lb in (self.hist_list, self.gal_list):
            lb.configure(background=p['field'], foreground=p['fg'], selectbackground=p['select'],
                         selectforeground=p['fg'], highlightthickness=1, highlightbackground=p['border'],
                         highlightcolor=p['accent'], borderwidth=0)
        for m in self._all_menus:
            m.configure(background=p['field'], foreground=p['fg'], activebackground=p['select'],
                        activeforeground=p['fg'])
        self.step_bar.configure(background=p['bg'])
        for w in self.step_bar.winfo_children():
            w.configure(background=p['bg'], foreground=p['muted'])
        self.card_row.configure(background=p['bg'])
        self.palette.configure(background=p['bg'])
        self._steps_last = None
        self._refresh_bars()
        self._palette_refresh()
        self._update_cards()
        if hasattr(self.sim, 'set_dark'):
            self.sim.set_dark(dark)
        self._history_panel()
        for redraw in (self._draw_picture, self._draw_dots, self._draw_quick, self._draw_result,
                       self._draw_ba, self._draw_board):
            redraw()
        if save:
            self.ui = {**self.ui, 'theme': 'dark' if dark else 'light'}
            ui_prefs.save(self.ui)

    def _palette_refresh(self):
        """Mark the chosen mouse tool in the palette and name it below."""
        p, cur = self.pal, self.tool.get()
        for val, (lab, colour) in self.pal_items.items():
            lab.configure(background=colour or p['field'], foreground='#ffffff' if colour else p['fg'],
                          highlightbackground=p['accent'] if val == cur else p['bg'],
                          highlightcolor=p['accent'] if val == cur else p['bg'])
        self.tool_lbl.configure(text=next((t for v, _, _, t in G.TOOLS if v == cur), ''))

    # ================================================================== step bar, status line (2, 8)
    def _steps_done(self):
        seen = self._seen_tabs
        r = self.result
        return {'picture': self.photo_small is not None,
                'drawing': str(self.tab_frames['drawing']) in seen or r is not None,
                'paper': self._safe_state[0] == 'ok' and (str(self.tab_frames['paper']) in seen or r is not None),
                'generate': r is not None and not r['info']['area_errors'],
                'send': self._sent_ok}

    def _step_go(self, key):
        """Click on a step: show its settings tab and the view that goes with it."""
        tab, view = {'picture': ('picture', self.cv_pic), 'drawing': ('drawing', self.cv_quick),
                     'paper': ('paper', self.cv_board), 'generate': (None, self.cv_result),
                     'send': ('output', self.cv_result)}[key]
        if tab:
            self.tabs.select(self.tab_frames[tab])
        self.views.select(view)
        if key == 'generate':
            self.go_btn.focus_set()

    def _refresh_bars(self):
        """Step bar and status line; cheap when nothing changed (called from _poll)."""
        done = self._steps_done()
        cur = next((k for k, _ in G.STEPS if not done[k]), None)
        state = (tuple(done.values()), cur, id(self.pal))
        if state != self._steps_last:
            self._steps_last = state
            p = self.pal
            for key, text in G.STEPS:
                lab = self.step_items[key]
                if key == cur:
                    lab.configure(text=T(text), background=p['accent'], foreground=p['accent_fg'], font=G.BOLD)
                elif done[key]:
                    lab.configure(text='✓ ' + T(text), background=p['bg'], foreground=p['heading'], font=G.FONT)
                else:
                    lab.configure(text=T(text), background=p['bg'], foreground=p['muted'], font=G.FONT)
        v = self.v
        try:
            style = v['line_style'].get().split('(')[0].strip()
            left = (T('{paper} {orientation}  ·  margin {margin} mm  ·  {style}  ·  {dots} dots').format(
                paper=v['paper'].get(), orientation=T(v['orientation'].get()), margin=v['margin'].get(),
                style=style, dots=v['stipples'].get())
                + (T('  ·  pens: {pens}').format(pens=v['pens'].get()) if v['pens'].get().strip() else ''))
        except tk.TclError:
            left = ''
        mid = (T('Working ... {p}').format(p=f'{self.bar["value"] / G.BAR_MAX:.0%}') if self.busy else T('Ready'))
        status = (left, mid, self._link)
        if status != self._status_last:
            self._status_last = status
            self.sb_left.configure(text=left)
            self.sb_mid.configure(text=mid)
            self.sb_link.configure(text=self._link)

    def _set_link(self, res):
        """Remember what the last talk with CNCjs gave, for the status line."""
        self._link = T('CNCjs: no answer' if isinstance(res, Exception) else 'CNCjs: connected (read-only)')

    def _show_steps_help(self):
        G.messagebox.showinfo('Getting started', '\n'.join(T(line) for line in (
            '1  Picture: open a picture (or drop it on the window), crop it, cut out the background.',
            '2  Drawing: pick a line style and dots; watch the quick preview.',
            '3  Paper: paper size, margin and where it hangs on the board.',
            '4  Generate (F5): computes the line and writes the G-code.',
            '5  Send: copy the G-code to the plotter (Output tab).',
            '', 'The bar under the menu shows where you are: click a step to go there.')))

    # ================================================================== result cards (idea 7)
    def _update_cards(self):
        p = self.pal
        r = self.result
        if r is not None:
            info = r['info']
            vals = {'time': f'{info["estimated_plot_min"]} min', 'line': f'{info["line_length_m"]} m',
                    'jumps': f'{info["long_jumps"]}'}
        else:
            vals = {'time': '—', 'line': '—', 'jumps': '—'}
        kind = self._safe_state[0]
        vals['board'] = {'ok': '✓ Safe', 'warn': '! Check', 'err': '✗ Not safe'}[kind]
        for key, (box, t, v) in self.cards.items():
            if key == 'board':
                bg, fg = p[kind + '_bg'], p[kind]
            else:
                bg, fg = p['field'], p['fg']
            box.configure(background=bg, highlightbackground=p['border'])
            t.configure(background=bg, foreground=p['muted'] if key != 'board' else fg)
            v.configure(background=bg, foreground=fg, text=T(vals[key]))

    # ================================================================== zoom and pan (idea 9)
    def _zoomable(self):
        return (self.cv_dots, self.cv_quick, self.cv_result)

    def _zoom_target(self, canvas):
        if canvas is not None:
            return canvas
        cur = self.views.select()
        return next((c for c in self._zoomable() if str(c) == cur), None)

    def _redraw_shown(self, canvas):
        if canvas in self._shown:
            self._show(canvas, *self._shown[canvas])

    def _zoom_by(self, k, canvas=None, at=None):
        """Zoom the view by k; at = (fx, fy) image fraction that stays where it is."""
        c = self._zoom_target(canvas)
        if c is None:
            self.status.configure(text='Zoom works on the Dots, Preview and Result views.')
            return
        z, fx, fy = self._zoom.get(c, (1.0, 0.5, 0.5))
        nz = min(max(z * k, 1.0), G.ZOOM_MAX)
        if at is not None and nz != z:
            fx = at[0] + (fx - at[0]) * z / nz
            fy = at[1] + (fy - at[1]) * z / nz
        self._zoom[c] = (nz, fx, fy)
        self._redraw_shown(c)

    def _zoom_fit(self, canvas):
        c = self._zoom_target(canvas)
        if c is not None:
            self._zoom.pop(c, None)
            self._redraw_shown(c)

    def _to_fraction(self, c, x, y):
        """Canvas point -> image fraction (0..1) in the zoomed view, or None."""
        v = self._view.get(c)
        if v is None:
            return None
        x0, y0, w, h, ix, iy, vw, vh, iw, ih = v
        return (ix + (x - x0) / w * vw) / iw, (iy + (y - y0) / h * vh) / ih

    def _wheel_zoom(self, c, e):
        self._zoom_by(G.ZOOM_STEP if e.delta > 0 else 1 / G.ZOOM_STEP, c, self._to_fraction(c, e.x, e.y))

    def _pan_start(self, c, e):
        z, fx, fy = self._zoom.get(c, (1.0, 0.5, 0.5))
        self._pan = (c, e.x, e.y, fx, fy) if z > 1 else None

    def _pan_move(self, c, e):
        if not self._pan or self._pan[0] is not c or c not in self._view:
            return
        _, sx, sy, fx, fy = self._pan
        x0, y0, w, h, ix, iy, vw, vh, iw, ih = self._view[c]
        z = self._zoom[c][0]
        self._zoom[c] = (z, fx - (e.x - sx) / w * vw / iw, fy - (e.y - sy) / h * vh / ih)
        self._redraw_shown(c)

    # ================================================================== start screen (idea 12)
    def _start_screen(self):
        f = ttk.Frame(self.cv_pic, padding=24)
        ttk.Label(f, text='Start a drawing', style='Title.TLabel').pack(anchor='w')
        ttk.Label(f, text='Open a photo, or start from a blank page for the pattern-art styles.',
                  style='Hint.TLabel').pack(anchor='w', pady=(2, 12))
        row = ttk.Frame(f)
        row.pack(anchor='w')
        ttk.Button(row, text='Open picture...', style='Accent.TButton', command=self._browse_image).pack(side='left')
        ttk.Button(row, text='Blank page', command=self._blank_page).pack(side='left', padx=6, fill='y')
        ttk.Button(row, text='Open project...', command=self._open_project).pack(side='left', fill='y')
        ttk.Label(f, text='Recent', style='Section.TLabel').pack(anchor='w', pady=(16, 2))
        self.start_recent = ttk.Frame(f)
        self.start_recent.pack(anchor='w', fill='x')
        ttk.Label(f, text='Tip: drop a picture or a .tspart project anywhere on this window.',
                  style='Hint.TLabel').pack(anchor='w', pady=(14, 0))
        self.start_frame = f
        self._start_recent_shown = None

    def _fill_start_recent(self):
        recent = tuple(p for p in self.ui['recent'] if os.path.isfile(p))[:G.START_RECENT]
        if recent == self._start_recent_shown:
            return
        self._start_recent_shown = recent
        for w in self.start_recent.winfo_children():
            w.destroy()
        if not recent:
            ttk.Label(self.start_recent, text=T('(nothing yet)'), style='Hint.TLabel').pack(anchor='w')
        for p in recent:
            ttk.Button(self.start_recent, text=f'{os.path.basename(p)}    {os.path.dirname(p)}',
                       style='Link.TButton', command=lambda p=p: self._open_any(p)).pack(anchor='w', fill='x')

    # ================================================================== window (idea 11)
    def _reset_layout(self):
        self.body.sashpos(0, self.left_width)
        self.ui = {**self.ui, 'sash': 0}
        ui_prefs.save(self.ui)

    def _window_prefs(self):
        zoomed = self.state() == 'zoomed'
        ui = {**self.ui, 'zoomed': zoomed, 'sash': int(self.body.sashpos(0))}
        if not zoomed and self.state() == 'normal':
            ui['geometry'] = self.geometry()
        return ui

    def _close(self):
        """Remember the window size, place and panel width, then close."""
        try:
            self.ui = self._window_prefs()
            ui_prefs.save(self.ui)
        except tk.TclError:
            pass
        self.destroy()

    # ================================================================== recent files, drop
    def _remember(self, path):
        self.ui = ui_prefs.add_recent(self.ui, path)
        ui_prefs.save(self.ui)

    def _fill_recent(self):
        m = self.recent_menu
        m.delete(0, 'end')
        recent = [p for p in self.ui['recent'] if os.path.isfile(p)]
        if not recent:
            m.add_command(label=T('(nothing yet)'), state='disabled')
        for p in recent:
            m.add_command(label=os.path.basename(p) + '   ' + os.path.dirname(p),
                          command=lambda p=p: self._open_any(p))
        if recent:
            m.add_separator()
            m.add_command(label=T('Clear the list'), command=self._clear_recent)

    def _clear_recent(self):
        self.ui = {**self.ui, 'recent': []}
        ui_prefs.save(self.ui)

    def _open_any(self, path):
        """Open a picture or a .tspart project, whichever the file is."""
        kind = ui_prefs.kind_of(path)
        if not os.path.isfile(path):
            G.messagebox.showerror('Open', f'The file is not there any more:\n{path}')
        elif kind == 'project':
            self._open_project(path)
        elif kind == 'picture':
            self._open_picture(path)
        else:
            self.status.configure(text=T('Not a picture or project: {name}').format(name=os.path.basename(path)))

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
                self._safe('err', 'NOT SAFE: the last export leaves the drawing area (no G-code written).')
                return
        if paper_inside:
            self._safe('ok', 'Safe to plot: the paper is inside the firmware drawing area.')
        else:
            self._safe('warn', 'Paper sticks out of the drawing area: a line near its edge '
                               'would be refused. Move or shrink it.')

    def _safe(self, kind, text):
        self._safe_state = (kind, text)
        self.safe_lbl.configure(text=text, foreground=self.pal[kind])
        self._update_cards()

    def _draw_board(self):
        """To-scale sketch in machine coordinates (0,0 = left motor): motors, firmware drawing
        area, paper, home and, after Generate, the exported line."""
        c = self.cv_board
        c.delete('all')
        cw, ch = G.canvas_size(c)
        try:
            s = self._settings()
            pw, ph = core.paper_size(s)
            mc = MachineConfig.from_settings(s)
            if mc.problems():
                raise ValueError(mc.problems()[0])
            m28, m29 = mc.m28, mc.m29
        except Exception as e:
            c.create_text(cw / 2, ch / 2, text=T('Check the number fields\n{e}').format(e=e), fill=G.ERR_COLOUR,
                          justify='center')
            self._safe('err', T('Cannot check plot safety: {e}').format(e=e))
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
                      text='steep belts - motors may skip', fill=G.WARN_COLOUR, font=G.FONT)
        c.create_text(*P(x_lo + 4, ymax - 4), anchor='sw', text='firmware drawing area', fill='#777', font=G.FONT)
        c.create_line(*P(0, 0), *P(m28, 0), fill='#bbb')
        for mx in (0, m28):     # the motors
            x, y = P(mx, 0)
            c.create_rectangle(x - 7, y - 7, x + 7, y + 7, fill='#444', outline='')
        inside = mc.inside(px0, py0, px0 + pw, py0 + ph)
        self._set_safe_label(inside, s)
        col = G.OK_COLOUR if inside else G.ERR_COLOUR
        c.create_rectangle(*P(px0, py0), *P(px0 + pw, py0 + ph), fill='#ffffff', outline=col, width=2)
        c.create_text(*P(px0 + pw / 2, py0 + ph + 4), anchor='n', text=T('paper {w} x {h} mm').format(w=f'{pw:.0f}', h=f'{ph:.0f}'),
                      fill=col, font=G.FONT)
        if self.result is not None:
            if any(self.result_settings.get(key) != s[key] for key in G.PLACEMENT_KEYS):
                c.create_text(cw / 2, 6, anchor='n', fill=G.WARN_COLOUR, font=G.BOLD,
                              text='Changed since the last export - press Re-export to apply '
                                   '(the line shows the current G-code)')
            self._draw_board_line(c, P, m28, m29)
        hx, hy = P(m28 / 2, m29)
        c.create_line(hx - 9, hy, hx + 9, hy, fill='#0057b7', width=2)
        c.create_line(hx, hy - 9, hx, hy + 9, fill='#0057b7', width=2)
        c.create_text(hx + 12, hy - 10, anchor='w', text='home (0,0)', fill='#0057b7', font=G.FONT)
        if not inside:
            c.create_text(cw / 2, ch - 8, anchor='s', fill=G.ERR_COLOUR, font=('Segoe UI', 10, 'bold'),
                          text='The paper reaches outside the drawing area')

    def _draw_board_line(self, c, to_canvas, m28, m29):
        """The last exported line (thinned out) and its start point."""
        W = self.result['P_work']
        step = max(1, len(W) // G.BOARD_LINE_POINTS)
        pts = []
        for x, y in W[::step]:
            pts += to_canvas(x + m28 / 2, y + m29)
        if len(pts) >= 4:
            c.create_line(*pts, fill='#333', width=1)
        sx, sy = to_canvas(W[0, 0] + m28 / 2, W[0, 1] + m29)
        c.create_oval(sx - 5, sy - 5, sx + 5, sy + 5, fill='#1b9e3a', outline='')
        c.create_text(sx + 8, sy, anchor='w', text='start', fill='#1b9e3a', font=G.FONT)
