"""gui/render.py - part of the TSP art window (tsp_gui.App): Previews, variants, generating the drawing and the dot suggestion.

Module-level names of tsp_gui (settings files, labels, dialogs, constants) are used as
G.<name>: G is the running tsp_gui module, set by tsp_gui when it imports this file, so
tests that patch tsp_gui.CONFIG and friends see the same values here."""
import queue
import threading
import time
import tkinter as tk
import traceback
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, ttk
from PIL import Image, ImageTk
import tsp_core as core
from gui.translate import T

G = None


class DrawingMixin:
    """Previews, variants, generating the drawing and the dot suggestion."""

    # ================================================================== previews
    def _draw_dots(self):
        if self.prepared_small is None:
            self._show(self.cv_dots, None, 'dots', 'Open a picture first')
            return
        try:
            img = core.density_view(self.prepared_small, self._settings(), detail_map=self.detail_small)
        except Exception as e:
            self._show(self.cv_dots, None, 'dots', T('No dots view: {e}').format(e=e))
            return
        self._show(self.cv_dots, img, 'dots', 'Black = most dots, white = no dots')

    def _schedule_quick(self):
        """A setting changed: a draft preview almost at once (it keeps up with a slider being
        dragged), then the proper quick preview once things are quiet."""
        self.quick_job += 1
        for key, delay, level in (('draft', G.DRAFT_DELAY_MS, 'draft'), ('quick', G.QUICK_DELAY_MS, True)):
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
            self._show(self.cv_quick, None, 'quick', T('No quick preview: {e}').format(e=n))
        elif key == 'draft':
            self._show(self.cv_quick, img, 'quick', T('Draft with {n} dots while you adjust ...').format(n=f'{n:,}'))
        else:
            self._show(self.cv_quick, img, 'quick',
                       T('Rough preview with {n} dots on the paper - Generate makes the real one').format(n=f'{n:,}'))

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
        self.var_lbl = ttk.Label(top, style='Hint.TLabel')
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
        names = {v: k for k, v in G.LABELLED[field].items()}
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
        self.var_lbl.configure(text=T('Making {n} previews on {k} threads ...').format(n=len(todo), k=G.VARIANT_THREADS))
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
            with ThreadPoolExecutor(G.VARIANT_THREADS) as ex:
                for i, (_, _, vs) in enumerate(todo):
                    ex.submit(one, i, vs)
        threading.Thread(target=work, daemon=True).start()

    def _variant_arrived(self, job, i, img, note):
        if job != self.var_job:
            return
        self.var_items[i].update(img=img, note=note)
        if all(it['img'] is not None or it['note'] != 'working ...' for it in self.var_items):
            self.var_lbl.configure(text=T('{n} previews in {t}. Click one to use it.').format(
                n=len(self.var_items), t=G.nice_time(time.time() - self.var_t0)))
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
                self.v[f].set(self._variant_caption(f, val) if f in G.LABELLED else f'{val:g}')
                self.status.configure(text=T('Using {x}').format(x=it['caption']))
                self._draw_variants()
                return

    def _draw_result(self):
        if self.result is None:
            self._show(self.cv_result, None, 'result', 'The finished drawing appears here after Generate')
        else:
            r = self.result
            if r.get('colour_preview') is not None:
                self._show(self.cv_result, r['colour_preview'], 'result',
                           'All pens mixed. Each pen has its own G-code file')
                return
            img = core.mark_jumps(r['preview_image'], r['jump_segments'], 10,
                                  self.result_settings['pen_mm'])
            self._show(self.cv_result, img, 'result',
                       'Long jumps in red. Save the preview pictures (Output) and open _preview.png at 100% to judge the real line density')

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
        cw, ch = G.canvas_size(c)
        _, w, h = G.fit_size(before.width, before.height, cw - 20, ch - 40)
        x = int(round(self.ba_split * before.width))
        img = after.copy()
        img.paste(before.crop((0, 0, x, before.height)), (0, 0))
        self._imgs['ba'] = ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS))
        x0, y0 = (cw - w) / 2, 10
        self._ba_box = (x0, w)
        c.create_image(x0, y0, image=self._imgs['ba'], anchor='nw')
        sx = x0 + self.ba_split * w
        c.create_line(sx, y0, sx, y0 + h, fill='#0057b7', width=2)
        c.create_text(x0 + 6, y0 + 6, anchor='nw', text='picture', fill='#0057b7', font=G.BOLD)
        c.create_text(x0 + w - 6, y0 + 6, anchor='ne', text='drawing, real pen width', fill='#0057b7', font=G.BOLD)
        c.create_text(cw / 2, y0 + h + 14, text='Drag across the view to move the divider. Same size as on '
                      'the paper; the grey of the drawing is what the pen gives.', fill=self.pal['muted'], font=G.FONT)

    def _paper_changed(self):
        self._draw_board()
        self._schedule_quick()

    # ================================================================== generate
    def _start(self):
        if self.busy:
            return
        if self.photo_full is None:
            G.messagebox.showerror('No picture', 'Open a picture first.')
            return
        s = self._checked_settings()
        if s is None:
            return
        self.save_problem = G.save_settings(s)
        prep, mask, photo =self._prep_snapshot(), self.mask, self.photo_full
        self.cancel.clear()
        self._set_busy(self.go_btn, self.reexp_btn)
        self.stop_btn.configure(state='normal')
        self.bar['value'] = 0
        self.eta.configure(text='')
        self.t_start = time.time()
        self.title(f'{G.TITLE} - working ...')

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
                    r['before_after'] = G.before_after_colour(r, s, rgb)
                    comp = comps[0]
                else:
                    comp = core.compute(gray, s, prog, self.cancel, **args)
                    self.q.put(('prog', (0.98, 'Writing files ...')))
                    r = core.export(comp, s, prep, gray)
                    r['before_after'] = G.before_after(r, s, gray)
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
            G.messagebox.showerror('Check the settings', '\n'.join(problems))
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
                    r['before_after'] = G.before_after_colour(r, s, old['prepared_rgb'])
            else:
                r = core.export(self.comp, s, self.comp_prep)
            gray = old.get('prepared_gray')
            if gray is not None:
                r['prepared_gray'] = gray
                if not self.comp_layers:
                    r['before_after'] = G.before_after(r, s, gray)
        except Exception as e:
            G.messagebox.showerror('Re-export', str(e))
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
                except Exception as e:
                    # never let one bad message stop the window from updating; the exe has no
                    # console, so the error itself goes on the status line
                    traceback.print_exc()
                    self._idle()
                    self.status.configure(text=f'Internal error while handling "{kind}": '
                                               f'{type(e).__name__}: {e}'[:300])
        finally:
            self._ticks += 1
            if self._ticks % 3 == 0:
                try:
                    self._refresh_bars()
                except Exception:
                    traceback.print_exc()
            self.after(G.POLL_MS, self._poll)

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
            G.messagebox.showerror('Error', data[:1500])
        elif kind in ('mask', 'mask_err'):
            self._cutout_done(kind, *data)
        elif kind == 'quick':
            self._quick_arrived(*data)
        elif kind == 'variant':
            self._variant_arrived(*data)
        elif kind == 'style_tile':
            self._style_tile_arrived(*data)
        elif kind == 'call':
            data[0](data[1])

    def _show_progress(self, f, text):
        self.bar['value'] = f * G.BAR_MAX
        self.status.configure(text=text)
        elapsed = time.time() - self.t_start
        left = T(' - about {t} left').format(t=G.nice_time(elapsed / f - elapsed)) if f > 0.08 else ''   # early guesses jump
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
            G.messagebox.showerror('Cut out', payload)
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
        self.title(G.TITLE)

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
        self.bar['value'] = G.BAR_MAX
        info = r['info']
        if reexport:
            self.status.configure(text='Re-exported with the current paper, placement and machine settings')
        else:
            self.status.configure(text=T('Done in {t}').format(t=G.nice_time(time.time() - self.t_start))
                                  + (f'. {self.save_problem}' if getattr(self, 'save_problem', '') else ''))
            self.eta.configure(text='100 %')
            self._notify_done()
        self._info(G.result_report(r, s, changed))
        self._sent_ok = False
        self._update_cards()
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
            G.messagebox.showwarning('Outside the drawing area', '\n\n'.join(info['area_errors']))

    # ================================================================== suggestion
    def _suggest(self):
        try:
            s = self._settings()
        except ValueError as e:
            self.status.configure(text=T('Suggest: {e}').format(e=e))
            return
        aspect = (self.prepared_small.width / self.prepared_small.height) if self.prepared_small else 1.0
        n = core.suggest_stipples(s, aspect)
        self.v['stipples'].set(str(n))
        self._sync_stip_scale()
        self.suggest_lbl.configure(text=T('{n} for {paper}, {pen} mm pen').format(n=f'{n:,}', paper=s['paper'], pen=s['pen_mm']))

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
            self.status.configure(text=T('Auto-tune: {e}').format(e=res))
            return
        best, table = res
        before = next((sc for sc, g, c in table if abs(g - self._settings()['gamma']) < 1e-9
                       and abs(c - self._settings()['white_cutoff']) < 1e-9), None)
        self.v['gamma'].set(f'{best["gamma"]:g}')
        self.v['white_cutoff'].set(f'{best["white_cutoff"]:g}')
        gain = (T(' (tone error {a} -> {b})').format(a=f'{before:.3f}', b=f'{table[0][0]:.3f}')
                if before is not None else '')
        self.status.configure(text=T('Auto-tune: contrast {g}, white cutoff {c}{gain}. Undo puts the old values '
                                     'back.').format(g=f'{best["gamma"]:g}', c=f'{best["white_cutoff"]:g}', gain=gain))
