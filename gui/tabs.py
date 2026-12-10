"""gui/tabs.py - part of the TSP art window (tsp_gui.App): The settings tabs (picture, drawing, paper and board, output) and the plotter settings.

Module-level names of tsp_gui (settings files, labels, dialogs, constants) are used as
G.<name>: G is the running tsp_gui module, set by tsp_gui when it imports this file, so
tests that patch tsp_gui.CONFIG and friends see the same values here."""
import os
import threading
import tkinter as tk
from tkinter import filedialog, ttk
from PIL import Image, ImageTk
from engine import cncjs
from gui import tips
import tsp_core as core
from gui.translate import T
from engine.machine import GRBL_KEYS, MachineConfig, grbl_differences

G = None


class TabsMixin:
    """The settings tabs (picture, drawing, paper and board, output) and the plotter settings."""

    # ------------------------------------------------------------------ tab: picture
    def _tab_picture(self, nb):
        f = self._form(nb, 'Picture')
        nb.add(f.outer, text='Picture')
        self.tab_frames['picture'] = f.outer
        self._section(f, 0, 'Turn')
        tf = ttk.Frame(f)
        tf.grid(row=1, column=0, columnspan=3, sticky='w')
        ttk.Button(tf, text='Rotate left', command=lambda: self._turn(90)).pack(side='left')
        ttk.Button(tf, text='Rotate right', command=lambda: self._turn(-90)).pack(side='left', padx=4)
        ttk.Button(tf, text='Mirror', command=lambda: self._turn(0, flip=True)).pack(side='left')
        ttk.Button(tf, text='Auto-crop', command=self._auto_crop).pack(side='left', padx=(12, 0))

        self._section(f, 2, 'Mouse tool on the picture')
        self.palette = tk.Frame(f)                   # the mouse tools as a palette (idea 3)
        self.palette.grid(row=3, column=0, columnspan=3, sticky='w', pady=(2, 0))
        self.pal_items = {}
        for val, glyph, colour, text in G.TOOLS:
            lab = tk.Label(self.palette, text=glyph, width=3, font=('Segoe UI Symbol', 11), cursor='hand2',
                           highlightthickness=2, borderwidth=0, pady=3)
            lab.pack(side='left', padx=(0, 3))
            lab.bind('<Button-1>', lambda e, v=val: self.tool.set(v))
            tips.Tooltip(lab, T(text) + '\n\n' + T(tips.TIPS.get('tool:' + val, '')))
            self.pal_items[val] = (lab, colour)
        self.tool_lbl = ttk.Label(f, text='', font=G.BOLD)
        self.tool_lbl.grid(row=5, column=0, columnspan=3, sticky='w', pady=(2, 2))
        self.tool.trace_add('write', lambda *_: self._palette_refresh())
        ttk.Checkbutton(f, text='Face-aware detail (more dots on faces it finds)',
                        variable=self.pv['face_detail']).grid(row=4, column=0, columnspan=3, sticky='w')
        self._slider(f, 7, 'Brush size', self.brush, 1, 10, 3.0)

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
                  style='Hint.TLabel').grid(row=12, column=0, columnspan=3, sticky='w', pady=(2, 0))

        self._section(f, 13, 'Tone')
        self._slider(f, 14, 'Soft edge', self.pv['soft'], 0, 100, core.PREP_DEFAULTS['soft'])
        self._slider(f, 15, 'Brightness', self.pv['brightness'], -50, 50, core.PREP_DEFAULTS['brightness'])
        self._slider(f, 16, 'Contrast', self.pv['contrast'], -50, 50, core.PREP_DEFAULTS['contrast'])
        self._slider(f, 17, 'Sharpen', self.pv['sharpen'], 0, 100, core.PREP_DEFAULTS['sharpen'])
        self._slider(f, 18, 'Black point %', self.pv['black'], 0, 50, core.PREP_DEFAULTS['black'])
        self._slider(f, 19, 'White point %', self.pv['white'], 50, 100, core.PREP_DEFAULTS['white'])

    # ------------------------------------------------------------------ tab: drawing
    def _tab_drawing(self, nb):
        f = self._form(nb, 'Drawing')
        nb.add(f.outer, text='Drawing')
        self.tab_frames['drawing'] = f.outer
        self._section(f, 0, 'Dots')
        self._row(f, 1, 'Pen width mm', 'pen_mm', 6)
        ttk.Label(f, text='Stipples').grid(row=2, column=0, sticky='w')
        self.stip_dv = tk.DoubleVar(value=float(core.DEFAULTS['stipples']))
        self._sync_stip_scale()
        stip = ttk.Scale(f, from_=5000, to=100000, variable=self.stip_dv, orient='horizontal', length=170,
                         command=self._stip_scale_moved)
        stip.grid(row=2, column=1, sticky='we')
        stip.bind('<Double-Button-1>', lambda ev: self.after_idle(lambda: (
            self.v['stipples'].set(str(core.DEFAULTS['stipples'])), self._sync_stip_scale())))
        e = ttk.Entry(f, textvariable=self.v['stipples'], width=7)
        e.grid(row=2, column=2, sticky='w', padx=4)
        e.bind('<FocusOut>', lambda ev: self._sync_stip_scale())
        e.bind('<Return>', lambda ev: self._sync_stip_scale())
        sf = ttk.Frame(f)
        sf.grid(row=3, column=0, columnspan=3, sticky='w')
        ttk.Button(sf, text='Suggest for this paper and pen', command=self._suggest).pack(side='left')
        self.tune_btn = ttk.Button(sf, text='Auto-tune tone', command=self._auto_tune)
        self.tune_btn.pack(side='left', padx=(6, 0))
        self.suggest_lbl = ttk.Label(sf, text='', style='Hint.TLabel')
        self.suggest_lbl.pack(side='left', padx=6)

        self._section(f, 4, 'Tone')
        ttk.Label(f, text='Tone curve').grid(row=10, column=0, sticky='w', pady=2)
        ttk.Combobox(f, textvariable=self.v['tone_model'], values=list(G.LABELLED['tone_model']),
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
            ttk.Combobox(f, textvariable=self.v[key], values=list(G.LABELLED[key]), state='readonly',
                         width=24).grid(row=12 + i + (i > 0), column=1, columnspan=2, sticky='w')
            if key == 'line_style':
                ttk.Button(f, text='Choose...', command=self._open_style_picker).grid(
                    row=12, column=3, sticky='w', padx=(4, 0))
        ttk.Label(f, text='Second style').grid(row=13, column=0, sticky='w', pady=2)
        ttk.Combobox(f, textvariable=self.v['line_style2'], values=list(G.LABELLED['line_style2']),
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
                  style='Hint.TLabel').grid(row=18, column=0, columnspan=3, sticky='w')

        self._section(f, 19, 'Colour layers')
        self._row(f, 20, 'Pens, in order', 'pens', 22)
        ttk.Label(f, text='Empty = one pen. e.g. "black, red, blue" or #rrggbb: one drawing and\n'
                          'G-code file per pen, lined up; swap the pen between files.',
                  style='Hint.TLabel').grid(row=21, column=0, columnspan=3, sticky='w')

    # ------------------------------------------------------------------ tab: paper & board
    def _tab_board(self, nb):
        f = self._form(nb, 'Paper')
        nb.add(f.outer, text='Paper & board')
        self.tab_frames['paper'] = f.outer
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
        ttk.Combobox(f, textvariable=self.v['border'], values=list(G.LABELLED['border']), state='readonly',
                     width=20).grid(row=6, column=1, columnspan=2, sticky='w')
        self._row(f, 7, 'Gap to border mm', 'border_gap', 7, 'frame hugs the picture')
        self._row(f, 8, 'Signature', 'signature', 20, 'in the same line, under the drawing')
        self._row(f, 9, 'Signature size mm', 'signature_size', 7)
        for r, (lab, key) in enumerate((('Signature letters', 'signature_font'), ('Signature place', 'signature_at'))):
            ttk.Label(f, text=lab).grid(row=10 + r, column=0, sticky='w', pady=2)
            ttk.Combobox(f, textvariable=self.v[key], values=list(G.LABELLED[key]), state='readonly',
                         width=20).grid(row=10 + r, column=1, columnspan=2, sticky='w')
        self.v['paper'].trace_add('write', lambda *_: self._update_paper_state())

        self._section(f, 12, 'Placement (G-code coordinates, home = 0,0)')
        self._row(f, 13, 'Paper centre X', 'paper_center_x', 7, '0 = under home')
        self._row(f, 14, 'Paper top edge Y', 'paper_top_y', 7, 'your translate: -37')

        self._section(f, 15, 'Machine')
        self._row(f, 16, '$28 motor spacing', 'm28', 7)
        self._row(f, 17, '$29 home below motors', 'm29', 7)
        self._row(f, 18, 'Area bottom (machine Y)', 'area_y_max', 7, 'firmware: 500')
        self._row(f, 19, 'Feed F mm/min', 'feed', 7)
        self._row(f, 20, 'Feed in darkest areas', 'feed_dark', 7, 'speed by area; = Feed: off')
        self._row(f, 21, '$120/$121 accel', 'accel', 7, 'time estimate')
        self._row(f, 22, '$11 junction dev.', 'jdev', 7, 'time estimate')
        ttk.Checkbutton(f, text='Pause at the start point to insert the pen (M0)',
                        variable=self.v['pause_before']).grid(row=23, column=0, columnspan=3, sticky='w')
        ttk.Checkbutton(f, text='At the end: pause, then go home (remove the pen)',
                        variable=self.v['home_at_end']).grid(row=24, column=0, columnspan=3, sticky='w')

    # ------------------------------------------------------------------ tab: output
    def _tab_output(self, nb):
        f = self._form(nb, 'Output')
        nb.add(f.outer, text='Output')
        self.tab_frames['output'] = f.outer
        self._section(f, 0, 'Files')
        self._row(f, 1, 'Name', 'name', 26)
        ttk.Label(f, text='empty = picture name + dots + paper', style='Hint.TLabel').grid(
            row=2, column=1, columnspan=2, sticky='w')
        for r, (lab, key) in enumerate((('G-code folder', 'gcode_dir'), ('Other files folder', 'out_dir')), 3):
            ttk.Label(f, text=lab).grid(row=r, column=0, sticky='w', pady=2)
            ttk.Entry(f, textvariable=self.v[key], width=26).grid(row=r, column=1, sticky='we')
            ttk.Button(f, text='...', width=3, command=lambda k=key: self._browse_dir(k)).grid(
                row=r, column=2, padx=2)
        ttk.Checkbutton(f, text='Also save the preview pictures (_preview.png)',
                        variable=self.v['save_preview']).grid(row=5, column=0, columnspan=3, sticky='w')
        ttk.Checkbutton(f, text='Also save the settings file (_settings.txt)',
                        variable=self.v['save_settings']).grid(row=6, column=0, columnspan=3, sticky='w')
        ttk.Label(f, text='Always saved: NAME.gcode and NAME.svg.\nEmpty folder = next to the picture.',
                  style='Hint.TLabel').grid(
            row=7, column=0, columnspan=3, sticky='w', pady=(4, 0))

        # the plotter: kept apart from the settings above (never in presets, projects, gallery)
        cfg = cncjs.load_config()
        self.pl_vars = {k: tk.StringVar(value=cfg[k]) for k in ('share', 'url', 'secret')}
        self._section(f, 8, 'Plotter')
        for r, (lab, key, show) in enumerate((('Plotter folder', 'share', ''), ('CNCjs address', 'url', ''),
                                              ('CNCjs secret', 'secret', '•')), 9):
            ttk.Label(f, text=lab).grid(row=r, column=0, sticky='w', pady=2)
            ttk.Entry(f, textvariable=self.pl_vars[key], width=26, show=show).grid(row=r, column=1, sticky='we')
        ttk.Label(f, text=T('Secret = the "secret" line of ~/.cncrc on the Pi. Saved in {file} in your '
                            'home folder, used only to read the plotter\'s state. Nothing is sent to the '
                            'Uno.').format(file=os.path.basename(cncjs.CONFIG)),
                  style='Hint.TLabel', wraplength=360, justify='left').grid(row=12, column=0, columnspan=3, sticky='w')
        row = ttk.Frame(f)
        row.grid(row=13, column=0, columnspan=3, sticky='w', pady=(4, 0))
        ttk.Button(row, text='Save', command=self._save_plotter).pack(side='left')
        self.send_btn = ttk.Button(row, text='Send to plotter...', command=self._send_to_plotter,
                                   state='disabled')
        self.send_btn.pack(side='left', padx=4)
        ttk.Button(row, text='Check GRBL $$', command=self._check_grbl).pack(side='left')
        self.follow_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text='Follow the plotter in the Simulator view', variable=self.follow_var,
                        command=self._follow_toggled).grid(row=14, column=0, columnspan=3, sticky='w', pady=(4, 0))
        self.plot_lbl = ttk.Label(f, text='', style='Hint.TLabel', wraplength=360, justify='left')
        self.plot_lbl.grid(row=15, column=0, columnspan=3, sticky='w')
        self._follow_after = None

    # ------------------------------------------------------------------ the plotter (31, 32, 57)
    def _plotter_cfg(self):
        return {k: var.get().strip() for k, var in self.pl_vars.items()}

    def _save_plotter(self):
        try:
            cncjs.save_config(self._plotter_cfg())
            self.plot_lbl.configure(text='Plotter connection saved.')
        except OSError as e:
            self.plot_lbl.configure(text=T('Could not save: {e}').format(e=e))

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
            G.messagebox.showerror('Send to plotter', 'Generate a drawing that fits the drawing area first.')
            return
        gpaths = [p for k, p in r['files'].items() if k == 'gcode' or k.startswith('gcode_')]
        gpath, share = gpaths[0], self._plotter_cfg()['share']
        info = r['info']
        win = tk.Toplevel(self)
        win.title('Send to plotter')
        win.transient(self)
        thumb = r['files'].get('preview')
        if thumb is None:       # no preview file written: the picture in memory
            thumb = r['colour_preview'] if r.get('colour_preview') is not None else r.get('preview_image')
        try:
            im = (thumb if isinstance(thumb, Image.Image) else Image.open(thumb)).convert('RGB')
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
        self._set_link(res)
        if not isinstance(res, Exception):
            self._sent_ok = True
        if isinstance(res, Exception):
            self.plot_lbl.configure(text=T('Not sent: {e}').format(e=res))
            G.messagebox.showerror('Send to plotter', str(res))
        else:
            self.plot_lbl.configure(text=T('On the plotter: {name}. Load it in CNCjs.').format(name=res))
            self.status.configure(text=T('Sent to the plotter: {name}').format(name=os.path.basename(res)))

    def _plotter_status(self):
        cfg = self._plotter_cfg()
        return cncjs.first_port(cncjs.controllers(cfg['url'], cfg['secret']))

    def _check_grbl(self):
        self.plot_lbl.configure(text='Asking CNCjs for the GRBL settings ...')
        self._in_background(self._plotter_status, self._grbl_arrived)

    def _grbl_arrived(self, res):
        self._set_link(res)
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
            self.plot_lbl.configure(text=T('Check the settings first: {e}').format(e=e))
            return
        diffs = grbl_differences(values, s)
        if not diffs:
            self.plot_lbl.configure(text='The settings match GRBL ($28, $29, $120, $11, $110/$111).')
            return
        lines = [T('{lab}: tool {mine}, GRBL {theirs}').format(lab=lab, mine=f'{mine:g}', theirs=f'{theirs:g}')
                 for lab, mine, theirs in diffs]
        self.plot_lbl.configure(text=T('Differs from GRBL:') + '\n' + '\n'.join(lines))
        adopt = {k: values[n] for k, n in GRBL_KEYS.items() if n in values and
                 abs(float(s[k]) - values[n]) > 1e-6}
        if adopt and G.messagebox.askyesno('GRBL settings', '\n'.join(lines) + '\n\n' + T(
                'Use the GRBL values in the tool? (Nothing is changed on the plotter.)')):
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
        self._follow_after = self.after(G.FOLLOW_MS, self._follow_poll)
        self._set_link(res)
        if isinstance(res, Exception):
            self.plot_lbl.configure(text=str(res))
            return
        p = cncjs.progress(res)
        if p is None:
            self.plot_lbl.configure(text='The plotter has no G-code loaded.')
            return
        text = T('Plotter: {name} line {rec} of {tot} ({frac}), {state}, {left} left').format(
            name=p['name'], rec=f'{p["received"]:,}', tot=f'{p["total"]:,}', frac=f'{p["fraction"]:.0%}',
            state=p['state'] or p['machine'], left=G.nice_time(p['remaining_s']))
        self.plot_lbl.configure(text=text)
        mine = self.result['files'].get('gcode') if self.result else None
        if mine and os.path.basename(mine) == os.path.basename(p['name']):
            self.sim.follow(p['received'], text)
