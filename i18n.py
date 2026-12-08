"""i18n.py - the Polish interface (round 3, idea 13).

The program is written in English; with the language set to 'pl' every text the window shows
goes through T(), which looks the English text up in PL. Texts with numbers or names in them
are written as templates: T('Preset "{name}" saved').format(name=...). Anything not in PL is
shown in English, so a missing translation never breaks the window.

The language is chosen in View > Language and kept in ui_prefs; it applies after a restart.
No settings, file names, G-code or saved values are translated: only what is shown."""
import tkinter as tk

LANGUAGES = {'en': 'English', 'pl': 'Polski'}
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


# ---------------------------------------------------------------- Polish
PL = {
    # window, menus, top bar
    'TSP art for the polargraph': 'Grafika TSP dla polargrafu',
    'File': 'Plik', 'Edit': 'Edycja', 'Drawing': 'Rysunek', 'View': 'Widok', 'Help': 'Pomoc',
    'Open picture...': 'Otwórz obraz...', 'Blank page': 'Pusta strona', 'Open project...': 'Otwórz projekt...',
    'Save project...': 'Zapisz projekt...', 'Recent': 'Ostatnie', 'Send to plotter...': 'Wyślij do plotera...',
    'Exit': 'Zakończ', 'Undo': 'Cofnij', 'Redo': 'Ponów', 'Auto-crop': 'Autokadrowanie',
    'Auto-tune tone': 'Automatyczny ton', 'Suggest dots for this paper and pen': 'Zaproponuj kropki dla papieru i pisaka',
    'Save as preset...': 'Zapisz jako szablon...', 'Delete this preset': 'Usuń ten szablon',
    'Generate': 'Generuj', 'Re-export': 'Eksportuj ponownie', 'Cancel': 'Anuluj', 'Make variants': 'Utwórz warianty',
    'Zoom in': 'Powiększ', 'Zoom out': 'Pomniejsz', 'Fit': 'Dopasuj', 'Dark mode': 'Tryb ciemny',
    'Reset the panel width': 'Przywróć szerokość panelu', 'Language': 'Język',
    'Getting started': 'Pierwsze kroki', 'Keyboard shortcuts': 'Skróty klawiszowe',
    '(nothing yet)': '(jeszcze nic)', 'Clear the list': 'Wyczyść listę',
    '↶ Undo': '↶ Cofnij', '↷ Redo': '↷ Ponów', 'No picture yet': 'Brak obrazu', 'Preset': 'Szablon',
    '1  Picture': '1  Obraz', '2  Drawing': '2  Rysunek', '3  Paper': '3  Papier',
    '4  Generate': '4  Generuj', '5  Send': '5  Wyślij',
    'Ready': 'Gotowe', 'Working ... {p}': 'Pracuję ... {p}',
    '{paper} {orientation}  ·  margin {margin} mm  ·  {style}  ·  {dots} dots':
        '{paper} {orientation}  ·  margines {margin} mm  ·  {style}  ·  {dots} kropek',
    '  ·  pens: {pens}': '  ·  pisaki: {pens}',
    'portrait': 'pionowo', 'landscape': 'poziomo', 'Portrait': 'Pionowo', 'Landscape': 'Poziomo',
    'CNCjs: not checked yet': 'CNCjs: jeszcze nie sprawdzono', 'CNCjs: no answer': 'CNCjs: brak odpowiedzi',
    'CNCjs: connected (read-only)': 'CNCjs: połączono (tylko odczyt)',
    # settings tabs
    'Picture': 'Obraz', 'Paper & board': 'Papier i tablica', 'Output': 'Wyjście', 'History': 'Historia',
    'Gallery': 'Galeria',
    'Turn': 'Obrót', 'Rotate left': 'Obróć w lewo', 'Rotate right': 'Obróć w prawo', 'Mirror': 'Odbicie',
    'Mouse tool on the picture': 'Narzędzie myszy na obrazie',
    'Face-aware detail (more dots on faces it finds)': 'Szczegóły twarzy (więcej kropek na znalezionych twarzach)',
    'Brush size': 'Rozmiar pędzla', 'Background': 'Tło', 'Cut out background': 'Wytnij tło',
    'Automatic (AI)': 'Automatycznie (AI)', 'Use the cut-out (white background)': 'Użyj wycięcia (białe tło)',
    'Clear brush strokes': 'Wyczyść pociągnięcia', 'Reset crop': 'Usuń kadr',
    'Drag a Subject box, press Cut out. If it gets something\nwrong, paint Keep / Remove strokes and press Cut out\n'
    'again. Removed areas show pale red.':
        'Obrysuj obiekt ramką i naciśnij Wytnij tło. Jeśli coś\npójdzie źle, zamaluj pędzlami Zostaw / Usuń i wytnij\n'
        'ponownie. Usunięte obszary są jasnoczerwone.',
    'Drag a Subject box, press Cut out. If it gets something\nwrong, paint Keep / Remove strokes and press Cut out\n'
    'again. Removed areas show pale red.\nAI button: pip install rembg':
        'Obrysuj obiekt ramką i naciśnij Wytnij tło. Jeśli coś\npójdzie źle, zamaluj pędzlami Zostaw / Usuń i wytnij\n'
        'ponownie. Usunięte obszary są jasnoczerwone.\nPrzycisk AI: pip install rembg',
    'Tone': 'Ton', 'Soft edge': 'Miękka krawędź', 'Brightness': 'Jasność', 'Contrast': 'Kontrast',
    'Sharpen': 'Wyostrzenie', 'Black point %': 'Punkt czerni %', 'White point %': 'Punkt bieli %',
    'Dots': 'Kropki', 'Pen width mm': 'Grubość pisaka mm', 'Stipples': 'Liczba kropek',
    'Suggest for this paper and pen': 'Zaproponuj dla papieru i pisaka',
    'Tone curve': 'Krzywa tonu', 'Contrast (gamma)': 'Kontrast (gamma)', 'gamma curve only': 'tylko krzywa gamma',
    'White cutoff': 'Próg bieli', '0-1, lighter = no dots': '0-1, jaśniej = bez kropek',
    'Darkness limit': 'Limit ciemności', '1 = off, 0.7 = softer blacks': '1 = wył., 0.7 = łagodniej',
    'Detail boost (brings out eyes etc.)': 'Wzmocnienie szczegółów (oczy itp.)',
    'Generations': 'Iteracje', 'stippling iterations': 'iteracje kropek',
    'Line': 'Linia', 'Line style': 'Styl linii', 'Second style': 'Drugi styl', 'Start at': 'Początek',
    'End at': 'Koniec', 'Smooth curves': 'Wygładzanie',
    'Skip white background (spiral, squiggle, Hilbert)': 'Pomiń białe tło (spirala, zygzak, Hilbert)',
    'Flowing: smooth parallel runs, shortest line. Classic: like earlier\nversions. Circles / Voronoi cells: a loop '
    'round every 4th dot.\nTree: branches out and back. Scribble: loops, bigger where dark.\nSpiral, Squiggle, '
    'Hilbert, Spiral of circles, Flow-field and Contour\nare patterns: Stipples sets their detail.\nA fixed start or '
    'end makes the line a little longer.\nSmooth curves rounds the corners: faster plots (light about 13 %,\nstrong '
    'about 35 %) but 2x / 4x more G-code lines.\nMore styles: drop a .py file into the styles folder.':
        'Płynny: gładkie równoległe przebiegi, najkrótsza linia. Klasyczny:\njak we wcześniejszych wersjach. Kółka / '
        'komórki Woronoja: pętla\nwokół co 4. kropki. Drzewo: gałęzie tam i z powrotem. Bazgroły:\npętle, większe w '
        'ciemnych miejscach. Spirala, Zygzak, Hilbert,\nSpirala kółek, Kreskowanie i Kontury to wzory: Liczba kropek\n'
        'ustala ich szczegółowość. Stały początek lub koniec trochę\nwydłuża linię. Wygładzanie zaokrągla narożniki: '
        'szybsze rysowanie\n(lekkie ok. 13 %, mocne ok. 35 %), ale 2x / 4x więcej linii G-code.\nWięcej stylów: wrzuć '
        'plik .py do folderu styles.',
    'Colour layers': 'Warstwy kolorów', 'Pens, in order': 'Pisaki, po kolei',
    'Empty = one pen. e.g. "black, red, blue" or #rrggbb: one drawing and\nG-code file per pen, lined up; swap the '
    'pen between files.':
        'Puste = jeden pisak. Np. "black, red, blue" albo #rrggbb: jeden rysunek\ni plik G-code na pisak, w jednym '
        'położeniu; zmieniaj pisak między plikami.',
    'Paper': 'Papier', 'Size': 'Rozmiar', 'Custom width mm': 'Własna szerokość mm',
    'Custom height mm': 'Własna wysokość mm', 'Margin mm': 'Margines mm', 'Border': 'Ramka',
    'Gap to border mm': 'Odstęp od ramki mm', 'frame hugs the picture': 'ramka przylega do obrazu',
    'Placement (G-code coordinates, home = 0,0)': 'Położenie (współrzędne G-code, home = 0,0)',
    'Paper centre X': 'Środek papieru X', '0 = under home': '0 = pod home',
    'Paper top edge Y': 'Górna krawędź papieru Y', 'your translate: -37': 'twoje przesunięcie: -37',
    'Machine': 'Maszyna', '$28 motor spacing': '$28 rozstaw silników', '$29 home below motors': '$29 home pod silnikami',
    'Area bottom (machine Y)': 'Dół obszaru (Y maszyny)', 'firmware: 500': 'firmware: 500',
    'Feed F mm/min': 'Posuw F mm/min', 'Feed in darkest areas': 'Posuw w najciemniejszych',
    'speed by area; = Feed: off': 'wg obszaru; = Posuw: wył.',
    '$120/$121 accel': '$120/$121 przyspieszenie', '$11 junction dev.': '$11 odchyłka narożna',
    'time estimate': 'szacowanie czasu',
    'Pause at the start point to insert the pen (M0)': 'Pauza w punkcie startu, aby włożyć pisak (M0)',
    'At the end: pause, then go home (remove the pen)': 'Na końcu: pauza, potem powrót do home (wyjmij pisak)',
    'Files': 'Pliki', 'Name': 'Nazwa', 'empty = picture name + dots + paper': 'puste = nazwa obrazu + kropki + papier',
    'G-code folder': 'Folder G-code', 'Other files folder': 'Folder innych plików',
    'Other files = SVG, preview, prepared picture, settings.\nEmpty = next to the picture.':
        'Inne pliki = SVG, podgląd, przygotowany obraz, ustawienia.\nPuste = obok obrazu.',
    'Plotter': 'Ploter', 'Plotter folder': 'Folder plotera', 'CNCjs address': 'Adres CNCjs', 'CNCjs secret': 'Sekret CNCjs',
    'Secret = the "secret" line of ~/.cncrc on the Pi. Saved in {file} in your home folder, used only to read the '
    'plotter\'s state. Nothing is sent to the Uno.':
        'Sekret = wiersz "secret" z ~/.cncrc na Pi. Zapisany w {file} w twoim folderze domowym, używany tylko do '
        'odczytu stanu plotera. Nic nie jest wysyłane do Uno.',
    'Save': 'Zapisz', 'Send to plotter': 'Wyślij do plotera', 'Check GRBL $$': 'Sprawdź GRBL $$',
    'Follow the plotter in the Simulator view': 'Śledź ploter w widoku Symulator',
    'Every change, oldest first. Click a step to go back (or forward) to it.':
        'Każda zmiana, od najstarszej. Kliknij krok, aby do niego wrócić (lub przejść naprzód).',
    'Past drawings, newest first. Pick one to bring its settings back.':
        'Poprzednie rysunki, od najnowszego. Wybierz jeden, aby przywrócić jego ustawienia.',
    'Use these settings': 'Użyj tych ustawień', 'Open picture too': 'Otwórz też obraz', 'Show files': 'Pokaż pliki',
    'Remove': 'Usuń',
    # mouse tools
    'Crop - drag a rectangle': 'Kadr - przeciągnij prostokąt',
    'Subject - drag a box around it': 'Obiekt - obrysuj go ramką',
    'Keep brush - paint what must stay': 'Pędzel Zostaw - zamaluj, co ma zostać',
    'Remove brush - paint background': 'Pędzel Usuń - zamaluj tło',
    'More detail brush - more dots here': 'Pędzel Więcej - więcej kropek tutaj',
    'Less detail brush - fewer dots here': 'Pędzel Mniej - mniej kropek tutaj',
    'No detail brush - leave this white': 'Pędzel Pusto - zostaw białe',
    'Second style brush - paint where it goes': 'Pędzel Drugi styl - zamaluj, gdzie ma być',
    # under Generate, cards, zoom, views
    'Generate   (F5)': 'Generuj   (F5)',
    'Re-export with the current paper / placement / machine': 'Eksportuj ponownie (papier / położenie / maszyna)',
    'Open a picture to start': 'Otwórz obraz, aby zacząć',
    'Safe to plot: the paper is inside the firmware drawing area.':
        'Można rysować: papier mieści się w obszarze rysowania firmware.',
    'Paper sticks out of the drawing area: a line near its edge would be refused. Move or shrink it.':
        'Papier wystaje poza obszar rysowania: linia przy jego brzegu zostałaby odrzucona. Przesuń go lub zmniejsz.',
    'NOT SAFE: the last export leaves the drawing area (no G-code written).':
        'NIEBEZPIECZNE: ostatni eksport wychodzi poza obszar rysowania (nie zapisano G-code).',
    'Cannot check plot safety: {e}': 'Nie można sprawdzić bezpieczeństwa: {e}',
    'Plot time': 'Czas rysowania', 'Long jumps': 'Długie skoki', 'Board': 'Tablica',
    '✓ Safe': '✓ Bezpieczne', '! Check': '! Sprawdź', '✗ Not safe': '✗ Niebezpieczne',
    'Zoom': 'Powiększenie', 'Preview': 'Podgląd', 'Variants': 'Warianty', 'Result': 'Wynik',
    'Before/after': 'Przed/po', 'Simulator': 'Symulator', 'What the dots see': 'Co widzą kropki',
    'Quick preview': 'Szybki podgląd', 'Before / after': 'Przed / po', 'Board placement': 'Położenie na tablicy',
    'Plot simulator': 'Symulator rysowania',
    'Zoom x{z} (drag to move, double-click to fit)   ': 'Powiększenie x{z} (przeciągnij, by przesunąć; dwuklik dopasowuje)   ',
    'Zoom works on the Dots, Preview and Result views.': 'Powiększenie działa w widokach Kropki, Podgląd i Wynik.',
    '1. Open a picture.  2. Crop it and cut out the background (Picture tab).  3. Adjust the Drawing settings while '
    'watching the Dots view and the Preview.  4. Choose paper and placement.  5. Generate.':
        '1. Otwórz obraz.  2. Wykadruj go i wytnij tło (karta Obraz).  3. Ustaw Rysunek, patrząc na widoki Kropki i '
        'Podgląd.  4. Wybierz papier i położenie.  5. Generuj.',
    # start screen
    'Start a drawing': 'Zacznij rysunek',
    'Open a photo, or start from a blank page for the pattern-art styles.':
        'Otwórz zdjęcie albo zacznij od pustej strony dla stylów wzorów.',
    'Open project...': 'Otwórz projekt...',
    'Tip: drop a picture or a .tspart project anywhere on this window.':
        'Wskazówka: upuść obraz albo projekt .tspart w dowolnym miejscu tego okna.',
    # canvases
    'Open a picture first': 'Najpierw otwórz obraz', 'No dots view: {e}': 'Brak widoku kropek: {e}',
    'Black = most dots, white = no dots': 'Czarne = najwięcej kropek, białe = bez kropek',
    'The quick preview appears here': 'Tu pojawi się szybki podgląd',
    'No quick preview: {e}': 'Brak szybkiego podglądu: {e}',
    'Draft with {n} dots while you adjust ...': 'Szkic z {n} kropkami, gdy zmieniasz ustawienia ...',
    'Rough preview with {n} dots on the paper - Generate makes the real one':
        'Przybliżony podgląd z {n} kropkami na papierze - Generuj tworzy prawdziwy',
    'The finished drawing appears here after Generate': 'Tu pojawi się gotowy rysunek po Generuj',
    'All pens mixed. Each pen has its own _preview.png and G-code file':
        'Wszystkie pisaki razem. Każdy pisak ma własny _preview.png i plik G-code',
    'Long jumps in red. Open the _preview.png at 100% to judge the real line density':
        'Długie skoki na czerwono. Otwórz _preview.png w 100%, by ocenić prawdziwą gęstość linii',
    'After Generate: drag across the picture to compare it with the drawing':
        'Po Generuj: przeciągnij po obrazie, aby porównać go z rysunkiem',
    'picture': 'obraz', 'drawing, real pen width': 'rysunek, prawdziwa grubość pisaka',
    'Drag across the view to move the divider. Same size as on the paper; the grey of the drawing is what the pen '
    'gives.': 'Przeciągnij po widoku, aby przesunąć podział. Ten sam rozmiar co na papierze; szarość rysunku to tyle, '
              'ile daje pisak.',
    'subject': 'obiekt', 'crop': 'kadr',
    'steep belts - motors may skip': 'strome pasy - silniki mogą gubić kroki',
    'firmware drawing area': 'obszar rysowania firmware', 'start': 'start',
    'paper {w} x {h} mm': 'papier {w} x {h} mm', 'Check the number fields\n{e}': 'Sprawdź pola liczbowe\n{e}',
    'The paper reaches outside the drawing area': 'Papier wychodzi poza obszar rysowania',
    'Changed since the last export - press Re-export to apply (the line shows the current G-code)':
        'Zmienione od ostatniego eksportu - naciśnij Eksportuj ponownie (linia pokazuje bieżący G-code)',
    'Compare': 'Porównaj',
    'Pick what to compare and press "Make variants": quick previews side by side. Click one to use its setting.':
        'Wybierz, co porównać, i naciśnij „Utwórz warianty”: szybkie podglądy obok siebie. Kliknij jeden, aby użyć '
        'jego ustawienia.',
    'Making {n} previews on {k} threads ...': 'Tworzę {n} podglądów na {k} wątkach ...',
    '{n} previews in {t}. Click one to use it.': 'Podglądy: {n}, czas {t}. Kliknij jeden, aby go użyć.',
    'Using {x}': 'Użyto: {x}',
    # plot simulator
    'Play': 'Odtwórz', 'Pause': 'Pauza', 'G-code line': 'Linia G-code', 'Go': 'Idź',
    'After Generate, the plot can be replayed here': 'Po Generuj rysowanie można tu odtworzyć',
    # status messages
    'Picture loaded. Crop it and cut out the background (Picture tab).':
        'Obraz wczytany. Wykadruj go i wytnij tło (karta Obraz).',
    'Cutting out the background ... (a few seconds)': 'Wycinam tło ... (kilka sekund)',
    'Auto-tune: trying contrast and white cutoff values ...':
        'Automatyczny ton: próbuję wartości kontrastu i progu bieli ...',
    'Auto-tune: contrast {g}, white cutoff {c}{gain}. Undo puts the old values back.':
        'Automatyczny ton: kontrast {g}, próg bieli {c}{gain}. Cofnij przywraca stare wartości.',
    ' (tone error {a} -> {b})': ' (błąd tonu {a} -> {b})',
    'Asking CNCjs for the GRBL settings ...': 'Pytam CNCjs o ustawienia GRBL ...',
    'Plotter connection saved.': 'Zapisano połączenie z ploterem.',
    'Copying to the plotter ...': 'Kopiuję na ploter ...',
    'CNCjs has no $$ values: connect the Uno in CNCjs first (it reads them when it connects).':
        'CNCjs nie ma wartości $$: najpierw połącz Uno w CNCjs (odczytuje je przy połączeniu).',
    'The settings match GRBL ($28, $29, $120, $11, $110/$111).':
        'Ustawienia zgadzają się z GRBL ($28, $29, $120, $11, $110/$111).',
    'The plotter has no G-code loaded.': 'Ploter nie ma wczytanego G-code.',
    'Differs from GRBL:': 'Różni się od GRBL:', '{lab}: tool {mine}, GRBL {theirs}': '{lab}: narzędzie {mine}, GRBL {theirs}',
    'Use the GRBL values in the tool? (Nothing is changed on the plotter.)':
        'Użyć wartości z GRBL w narzędziu? (Na ploterze nic się nie zmienia.)',
    'Could not save: {e}': 'Nie udało się zapisać: {e}', 'Not sent: {e}': 'Nie wysłano: {e}',
    'On the plotter: {name}. Load it in CNCjs.': 'Na ploterze: {name}. Wczytaj go w CNCjs.',
    'Sent to the plotter: {name}': 'Wysłano do plotera: {name}',
    'Check the settings first: {e}': 'Najpierw sprawdź ustawienia: {e}',
    'Plotter: {name} line {rec} of {tot} ({frac}), {state}, {left} left':
        'Ploter: {name} linia {rec} z {tot} ({frac}), {state}, zostało {left}',
    'Preset "{name}" loaded': 'Wczytano szablon „{name}”', 'Preset "{name}" saved': 'Zapisano szablon „{name}”',
    'Project saved: {name}': 'Zapisano projekt: {name}',
    'Blank page: {e}': 'Pusta strona: {e}', 'Auto-crop: {e}': 'Autokadrowanie: {e}', 'Picture: {e}': 'Obraz: {e}',
    'Suggest: {e}': 'Propozycja: {e}', 'Auto-tune: {e}': 'Automatyczny ton: {e}',
    'Blank page: pick an "Art:" line style in the Drawing tab; Stipples sets how intricate it is.':
        'Pusta strona: wybierz styl linii „Sztuka:” na karcie Rysunek; Liczba kropek ustala, jak bogaty jest wzór.',
    'Auto-crop: no face found{why}. Cut out the background or drag a Subject box first.':
        'Autokadrowanie: nie znaleziono twarzy{why}. Najpierw wytnij tło albo obrysuj obiekt ramką.',
    'Cropped round {what} to the shape of the paper. Drag a new crop to change it, or Reset crop.':
        'Wykadrowano wokół: {what}, w kształcie papieru. Przeciągnij nowy kadr, aby to zmienić, albo Usuń kadr.',
    'the face': 'twarz', 'the cut-out subject': 'wycięty obiekt', 'the Subject box': 'ramka obiektu',
    'Face-aware detail: 1 face found.': 'Szczegóły twarzy: znaleziono 1 twarz.',
    'Face-aware detail: {n} faces found.': 'Szczegóły twarzy: znalezione twarze: {n}.',
    'Face-aware detail: no face found in this picture.': 'Szczegóły twarzy: na tym obrazie nie ma twarzy.',
    'Done in {t}': 'Gotowe, czas: {t}', ' - about {t} left': ' - zostało ok. {t}',
    '{n} for {paper}, {pen} mm pen': '{n} dla {paper}, pisak {pen} mm',
    'Not a picture or project: {name}': 'To nie obraz ani projekt: {name}',
    'Wait until the current job is finished (or Cancel it), then open the picture.':
        'Poczekaj na koniec bieżącego zadania (albo je anuluj), potem otwórz obraz.',
    'Wait until the current job is finished (or Cancel it), then open the project.':
        'Poczekaj na koniec bieżącego zadania (albo je anuluj), potem otwórz projekt.',
    'Cut-out discarded: the picture changed while it was running. Press Cut out again.':
        'Wycięcie odrzucone: obraz zmienił się w trakcie. Naciśnij Wytnij tło jeszcze raz.',
    'Cut-out failed.': 'Wycinanie nie powiodło się.',
    'Background cut out. Check the pale red areas; fix them with Keep / Remove strokes and cut out again.':
        'Tło wycięte. Sprawdź jasnoczerwone obszary; popraw je pędzlami Zostaw / Usuń i wytnij ponownie.',
    'Re-exported with the current paper, placement and machine settings':
        'Wyeksportowano ponownie z bieżącymi ustawieniami papieru, położenia i maszyny',
    'Subject box set. Press "Cut out background".': 'Ramka obiektu ustawiona. Naciśnij „Wytnij tło”.',
    'Second-style area painted. Choose the "Second style" in the Drawing tab; see the Quick preview.':
        'Zamalowano obszar drugiego stylu. Wybierz „Drugi styl” na karcie Rysunek; zobacz Podgląd.',
    'Detail stroke added. See the Dots view.': 'Dodano pociągnięcie szczegółów. Zobacz widok Kropki.',
    'Stroke added. Press "Cut out background" to apply it.': 'Dodano pociągnięcie. Naciśnij „Wytnij tło”, aby je zastosować.',
    'Drop a picture (png, jpg, ...) or a .tspart project.': 'Upuść obraz (png, jpg, ...) albo projekt .tspart.',
    'Writing files ...': 'Zapisuję pliki ...',
    # dialogs
    'Save preset': 'Zapisz szablon', 'Preset name:': 'Nazwa szablonu:', 'Delete preset': 'Usuń szablon',
    'Only presets you saved yourself can be deleted.': 'Można usuwać tylko szablony zapisane przez siebie.',
    'Generate a drawing that fits the drawing area first.':
        'Najpierw wygeneruj rysunek, który mieści się w obszarze rysowania.',
    'GRBL settings': 'Ustawienia GRBL', 'Cut out': 'Wycinanie',
    'Choose the "Subject" tool and drag a box around the subject first.':
        'Najpierw wybierz narzędzie „Obiekt” i obrysuj obiekt ramką.',
    'No picture': 'Brak obrazu', 'Open a picture first.': 'Najpierw otwórz obraz.',
    'Check the settings': 'Sprawdź ustawienia', 'Outside the drawing area': 'Poza obszarem rysowania',
    'Open': 'Otwórz', 'Invalid value': 'Nieprawidłowa wartość', 'Could not open the picture': 'Nie można otworzyć obrazu',
    'Error': 'Błąd', 'All files': 'Wszystkie pliki', 'TSP art project': 'Projekt TSP art',
    'Files: drop a picture or .tspart project on the window.': 'Pliki: upuść obraz albo projekt .tspart na okno.',
    # result report
    'NOT SAFE TO PLOT as placed, so no G-code was written:':
        'NIEBEZPIECZNE do rysowania w tym położeniu, więc nie zapisano G-code:',
    'Move or shrink the paper (Paper & board tab), then press Re-export.':
        'Przesuń lub zmniejsz papier (karta Papier i tablica), potem naciśnij Eksportuj ponownie.',
    'Note: {path} is from an earlier export, not this one.': 'Uwaga: {path} pochodzi z wcześniejszego eksportu, nie z tego.',
    'Inside the firmware drawing area.': 'W obszarze rysowania firmware.',
    'Note: {names} changed since the line was computed - press Generate to apply those.':
        'Uwaga: od obliczenia linii zmieniono {names} - naciśnij Generuj, aby to zastosować.',
    'dots': 'kropek', 'detail': 'szczegółów',
    '{n} {what}, drawing {size} mm on {paper}. Line {m} m, longest jump {j} mm, {k} long jumps ({km} m, red in the '
    'Result view). Starts at {a}, ends at {b}.':
        '{n} {what}, rysunek {size} mm na {paper}. Linia {m} m, najdłuższy skok {j} mm, długich skoków: {k} ({km} m, '
        'czerwone w widoku Wynik). Start: {a}, koniec: {b}.',
    'Estimated plot time: about {t} min at F{f} (real plots usually take somewhat longer).':
        'Szacowany czas rysowania: ok. {t} min przy F{f} (w praktyce zwykle trochę dłużej).',
    'Colour layers, one G-code file per pen, in this order: {pens}. Plot them one after the other without moving the '
    'paper; change the pen at the pause at the start of each file. Times and line are for all pens.':
        'Warstwy kolorów, jeden plik G-code na pisak, w tej kolejności: {pens}. Rysuj je po kolei bez ruszania '
        'papieru; zmień pisak na pauzie na początku każdego pliku. Czasy i linia dotyczą wszystkich pisaków.',
    # help
    'Open picture': 'Otwórz obraz', 'Open project': 'Otwórz projekt', 'Save project': 'Zapisz projekt',
    'Ctrl+G or F5': 'Ctrl+G lub F5', 'Cancel the running job': 'Przerwij bieżące zadanie',
    'Show view 1 ... 8': 'Pokaż widok 1 ... 8', 'Undo / Redo': 'Cofnij / Ponów',
    'Mouse wheel on a view': 'Kółko myszy na widoku', 'Zoom (dots, quick preview, result)': 'Powiększenie (kropki, podgląd, wynik)',
    'Drag / double-click': 'Przeciągnij / dwuklik', 'Move the zoomed view / fit it again': 'Przesuń powiększony widok / dopasuj',
    '1  Picture: open a picture (or drop it on the window), crop it, cut out the background.':
        '1  Obraz: otwórz obraz (albo upuść go na okno), wykadruj, wytnij tło.',
    '2  Drawing: pick a line style and dots; watch the quick preview.':
        '2  Rysunek: wybierz styl linii i kropki; patrz na szybki podgląd.',
    '3  Paper: paper size, margin and where it hangs on the board.':
        '3  Papier: rozmiar, margines i miejsce na tablicy.',
    '4  Generate (F5): computes the line and writes the G-code.': '4  Generuj (F5): oblicza linię i zapisuje G-code.',
    '5  Send: copy the G-code to the plotter (Output tab).': '5  Wyślij: skopiuj G-code na ploter (karta Wyjście).',
    'The bar under the menu shows where you are: click a step to go there.':
        'Pasek pod menu pokazuje, gdzie jesteś: kliknij krok, aby do niego przejść.',
    # drop-down labels (the stored values stay English keys)
    'Anywhere (shortest line)': 'Dowolnie (najkrótsza linia)', 'Bottom of the drawing': 'Dół rysunku',
    'Top of the drawing': 'Góra rysunku', 'Left side': 'Lewa strona', 'Right side': 'Prawa strona',
    'Closest to home': 'Najbliżej home',
    '(none - one style)': '(brak - jeden styl)', 'Flowing (shorter line)': 'Płynny (krótsza linia)',
    'Classic (as before)': 'Klasyczny (jak dawniej)', 'Circles (loops, halftone look)': 'Kółka (pętle, wygląd rastra)',
    'Voronoi cells (stained glass)': 'Komórki Woronoja (witraż)', 'Spiral': 'Spirala',
    'Squiggle rows': 'Rzędy zygzaków', 'Hilbert curve (maze look)': 'Krzywa Hilberta (labirynt)',
    'Contour drawing (sketch)': 'Kontury (szkic)', 'Outline + fill (drawn look)': 'Kontur + wypełnienie (rysunek)',
    'Scribble (loopy, hand-drawn)': 'Bazgroły (pętelki, odręcznie)', 'Spiral of circles': 'Spirala kółek',
    'Tree trace (branches)': 'Drzewo (gałęzie)', 'Flow-field hatching (engraving)': 'Kreskowanie polem (rycina)',
    'Harmonograph (pendulum curve)': 'Harmonograf (krzywa wahadła)', 'Spiral dots (halftone)': 'Kropki spiralne (raster)',
    'Art: spirograph (no picture)': 'Sztuka: spirograf (bez obrazu)', 'Art: rose curve (no picture)': 'Sztuka: rozeta (bez obrazu)',
    'Art: dragon curve (no picture)': 'Sztuka: krzywa smoka (bez obrazu)',
    'Art: Koch snowflake (no picture)': 'Sztuka: płatek Kocha (bez obrazu)',
    'Off': 'Wyłączone', 'Light': 'Lekkie', 'Strong': 'Mocne',
    'Gamma (set by hand)': 'Gamma (ręcznie)', 'Ink-aware (pen width and dots)': 'Wg tuszu (grubość pisaka i kropki)',
    'No border': 'Bez ramki', 'Plain frame': 'Zwykła ramka', 'Double frame': 'Podwójna ramka',
    'Wavy frame': 'Falista ramka', 'Meander (Greek key)': 'Meander (grecki)',
}

