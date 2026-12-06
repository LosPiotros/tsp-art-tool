"""plot_sim.py - the "Plot simulator" view: replays the exported line as the plotter would draw
it, with a timeline, play/pause, speed and the G-code line number at the pen.
Runs in the tkinter main thread only (no worker threads)."""
import tkinter as tk
from tkinter import ttk

import numpy as np
from PIL import Image, ImageDraw, ImageTk

import tsp_core as core
from i18n import T

TICK_MS = 40
SPEEDS = {'10x': 10, '60x': 60, '300x': 300, '1000x': 1000}
FONT = ('Segoe UI', 9)


def clock(sec):
    sec = int(round(sec))
    return f'{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}' if sec >= 3600 else f'{sec // 60}:{sec % 60:02d}'


class PlotSimulator(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, background='#e8e8e8', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        bar = ttk.Frame(self, padding=(4, 4))
        bar.pack(fill='x')
        self.play_btn = ttk.Button(bar, text='Play', width=7, command=self.toggle, state='disabled')
        self.play_btn.pack(side='left')
        self.pos = tk.DoubleVar(value=0.0)
        self.scale = ttk.Scale(bar, from_=0, to=1000, variable=self.pos, orient='horizontal',
                               command=self._seek_slider)
        self.scale.pack(side='left', fill='x', expand=True, padx=6)
        self.speed = tk.StringVar(value='60x')
        ttk.Combobox(bar, textvariable=self.speed, values=list(SPEEDS), width=6,
                     state='readonly').pack(side='left')
        ttk.Label(bar, text='  G-code line').pack(side='left')
        self.line_var = tk.StringVar()
        e = ttk.Entry(bar, textvariable=self.line_var, width=8)
        e.pack(side='left', padx=2)
        e.bind('<Return>', lambda ev: self.seek_line())
        ttk.Button(bar, text='Go', width=4, command=self.seek_line).pack(side='left')
        self.label = ttk.Label(self, text='', font=FONT, foreground='#444', padding=(6, 0, 6, 4))
        self.label.pack(fill='x')
        self.canvas.bind('<Configure>', lambda e: self._layout())
        self.data = None
        self._playing = False
        self._after = None
        self.clear()

    # ------------------------------------------------------------------ data
    def clear(self):
        self.stop()
        self.data = None
        self.play_btn.configure(state='disabled')
        self.label.configure(text='')
        self._layout()

    def load(self, P_paper, P_work, paper, feed, accel, jdev, line_numbers):
        """The exported line: paper mm, G-code coordinates, paper size (w, h), feed (one value
        or one per point), $120 and $11 for the timing, G-code line number per point."""
        self.stop()
        self.data = {'P': np.asarray(P_paper, float), 'W': np.asarray(P_work, float), 'paper': paper,
                     'times': core.plot_times(P_paper, feed, accel, jdev),
                     'lines': np.asarray(line_numbers)}
        self.t = 0.0
        self.play_btn.configure(state='normal')
        self._layout()

    # ------------------------------------------------------------------ playing
    def toggle(self):
        if self._playing:
            self.stop()
        elif self.data is not None:
            if self.t >= self.data['times'][-1]:
                self.t = 0.0
            self._playing = True
            self.play_btn.configure(text='Pause')
            self._tick()

    def stop(self):
        self._playing = False
        if self._after is not None:
            self.after_cancel(self._after)
            self._after = None
        self.play_btn.configure(text='Play')

    def _tick(self):
        self._after = None
        if not self._playing or self.data is None:
            return
        self.t = min(self.t + SPEEDS.get(self.speed.get(), 60) * TICK_MS / 1000, self.data['times'][-1])
        self._update(move_slider=True)
        if self.t >= self.data['times'][-1]:
            self.stop()
        else:
            self._after = self.after(TICK_MS, self._tick)

    def _seek_slider(self, val):
        if self.data is None or self._moving:
            return
        self.t = float(val) / 1000 * self.data['times'][-1]
        self._update()

    def seek_line(self):
        """Show where the pen is when CNCjs reaches a G-code line (e.g. to resume a plot)."""
        if self.data is None:
            return
        try:
            n = int(self.line_var.get().replace(',', '').strip())
        except ValueError:
            return
        i = int(np.clip(np.searchsorted(self.data['lines'], n), 0, len(self.data['lines']) - 1))
        self.stop()
        self.t = float(self.data['times'][i])
        self._update(move_slider=True)

    def follow(self, line, text):
        """Show the real plotter: the line drawn up to G-code line `line`, and `text` below."""
        if self.data is None:
            return
        i = int(np.clip(np.searchsorted(self.data['lines'], line), 0, len(self.data['lines']) - 1))
        self.stop()
        self.t = float(self.data['times'][i])
        self._update(move_slider=True)
        self.label.configure(text=f'{text}\n{self.label.cget("text")}')

    # ------------------------------------------------------------------ drawing
    _moving = False

    def _layout(self):
        """Rebuild the paper image for the current canvas size."""
        c = self.canvas
        c.delete('all')
        cw, ch = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        if self.data is None:
            c.create_text(cw / 2, ch / 2, fill='#888', font=('Segoe UI', 11),
                          text=T('After Generate, the plot can be replayed here'))
            return
        pw, ph = self.data['paper']
        k = min((cw - 20) / pw, (ch - 20) / ph)
        self._k, self._x0, self._y0 = k, (cw - pw * k) / 2, (ch - ph * k) / 2
        self._D = [tuple(p) for p in (self.data['P'] * k).tolist()]
        size = (max(1, int(pw * k)), max(1, int(ph * k)))
        self._base = Image.new('RGB', size, 'white')
        ImageDraw.Draw(self._base).line(self._D, fill=(215, 215, 215), width=1)
        self._img, self._drawn = self._base.copy(), 0
        self._update()

    def _update(self, move_slider=False):
        d = self.data
        if d is None or not hasattr(self, '_img'):
            return
        i = int(np.searchsorted(d['times'], self.t, side='right')) - 1
        i = max(0, min(i, len(d['P']) - 1))
        if i < self._drawn:                                   # went back: start over
            self._img, self._drawn = self._base.copy(), 0
        if i > self._drawn:
            ImageDraw.Draw(self._img).line(self._D[self._drawn:i + 1], fill=(0, 0, 0), width=1)
            self._drawn = i
        c = self.canvas
        c.delete('all')
        self._photo = ImageTk.PhotoImage(self._img)
        c.create_image(self._x0, self._y0, image=self._photo, anchor='nw')
        px, py = self._D[i]
        x, y = self._x0 + px, self._y0 + py
        c.create_oval(x - 5, y - 5, x + 5, y + 5, outline='#d0021b', width=2)
        total = d['times'][-1]
        wx, wy = d['W'][i]
        self.label.configure(text=f'{clock(self.t)} of {clock(total)}   -   G-code line {d["lines"][i]:,} '
                                  f'of {d["lines"][-1]:,}   -   pen at X{wx:.1f} Y{wy:.1f}   '
                                  '(estimated times; the real plot is usually a little slower)')
        if move_slider and total > 0:
            self._moving = True
            self.pos.set(self.t / total * 1000)
            self._moving = False
