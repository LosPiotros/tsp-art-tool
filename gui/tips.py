"""tips.py - hover help for the settings: what each one does and a typical value.

TIPS maps a setting key (tsp_core.DEFAULTS, the picture sliders, or a mouse tool) to its
English text; i18n translates them. Tooltip(widget, text) shows the text in a small box after
the mouse rests on the widget for DELAY_MS. attach_all(root, var_keys) gives every widget
bound to a setting variable (and the label in its grid row) the tip for that setting."""
import tkinter as tk

DELAY_MS = 600
WRAP_PX = 340

TIPS = {
    # drawing
    'pen_mm': 'Line width of your pen in mm. Used for the previews, the ink-aware tone and '
              '"Suggest". Typical fineliner: 0.1 to 0.3.',
    'stipples': 'How many dots (or how much detail for patterns). More = darker, finer and '
                'slower. A4 with a 0.1 mm pen: about 30,000.',
    'generations': 'Stippling iterations: more spreads the dots more evenly but takes longer. '
                   '30 to 60 is plenty.',
    'gamma': 'Contrast of the tone curve. Higher = dark areas get many more dots than light ones. '
             'Typical 2 to 3.',
    'tone_model': 'Gamma: you set the contrast. Ink-aware: worked out from the pen width and dot '
                  'count so the darkest areas get as dark as the pen allows.',
    'white_cutoff': 'Areas lighter than this get no dots at all (0 to 1). 0.02 keeps white paper '
                    'clean; raise it for a cleaner background.',
    'max_dark': 'Caps the darkness so black areas keep some texture. 1 = off, 0.7 = softer blacks.',
    'detail': 'Local contrast boost (CLAHE): brings out eyes and features that are close in '
              'brightness to their surroundings.',
    'line_style': 'How the single line is drawn. Dot styles join stippled dots; patterns '
                  '(spiral, squiggle, ...) draw the tone along a fixed path.',
    'line_style2': 'A second style for the area painted with the "Second style" brush '
                   '(Picture tab). The two lines are joined into one.',
    'start_at': 'Where the line starts. "Closest to home" keeps the first move short.',
    'end_at': 'Where the line ends, e.g. near the edge so the pen can be lifted off easily.',
    'smooth': 'Rounds the corners of the line: faster plots (light about 13 %, strong about '
              '35 %), but 2x / 4x more G-code lines.',
    'skip_white': 'Pattern styles leave out the white background instead of tracing over it.',
    'pens': 'Colour layers: list your pens, e.g. "black, red, blue". Each pen gets its own '
            'drawing and G-code file, lined up. Empty = one pen.',
    # paper & board
    'paper': 'Paper size. Custom uses the width and height below.',
    'orientation': 'Portrait or landscape.',
    'custom_w': 'Custom paper width in mm.',
    'custom_h': 'Custom paper height in mm.',
    'margin': 'Empty border round the drawing on the paper, in mm.',
    'border': 'A frame drawn in the same line round the picture: plain, double, wavy or '
              'meander. Re-export applies it without Generate.',
    'border_gap': 'Space between the frame and the drawing in mm.',
    'paper_center_x': 'Where the middle of the paper is, left-right, in G-code mm (0 = under home).',
    'paper_top_y': 'Where the top edge of the paper is in G-code mm (negative = above home).',
    'signature': 'Your name or initials, written under the drawing in the same line. Empty = none.',
    'signature_size': 'Height of a capital letter of the signature, in mm.',
    'signature_font': 'Handwriting (script) or plain single-stroke letters.',
    'signature_at': 'Signature under the drawing, at the right or the left.',
    'machine': 'Hanging plotter (polargraph) or flatbed XY plotter.',
    'bed_w': 'Flatbed: how far the pen can move left to right, in mm.',
    'bed_h': 'Flatbed: how far the pen can move front to back, in mm.',
    'y_up': 'Flatbed: on most plotters Y = 0 is at the bottom and grows away from you.',
    'm28': 'Distance between the two motor pulleys ($28). Live value: 645.',
    'm29': 'How far below the motors the pen is at home ($29). Live value: 174.4.',
    'area_y_max': 'Lowest point the firmware allows (machine Y). Firmware: 500.',
    'feed': 'Drawing speed F in mm/min. Plots are limited by acceleration, so above about 600 '
            'it changes little.',
    'feed_dark': 'Speed in the darkest areas. Lower than Feed = slower where the line is dense. '
                 'Same as Feed = off.',
    'accel': '$120/$121 acceleration, for the time estimate.',
    'jdev': '$11 junction deviation, for the time estimate.',
    'pause_before': 'The G-code stops (M0) at the start point so you can put the pen in.',
    'home_at_end': 'At the end: pause, then go back home. Off = stay where the line ends.',
    # output
    'name': 'File name for the drawing (empty = picture name plus dots and paper).',
    'out_dir': 'Folder for the SVG and, when switched on, the preview pictures and settings file.',
    'save_preview': 'Also write NAME_preview.png (and the prepared picture, colour mix). Off = only G-code and SVG.',
    'save_settings': 'Also write NAME_settings.txt: every setting and the result facts.',
    'gcode_dir': 'Folder for the G-code: the plotter share (\\\\polargraph\\gcode) for CNCjs.',
    # picture
    'soft': 'Softens the edge of the cut-out so the drawing fades out instead of stopping hard.',
    'brightness': 'Lighter or darker picture before the tone curve.',
    'contrast': 'More or less contrast in the picture before the tone curve.',
    'sharpen': 'Crisper edges, eyes and hair (unsharp mask). 30 to 60 suits most photos.',
    'black': 'Levels: this % of grey and darker becomes pure black.',
    'white': 'Levels: this % of grey and lighter becomes pure white.',
    'face_detail': 'Finds faces and gives them more dots.',
    'cutout': 'Use the cut-out: the removed background becomes white paper.',
    # mouse tools
    'tool:crop': 'Drag a rectangle to crop the picture.',
    'tool:box': 'Drag a box round the subject, then press "Cut out background".',
    'tool:keep': 'Paint what must stay, then press "Cut out background" again.',
    'tool:remove': 'Paint background that should go, then press "Cut out background" again.',
    'tool:more': 'Paint areas that should get more dots (3x).',
    'tool:less': 'Paint areas that should get fewer dots (1/3).',
    'tool:none': 'Paint areas that must stay white.',
    'tool:style2': 'Paint where the second line style (Drawing tab) is drawn.',
}


