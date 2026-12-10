"""gui/style_picker.py - part of the TSP art window (tsp_gui.App): the style picker.

A window with the three styles that suit the open picture (advice, with the reason) and
then every style by group, each as a small rough drawing of the picture. Click one to use it.
The previews are made on worker threads (core.quick_image at draft level) and arrive through
the window's queue as 'style_tile' messages.

Module-level names of tsp_gui are used as G.<name> (see gui/tabs.py)."""
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import ttk

from PIL import ImageTk

from engine import advice
from engine import fields
import tsp_core as core
from gui.translate import T

G = None

TILE = 150            # preview size, px
COLUMNS = 5
PREVIEW_PX_PER_MM = 1.2


class StylePickerMixin:
    """The style picker window."""

    def _open_style_picker(self):
        if self.prepared_small is None:
            G.messagebox.showinfo('Choose a style', 'Open a picture first: the previews show it in each style.')
            return
        old = getattr(self, 'style_win', None)
        if old is not None and old.winfo_exists():
            old.lift()
            return
        try:
            s = self._settings()
        except ValueError as e:
            G.messagebox.showerror('Choose a style', str(e))
            return
        win = self.style_win = tk.Toplevel(self)
        win.title(T('Choose a style'))
        win.geometry('900x720')
        win.protocol('WM_DELETE_WINDOW', self._close_style_picker)
        canvas = tk.Canvas(win, highlightthickness=0)
        bar = ttk.Scrollbar(win, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        inner = ttk.Frame(canvas, padding=10)
        canvas.create_window(0, 0, window=inner, anchor='nw')
        inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        win.bind('<MouseWheel>', lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, 'units'))

        current = s.get('line_style')
        styles = fields.styles()
        names = {st['key']: st for st in styles}
        faces = self.prep.get('faces') or ()
        picks = [a for a in advice.recommend(self.prepared_small, faces) if a['key'] in names]
        self.style_tiles = {}                 # key -> [(image label, ...)]
        self.style_images = []                # keep PhotoImages alive
        row = 0
        if picks:
            ttk.Label(inner, text='Suits this picture', font=G.BOLD).grid(
                row=row, column=0, columnspan=COLUMNS, sticky='w', pady=(0, 4))
            row += 1
            for i, a in enumerate(picks):
                self._style_tile(inner, row, i, names[a['key']], current, T(a['reason']))
            row += 1
        group = None
        col = 0
        for st in styles:
            if st['group'] != group:
                group = st['group']
                row += 1 if col else 0
                ttk.Label(inner, text=st['group_title'], font=G.BOLD).grid(
                    row=row, column=0, columnspan=COLUMNS, sticky='w', pady=(12, 4))
                row, col = row + 1, 0
            self._style_tile(inner, row, col, st, current, T(st['description']))
            col += 1
            if col == COLUMNS:
                row, col = row + 1, 0
        self._make_style_previews(s, [st['key'] for st in styles])

    def _style_tile(self, parent, row, col, st, current, text):
        box = tk.Frame(parent, padx=4, pady=4, cursor='hand2',
                       highlightthickness=3,
                       highlightbackground='#2a6fdb' if st['key'] == current else parent.winfo_toplevel().cget('bg'))
        box.grid(row=row, column=col, sticky='n', padx=3, pady=3)
        img = tk.Label(box, text=T('working ...'), width=TILE // 7, height=TILE // 16, background='#f4f4f4')
        img.pack()
        name = ttk.Label(box, text=T(st['name']), font=G.BOLD)
        name.pack()
        note = ttk.Label(box, text=text, wraplength=TILE, justify='center', style='Hint.TLabel')
        note.pack()
        for w in (box, img, name, note):
            w.bind('<ButtonPress-1>', lambda e, k=st['key']: self._style_chosen(k))
        self.style_tiles.setdefault(st['key'], []).append(img)

    def _make_style_previews(self, s, keys):
        if getattr(self, 'style_stop', None) is not None:
            self.style_stop.set()
        stop = self.style_stop = threading.Event()
        self.style_job = getattr(self, 'style_job', 0) + 1
        job, gray, dmap, rmap = self.style_job, self.prepared_small, self.detail_small, self.region_small

        def one(key):
            if stop.is_set():
                return
            try:
                img, _ = core.quick_image(gray, {**s, 'line_style': key}, stop, 'draft', dmap,
                                          px_per_mm=PREVIEW_PX_PER_MM, region_map=rmap)
                self.q.put(('style_tile', (job, key, img)))
            except core.Cancelled:
                pass
            except Exception as e:
                self.q.put(('style_tile', (job, key, str(e))))

        def work():
            with ThreadPoolExecutor(G.VARIANT_THREADS) as ex:
                for k in keys:
                    ex.submit(one, k)
        threading.Thread(target=work, daemon=True).start()

    def _style_tile_arrived(self, job, key, img):
        win = getattr(self, 'style_win', None)
        if job != getattr(self, 'style_job', 0) or win is None or not win.winfo_exists():
            return
        for lbl in self.style_tiles.get(key, []):
            if isinstance(img, str):
                lbl.configure(text=img[:80], wraplength=TILE)
                continue
            k = TILE / max(img.width, img.height)
            photo = ImageTk.PhotoImage(img.resize((max(1, round(img.width * k)), max(1, round(img.height * k)))))
            self.style_images.append(photo)
            lbl.configure(image=photo, text='', width=TILE, height=TILE)

    def _style_chosen(self, key):
        self.v['line_style'].set(G.to_label('line_style', key))
        self._close_style_picker()

    def _close_style_picker(self):
        if getattr(self, 'style_stop', None) is not None:
            self.style_stop.set()
        win = getattr(self, 'style_win', None)
        if win is not None and win.winfo_exists():
            win.destroy()
        self.style_win = None
        self.style_images = []
