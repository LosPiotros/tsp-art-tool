"""gui/translate.py - the interface language (round 3, idea 13).

The program is written in English; with the language set to 'pl' every text the window shows
goes through T(), which looks the English text up in PL. Texts with numbers or names in them
are written as templates: T('Preset "{name}" saved').format(name=...). Anything not in PL is
shown in English, so a missing translation never breaks the window.

The language is chosen in View > Language and kept in ui_prefs; it applies after a restart.
No settings, file names, G-code or saved values are translated: only what is shown.

The Polish texts live in gui/i18n.py, which is kept out of git; without it the window is
English only and Polish is not offered."""
import tkinter as tk

try:
    from gui.i18n import PL
except ImportError:
    PL = {}

LANGUAGES = {'en': 'English', **({'pl': 'Polski'} if PL else {})}
LANG = 'en'


def set_language(lang):
    global LANG
    LANG = lang if lang in LANGUAGES else 'en'


def T(s):
    """The text in the current language (the English text when there is no translation)."""
    if LANG != 'pl' or not isinstance(s, str) or not s:
        return s
    if s in PL:
        return PL[s]
    core = s.strip()
    if core and core != s and core in PL:          # keep leading / trailing spaces and newlines
        i = s.index(core)
        return s[:i] + PL[core] + s[i + len(core):]
    return s


def labelled(table):
    """A {label: key} drop-down table with the labels translated (keys stay as they are)."""
    return {T(label): key for label, key in table.items()}


def _walk(w):
    yield w
    for c in w.winfo_children():
        yield from _walk(c)


def translate_menu(menu):
    end = menu.index('end')
    if end is None:
        return
    for i in range(end + 1):
        kind = menu.type(i)
        if kind in ('command', 'cascade', 'checkbutton', 'radiobutton'):
            menu.entryconfigure(i, label=T(menu.entrycget(i, 'label')))
        if kind == 'cascade':
            sub = menu.entrycget(i, 'menu')
            if sub:
                translate_menu(menu.nametowidget(sub))


def translate_tree(root):
    """Translate the fixed texts of every widget under root: labels, buttons, check boxes,
    notebook tabs and menus. Returns how many texts changed."""
    if LANG == 'en':
        return 0
    n = 0
    for w in _walk(root):
        if isinstance(w, tk.Menu):
            translate_menu(w)
            continue
        try:
            text = w.cget('text')
        except tk.TclError:
            text = None
        if isinstance(text, str) and text and T(text) != text:
            w.configure(text=T(text))
            n += 1
        if w.winfo_class() == 'TNotebook':
            for tab in w.tabs():
                w.tab(tab, text=T(w.tab(tab, 'text')))
    return n


def translating(widget):
    """Make widget.configure(text=...) translate fixed texts (for labels the program changes
    while it runs, such as the status line)."""
    if LANG == 'en':
        return widget
    original = widget.configure

    def configure(cnf=None, **kw):
        if isinstance(kw.get('text'), str):
            kw['text'] = T(kw['text'])
        return original(cnf, **kw)
    widget.configure = widget.config = configure
    return widget


class Dialogs:
    """tkinter.messagebox / simpledialog with the title and message translated."""

    def __init__(self, module):
        self._m = module

    def __getattr__(self, name):
        fn = getattr(self._m, name)
        if not callable(fn):
            return fn

        def call(*args, **kw):
            args = [T(a) if isinstance(a, str) else a for a in args]
            for k in ('title', 'message', 'prompt'):
                if isinstance(kw.get(k), str):
                    kw[k] = T(kw[k])
            return fn(*args, **kw)
        return call