class Tooltip:
    """Small help box under a widget while the mouse rests on it."""

    def __init__(self, widget, text):
        self.widget, self.text = widget, text
        self.after_id = None
        self.win = None
        widget.bind('<Enter>', self._schedule, add='+')
        widget.bind('<Leave>', self._hide, add='+')
        widget.bind('<ButtonPress>', self._hide, add='+')

    def _schedule(self, _=None):
        self._hide()
        self.after_id = self.widget.after(DELAY_MS, self._show)

    def _show(self):
        self.after_id = None
        if self.win is not None or not self.widget.winfo_viewable():
            return
        x = self.widget.winfo_rootx() + 12
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.win = tk.Toplevel(self.widget)
        self.win.wm_overrideredirect(True)
        self.win.wm_geometry(f'+{x}+{y}')
        tk.Label(self.win, text=self.text, justify='left', wraplength=WRAP_PX, background='#ffffe6',
                 foreground='#222', relief='solid', borderwidth=1, padx=6, pady=4,
                 font=('Segoe UI', 9)).pack()

    def _hide(self, _=None):
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
            self.after_id = None
        if self.win is not None:
            self.win.destroy()
            self.win = None


def _walk(w):
    yield w
    for c in w.winfo_children():
        yield from _walk(c)


def attach_all(root, var_keys, translate=lambda t: t, tool_var=None):
    """Give every widget bound to a setting variable its tip (and the label in column 0 of the
    same grid row). var_keys: {tk variable name: setting key}. Returns how many were attached."""
    n = 0
    for w in _walk(root):
        key = None
        for opt in ('textvariable', 'variable'):
            try:
                name = str(w.cget(opt))
            except tk.TclError:
                continue
            if name in var_keys:
                key = var_keys[name]
                break
        if key is None and tool_var is not None:
            try:
                if str(w.cget('variable')) == str(tool_var):
                    key = 'tool:' + str(w.cget('value'))
            except tk.TclError:
                pass
        if key not in TIPS:
            continue
        text = translate(TIPS[key])
        Tooltip(w, text)
        n += 1
        try:
            info = w.grid_info()
        except tk.TclError:
            info = {}
        if info and int(info.get('column', 0)) > 0:
            for lab in w.master.grid_slaves(row=int(info['row']), column=0):
                if isinstance(lab, (tk.Label,)) or lab.winfo_class() == 'TLabel':
                    Tooltip(lab, text)
    return n
