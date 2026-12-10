"""gui/library.py - part of the TSP art window (tsp_gui.App): The history and gallery tabs.

Module-level names of tsp_gui (settings files, labels, dialogs, constants) are used as
G.<name>: G is the running tsp_gui module, set by tsp_gui when it imports this file, so
tests that patch tsp_gui.CONFIG and friends see the same values here."""
import os
import tkinter as tk
from tkinter import filedialog, ttk
from PIL import Image, ImageTk
from gui import gallery
from gui.history import History, Ref, describe_change

G = None


class LibraryMixin:
    """The history and gallery tabs."""

    # ------------------------------------------------------------------ tab: history
    def _tab_history(self, nb):
        f = ttk.Frame(nb, padding=8)
        nb.add(f, text='History')
        ttk.Label(f, text='Every change, oldest first. Click a step to go back (or forward) to it.',
                  style='Hint.TLabel', wraplength=360).pack(anchor='w')
        box = ttk.Frame(f)
        box.pack(fill='both', expand=True, pady=(4, 0))
        self.hist_list = tk.Listbox(box, activestyle='none', font=G.FONT, exportselection=False)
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
                  style='Hint.TLabel', wraplength=360).pack(anchor='w')
        box = ttk.Frame(f)
        box.pack(fill='both', expand=True, pady=(4, 0))
        self.gal_list = tk.Listbox(box, activestyle='none', font=G.FONT, exportselection=False, height=8)
        sb = ttk.Scrollbar(box, command=self.gal_list.yview)
        self.gal_list.configure(yscrollcommand=sb.set)
        self.gal_list.pack(side='left', fill='both', expand=True)
        sb.pack(side='left', fill='y')
        self.gal_list.bind('<<ListboxSelect>>', lambda e: self._gallery_show())
        self.gal_thumb = ttk.Label(f)
        self.gal_thumb.pack(pady=(6, 0))
        self.gal_text = ttk.Label(f, style='Hint.TLabel', wraplength=360, justify='left')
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
        thumb = files.get('preview')
        if thumb is None:       # no preview file written: the picture in memory
            thumb = r['colour_preview'] if r.get('colour_preview') is not None else r.get('preview_image')
        if 'gcode' not in files or thumb is None:
            return
        name = os.path.splitext(os.path.basename(self.v['image'].get()))[0] or 'drawing'
        try:
            gallery.add(G.GALLERY, name, thumb, {k: var.get() for k, var in self.v.items()},
                        prep, r.get('info'), files)
        except Exception as e:
            self.status.configure(text=f'{self.status.cget("text")}. Not added to the gallery: {e}')
        self._gallery_refresh()

    def _gallery_refresh(self):
        if not hasattr(self, 'gal_list'):
            return
        keep = self._gallery_selected()
        self.gal_entries = gallery.entries(G.GALLERY)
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
                G.messagebox.showerror('Gallery', f'The picture is not there any more:\n{pic}')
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
            G.messagebox.showinfo('Gallery', f'The files are not there any more:\n{folder}')
            return
        os.startfile(folder)

    def _gallery_remove(self):
        e = self._gallery_selected()
        if e is None or not G.messagebox.askyesno('Gallery', f'Remove "{gallery.describe(e)}" from the '
                                                'gallery? The drawing files stay where they are.'):
            return
        gallery.remove(G.GALLERY, e['id'])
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