# hover help (tips.TIPS), by its English text
PL.update({
    'Line width of your pen in mm. Used for the previews, the ink-aware tone and "Suggest". Typical fineliner: 0.1 '
    'to 0.3.': 'Grubość linii pisaka w mm. Używana w podglądach, w tonie wg tuszu i w „Zaproponuj”. Typowy cienkopis: '
               '0.1 do 0.3.',
    'How many dots (or how much detail for patterns). More = darker, finer and slower. A4 with a 0.1 mm pen: about '
    '30,000.': 'Ile kropek (albo jak szczegółowy wzór). Więcej = ciemniej, drobniej i wolniej. A4 z pisakiem 0.1 mm: '
               'ok. 30 000.',
    'Stippling iterations: more spreads the dots more evenly but takes longer. 30 to 60 is plenty.':
        'Iteracje rozmieszczania: więcej = równiejsze kropki, ale dłużej. 30 do 60 wystarczy.',
    'Contrast of the tone curve. Higher = dark areas get many more dots than light ones. Typical 2 to 3.':
        'Kontrast krzywej tonu. Wyżej = ciemne miejsca dostają dużo więcej kropek niż jasne. Zwykle 2 do 3.',
    'Gamma: you set the contrast. Ink-aware: worked out from the pen width and dot count so the darkest areas get as '
    'dark as the pen allows.': 'Gamma: kontrast ustawiasz sam. Wg tuszu: liczony z grubości pisaka i liczby kropek, '
                               'tak by najciemniejsze miejsca były tak ciemne, jak pozwala pisak.',
    'Areas lighter than this get no dots at all (0 to 1). 0.02 keeps white paper clean; raise it for a cleaner '
    'background.': 'Miejsca jaśniejsze od tego nie dostają kropek (0 do 1). 0.02 zostawia biały papier czysty; '
                   'podnieś dla czystszego tła.',
    'Caps the darkness so black areas keep some texture. 1 = off, 0.7 = softer blacks.':
        'Ogranicza ciemność, by czarne miejsca zachowały fakturę. 1 = wył., 0.7 = łagodniejsza czerń.',
    'Local contrast boost (CLAHE): brings out eyes and features that are close in brightness to their surroundings.':
        'Wzmocnienie lokalnego kontrastu (CLAHE): wydobywa oczy i rysy o jasności zbliżonej do otoczenia.',
    'How the single line is drawn. Dot styles join stippled dots; patterns (spiral, squiggle, ...) draw the tone '
    'along a fixed path.': 'Jak rysowana jest pojedyncza linia. Style kropkowe łączą kropki; wzory (spirala, '
                           'zygzak, ...) oddają ton wzdłuż stałej ścieżki.',
    'A second style for the area painted with the "Second style" brush (Picture tab). The two lines are joined into '
    'one.': 'Drugi styl dla obszaru zamalowanego pędzlem „Drugi styl” (karta Obraz). Obie linie łączą się w jedną.',
    'Where the line starts. "Closest to home" keeps the first move short.':
        'Gdzie zaczyna się linia. „Najbliżej home” skraca pierwszy ruch.',
    'Where the line ends, e.g. near the edge so the pen can be lifted off easily.':
        'Gdzie kończy się linia, np. przy brzegu, by łatwo zdjąć pisak.',
    'Rounds the corners of the line: faster plots (light about 13 %, strong about 35 %), but 2x / 4x more G-code '
    'lines.': 'Zaokrągla narożniki linii: szybsze rysowanie (lekkie ok. 13 %, mocne ok. 35 %), ale 2x / 4x więcej '
              'linii G-code.',
    'Pattern styles leave out the white background instead of tracing over it.':
        'Style wzorów pomijają białe tło zamiast je obrysowywać.',
    'Colour layers: list your pens, e.g. "black, red, blue". Each pen gets its own drawing and G-code file, lined '
    'up. Empty = one pen.': 'Warstwy kolorów: wypisz pisaki, np. "black, red, blue". Każdy pisak dostaje własny '
                            'rysunek i plik G-code, w jednym położeniu. Puste = jeden pisak.',
    'Paper size. Custom uses the width and height below.': 'Rozmiar papieru. Custom używa szerokości i wysokości poniżej.',
    'Portrait or landscape.': 'Pionowo albo poziomo.',
    'Custom paper width in mm.': 'Własna szerokość papieru w mm.', 'Custom paper height in mm.': 'Własna wysokość papieru w mm.',
    'Empty border round the drawing on the paper, in mm.': 'Pusty margines wokół rysunku na papierze, w mm.',
    'A frame drawn in the same line round the picture: plain, double, wavy or meander. Re-export applies it without '
    'Generate.': 'Ramka rysowana tą samą linią wokół obrazu: zwykła, podwójna, falista albo meander. Eksportuj '
                 'ponownie dodaje ją bez Generuj.',
    'Space between the frame and the drawing in mm.': 'Odstęp między ramką a rysunkiem w mm.',
    'Where the middle of the paper is, left-right, in G-code mm (0 = under home).':
        'Gdzie jest środek papieru w poziomie, w mm G-code (0 = pod home).',
    'Where the top edge of the paper is in G-code mm (negative = above home).':
        'Gdzie jest górna krawędź papieru w mm G-code (ujemne = nad home).',
    'Distance between the two motor pulleys ($28). Live value: 645.': 'Odległość między kołami silników ($28). '
                                                                      'Wartość na maszynie: 645.',
    'How far below the motors the pen is at home ($29). Live value: 174.4.':
        'Jak nisko pod silnikami jest pisak w home ($29). Wartość na maszynie: 174.4.',
    'Lowest point the firmware allows (machine Y). Firmware: 500.': 'Najniższy punkt dozwolony przez firmware (Y '
                                                                    'maszyny). Firmware: 500.',
    'Drawing speed F in mm/min. Plots are limited by acceleration, so above about 600 it changes little.':
        'Prędkość rysowania F w mm/min. Rysowanie ogranicza przyspieszenie, więc powyżej ok. 600 niewiele to zmienia.',
    'Speed in the darkest areas. Lower than Feed = slower where the line is dense. Same as Feed = off.':
        'Prędkość w najciemniejszych miejscach. Mniej niż Posuw = wolniej tam, gdzie linia jest gęsta. Tyle co Posuw '
        '= wył.',
    '$120/$121 acceleration, for the time estimate.': 'Przyspieszenie $120/$121, do szacowania czasu.',
    '$11 junction deviation, for the time estimate.': 'Odchyłka narożna $11, do szacowania czasu.',
    'The G-code stops (M0) at the start point so you can put the pen in.':
        'G-code zatrzymuje się (M0) w punkcie startu, żeby włożyć pisak.',
    'At the end: pause, then go back home. Off = stay where the line ends.':
        'Na końcu: pauza, potem powrót do home. Wył. = zostaje tam, gdzie kończy się linia.',
    'File name for the drawing (empty = picture name plus dots and paper).':
        'Nazwa pliku rysunku (puste = nazwa obrazu plus kropki i papier).',
    'Folder for the SVG, previews and settings file.': 'Folder na SVG, podglądy i plik ustawień.',
    'Folder for the G-code: the plotter share (\\\\polargraph\\gcode) for CNCjs.':
        'Folder na G-code: udział plotera (\\\\polargraph\\gcode) dla CNCjs.',
    'Softens the edge of the cut-out so the drawing fades out instead of stopping hard.':
        'Zmiękcza brzeg wycięcia, by rysunek zanikał zamiast urywać się ostro.',
    'Lighter or darker picture before the tone curve.': 'Jaśniejszy albo ciemniejszy obraz przed krzywą tonu.',
    'More or less contrast in the picture before the tone curve.': 'Więcej albo mniej kontrastu przed krzywą tonu.',
    'Crisper edges, eyes and hair (unsharp mask). 30 to 60 suits most photos.':
        'Ostrzejsze krawędzie, oczy i włosy (maska wyostrzająca). 30 do 60 pasuje do większości zdjęć.',
    'Levels: this % of grey and darker becomes pure black.': 'Poziomy: ten % szarości i ciemniej staje się czystą czernią.',
    'Levels: this % of grey and lighter becomes pure white.': 'Poziomy: ten % szarości i jaśniej staje się czystą bielą.',
    'Finds faces and gives them more dots.': 'Znajduje twarze i daje im więcej kropek.',
    'Use the cut-out: the removed background becomes white paper.': 'Użyj wycięcia: usunięte tło staje się białym papierem.',
    'Drag a rectangle to crop the picture.': 'Przeciągnij prostokąt, aby wykadrować obraz.',
    'Drag a box round the subject, then press "Cut out background".': 'Obrysuj obiekt ramką, potem naciśnij „Wytnij tło”.',
    'Paint what must stay, then press "Cut out background" again.': 'Zamaluj, co ma zostać, potem znowu „Wytnij tło”.',
    'Paint background that should go, then press "Cut out background" again.':
        'Zamaluj tło do usunięcia, potem znowu „Wytnij tło”.',
    'Paint areas that should get more dots (3x).': 'Zamaluj miejsca, które mają dostać więcej kropek (3x).',
    'Paint areas that should get fewer dots (1/3).': 'Zamaluj miejsca, które mają dostać mniej kropek (1/3).',
    'Paint areas that must stay white.': 'Zamaluj miejsca, które mają zostać białe.',
    'Paint where the second line style (Drawing tab) is drawn.': 'Zamaluj, gdzie ma być drugi styl linii (karta Rysunek).',
})

