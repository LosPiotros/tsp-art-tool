"""gui/picture.py - part of the TSP art window (tsp_gui.App): Opening a picture, the editor canvas (crop, box, strokes) and the cut-out.

Module-level names of tsp_gui (settings files, labels, dialogs, constants) are used as
G.<name>: G is the running tsp_gui module, set by tsp_gui when it imports this file, so
tests that patch tsp_gui.CONFIG and friends see the same values here."""
import os
import threading
from tkinter import filedialog, ttk
from PIL import Image, ImageTk
import tsp_core as core
from gui.translate import T

G = None


class PictureMixin:
    """Opening a picture, the editor canvas (crop, box, strokes) and the cut-out."""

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
            G.messagebox.showerror('Could not open the picture', str(e))
            return
        self.v['image'].set(path)
        self._remember(path)
        self.prep = dict(core.PREP_DEFAULTS, strokes=[])
        self.mask = None
        self.comp = None
        self.reexp_btn.configure(state='disabled')
        self.pv['cutout'].set(False)
        for k in G.TONE_KEYS:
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
            self.status.configure(text=T('Blank page: {e}').format(e=e))
            return
        folder = os.path.join(G.HOME, '.tsp_gui_blank')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f'blank page {s["paper"]} {s["orientation"]}.png')
        core.blank_page(s).save(path)
        self._open_picture(path)
        if self.v['image'].get() == path:
            if not s['line_style'].startswith('art_'):
                self.v['line_style'].set(G.to_label('line_style', 'art_spirograph'))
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
            self.status.configure(text=T('Auto-crop: {e}').format(e=e))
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
            self.status.configure(text=T('Auto-crop: no face found{why}. Cut out the background or drag a '
                                         'Subject box first.').format(why=f' ({why})' if why else ''))
            return
        W, H = self.photo_small.size
        self.prep['crop'] = core.auto_crop(box, W, H, aspect, face=face)
        self._prep_changed()
        self._checkpoint()
        self.status.configure(text=T('Cropped round {what} to the shape of the paper. Drag a new crop to '
                                     'change it, or Reset crop.').format(what=T(what)))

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
            found = (T('Face-aware detail: 1 face found.') if n == 1 else
                     T('Face-aware detail: {n} faces found.').format(n=n) if n else
                     T('Face-aware detail: no face found in this picture.'))
            self.status.configure(text=why or found)
        try:
            snap = self._prep_snapshot()
            self.prepared_small = core.prepare(self.photo_small, snap, self.mask)
            self.detail_small = core.prepare_detail(self.photo_small, snap)
            self.region_small = core.prepare_region(self.photo_small, snap)
            self.prepared_rgb_small = (core.prepare_rgb(self.photo_small, snap, self.mask)
                                       if self.v['pens'].get().strip() else None)
        except Exception as e:
            self.status.configure(text=T('Picture: {e}').format(e=e))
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
            if not hasattr(self, 'start_frame'):          # still building the window
                return
            self._fill_start_recent()
            cw, ch = G.canvas_size(c)
            c.create_window(cw / 2, ch / 2, window=self.start_frame)
            return
        cw, ch = G.canvas_size(c)
        img = self._picture_with_cutout()
        _, w, h = G.fit_size(img.width, img.height, cw - 20, ch - 20)
        self._imgs['pic'] = ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS))
        x0, y0 = (cw - w) / 2, (ch - h) / 2
        self._disp = (x0, y0, w, h)
        c.create_image(x0, y0, image=self._imgs['pic'], anchor='nw')
        self._draw_strokes(c)
        if self.prep['box']:
            bx = self._to_canvas(self.prep['box'])
            c.create_rectangle(*bx, outline='#0057b7', width=2)
            c.create_text(min(bx[0], bx[2]) + 4, min(bx[1], bx[3]) + 4, anchor='nw', text='subject',
                          fill='#0057b7', font=G.FONT)
        if self.prep['crop']:
            cx = self._to_canvas(self.prep['crop'])
            c.create_rectangle(*cx, outline='#ffcc00', width=3, dash=(6, 4))
            c.create_text(min(cx[0], cx[2]) + 4, max(cx[1], cx[3]) - 4, anchor='sw', text='crop',
                          fill='#ffcc00', font=G.BOLD)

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
            col = G.STROKE_COLOURS.get(kind, '#d0021b')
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
            if b is None or abs(b[2] - b[0]) < G.MIN_BOX or abs(b[3] - b[1]) < G.MIN_BOX:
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
                self.status.configure(text='Detail stroke added. See the Dots view.')
            else:
                self.status.configure(text='Stroke added. Press "Cut out background" to apply it.')

    # ---------------------------------------------------------------- cut-out
    def _cutout(self, ai=False):
        if self.photo_full is None or self.busy:
            return
        if not ai and self.prep['box'] is None and not [st for st in self.prep['strokes']
                                                         if st[0] in ('keep', 'remove')]:
            G.messagebox.showinfo('Cut out', 'Choose the "Subject" tool and drag a box around the subject first.')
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