# 2026-12-08: signature, flatbed plotters, subject styles
PL.update({
    'Your name or initials, written under the drawing in the same line. Empty = none.':
        'Twoje imię lub inicjały, napisane pod rysunkiem tą samą linią. Puste = brak.',
    'Height of a capital letter of the signature, in mm.': 'Wysokość wielkiej litery podpisu, w mm.',
    'Handwriting (script) or plain single-stroke letters.': 'Pismo odręczne albo proste litery z jednej kreski.',
    'Signature under the drawing, at the right or the left.': 'Podpis pod rysunkiem, po prawej albo po lewej.',
    'Hanging plotter (polargraph) or flatbed XY plotter.': 'Ploter wiszący (polargraf) albo płaski ploter XY.',
    'Flatbed: how far the pen can move left to right, in mm.': 'Ploter płaski: jak daleko pisak jedzie od lewej do prawej, w mm.',
    'Flatbed: how far the pen can move front to back, in mm.': 'Ploter płaski: jak daleko pisak jedzie od przodu do tyłu, w mm.',
    'Flatbed: on most plotters Y = 0 is at the bottom and grows away from you.':
        'Ploter płaski: w większości ploterów Y = 0 jest na dole i rośnie od ciebie.',
    'Silhouette + fill (subject outlined)': 'Sylwetka + wypełnienie (obrys postaci)',
    'Strong outline + fill (bold edges)': 'Mocny kontur + wypełnienie (wyraźne krawędzie)',
    'A clean outline round the subject, dots only inside it. Best after a cut-out.':
        'Czysty obrys wokół postaci, kropki tylko w środku. Najlepiej po wycięciu tła.',
    'Bolder lines along the outline and the features, fewer dots for the shading.':
        'Wyraźniejsze linie wzdłuż konturu i rysów twarzy, mniej kropek na cienie.',
    'The subject is on white: a clean outline round it, dots inside.':
        'Postać jest na białym tle: czysty obrys wokół niej, kropki w środku.',
    'Bold lines for its outline and features.': 'Wyraźne linie konturu i rysów.',
    'Choose a style': 'Wybierz styl',
    'Open a picture first: the previews show it in each style.': 'Najpierw otwórz obraz: podglądy pokazują go w każdym stylu.',
    'Suits this picture': 'Pasuje do tego obrazu',
    'Choose...': 'Wybierz...',
    'Signature': 'Podpis', 'Signature size mm': 'Wielkość podpisu mm', 'Signature letters': 'Litery podpisu',
    'Signature place': 'Miejsce podpisu', 'Handwriting': 'Pismo odręczne', 'Plain': 'Proste',
    'Bottom right': 'Na dole po prawej', 'Bottom left': 'Na dole po lewej',
    'in the same line, under the drawing': 'tą samą linią, pod rysunkiem',
    'working ...': 'pracuję ...',
})
