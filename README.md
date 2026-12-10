# TSP art tool

[![tests](https://github.com/LosPiotros/tsp-art-tool/actions/workflows/tests.yml/badge.svg)](https://github.com/LosPiotros/tsp-art-tool/actions/workflows/tests.yml)

**Polargraph project:** **TSP art tool** · [Android app](https://github.com/LosPiotros/tsp-art-android) · [grbl firmware](https://github.com/LosPiotros/polargraph-grbl) · [Raspberry Pi side](https://github.com/LosPiotros/polargraph-pi)

A Windows program that turns a photo into **one continuous line** and writes it as G-code for a
**polargraph**: a pen plotter that hangs from two motors on a wall or board. The pen never lifts,
so the whole picture is drawn in a single stroke.

![One photo in eight line styles](.github/screenshots/styles.png)

## How it works

1. **Dots.** Dots are scattered over the photo: many where it is dark, few where it is light (*stippling*).
2. **One route.** The program finds the shortest path that visits every dot once. This is the
   *travelling salesman problem* (TSP), which gives the tool its name.
3. **Line style.** The route is drawn as it is, or turned into circles, spirals, hatching and more.
4. **Safety check.** Every point is checked against the area the plotter can safely reach,
   then the G-code is written.

## Getting started

**Easiest:** download `TSPArt.exe` from the [releases page](https://github.com/LosPiotros/tsp-art-tool/releases) and double-click it. No installation needed.

**From source** (Python 3.10 or newer):

```powershell
pip install -r requirements.txt
python tsp_gui.py
```

Then follow the steps along the top of the window:

| Step | What you do |
|---|---|
| 1 Picture | Open a photo. Crop it, cut out the background, adjust brightness and contrast. |
| 2 Drawing | Pick a line style and the number of dots. The *Quick preview* tab updates as you go. |
| 3 Paper | Paper size, margin and where the paper hangs on the board. |
| 4 Generate | Press **Generate (F5)**. The status line says **Safe to plot** when the drawing fits. |
| 5 Send | Save the G-code, or send it to the plotter's CNCjs. |

![The window with a photo open](.github/screenshots/picture.png)

## What you see

| Result | Before / after | Plot simulator |
|---|---|---|
| ![Result](.github/screenshots/result.png) | ![Before and after](.github/screenshots/before-after.png) | ![Simulator](.github/screenshots/simulator.png) |
| The finished line at real pen width, with plot time and line length | Drag the divider to compare photo and drawing | Replay the plot, or jump to a G-code line |

## Features

- **21 line styles:** Flowing, Classic, Tree trace, Scribble, Circles, Spiral dots, Voronoi cells, Spiral, Hilbert curve, Harmonograph, Squiggle rows, Spiral of circles, Contour drawing, Outline + fill, Flow-field hatching, Silhouette fill, Strong outline, plus pattern art that needs no photo (Spirograph, Rose, Dragon curve, Koch snowflake). New styles are drop-in files in `styles/`. **Choose...** next to Line style opens a picker with previews and recommended styles for your photo.
- **Picture tools:** crop, rotate, mirror, background cut-out with brushes, face-aware detail, auto-crop to the paper.
- **Colour layers:** one G-code file per pen, lined up on the same paper.
- **Borders:** plain, double, wavy or meander, drawn in the same line.
- **Signature:** your name or initials in a single-stroke Hershey font (script or plain), joined into the same line (Paper & board tab).
- **Machine profiles (engine and phone app):** hanging polargraph or flatbed XY plotter (A4 / A3 bed). The desktop window still sets up a polargraph.
- **SVG export** for other plotter software.
- **Faster dot placement** for smaller drawings (same result, fewer steps).
- **Safety:** G-code that would leave the plotter's drawing area is refused (**NOT SAFE TO PLOT**).
- **Plotter link:** copy the G-code to the CNCjs watch folder, compare grbl settings, follow the pen live. It never starts a plot by itself.
- Undo/redo, a gallery of every drawing, presets, `.tspart` project files, dark mode, English and Polish.

## Output

| File | When | What it is |
|---|---|---|
| `name.gcode` | always | The plot: `G0` to the start, `M0` pause to put the pen in, `G1` moves, `M2`. No arcs, no pen lifts, no comments (grbl 0.9j friendly). |
| `name.svg` | always | The drawing on the paper, in mm, for other plotter software |
| `name_preview.png` | switch, off by default | The drawing at real pen width (10 px per mm); view at 100%. Also writes `name_prepared.png` (the picture the dots were made from) and, for colour layers, `name_colour.png` |
| `name_settings.txt` | switch, off by default | Every setting used plus the results |

The two switches are in the **Output** tab: *Also save the preview pictures* and *Also save the settings file*.
Colour layers give one G-code (and SVG) per pen: `name_1-black.gcode`, `name_2-red.gcode`, ...

## User guide

### Setup

- **Exe:** download `TSPArt.exe` from the releases page, or build it yourself: double-click `build_exe.bat` and after a few minutes you get `dist\TSPArt.exe`. It is a big file (100-200 MB) and takes a few seconds to open; that is normal.
- **Python:** `pip install -r requirements.txt`, then `python tsp_gui.py`.
- **Optional:** `pip install rembg` enables the *Automatic (AI)* cut-out button (downloads a ~170 MB model the first time). Not included in the exe.

### Workflow

1. **Open picture...** (or drop a picture or `.tspart` project on the window). Phone photos are turned the right way up. *Open project / Save project* keep everything about a drawing in one `.tspart` file: the picture, crop, cut-out, settings and, after Generate, the line itself. Undo / Redo (Ctrl+Z / Ctrl+Y) step through your changes.
2. **Picture tab**
   - Rotate / mirror; crop tool: drag a rectangle on the picture.
   - Subject tool: drag a box round the subject and press *Cut out background*; removed areas turn pale red. Wrong somewhere? Paint with the Keep / Remove brush and cut out again.
   - Soft edge, brightness, contrast, sharpen, black point and white point sliders.
   - Auto-crop: crops to the paper's shape round the face (or the cut-out subject).
   - Second style brush: paint an area that gets the *Second style* (Drawing tab).
3. **Drawing tab:** watch the *What the dots see* and *Quick preview* views while you change things.
   - Pen width and dots (slider or type a number); *Suggest* picks a dot count for the paper and pen.
   - Contrast (gamma), white cutoff, darkness limit (lower = black areas keep some texture), detail boost.
   - Tone curve: *Gamma* (by hand) or *Ink-aware* (worked out from pen width, dots and paper size). *Auto-tune tone* (Ctrl+T) tries contrast and white cutoff values and keeps the best.
   - Line style, or **Choose...** for the picker with previews. For Spiral, Squiggle rows, Hilbert curve and Contour drawing the dot count only sets the detail.
   - Start at / End at: e.g. start at the bottom where the pen is easy to reach, end closest to home.
   - Smooth curves: *Light* or *Strong* rounds the corners. Plots get faster (about 13 % / 35 %) but the G-code has 2x / 4x as many lines.
   - Colour layers: type your pens in order (e.g. `black, red`). Plot the files one after the other and change the pen at the start pause.
4. **Paper & board tab:** paper size, orientation, margin, where the paper sits (default: centred under home, top edge at Y -37), `$28` / `$29`, feed rate, border, signature. The *Board placement* view shows paper, drawing, start point, home and the firmware drawing area. *Feed in darkest areas* lower than *Feed* = slower in dark parts for more ink; above about 600 changes little, try 300-400.
5. **Output tab:** name, folders (the G-code can go to its own folder) and the two file switches.
6. **Generate (F5):** about 20 s for 30,000 dots, 30 s for 50,000. The progress bar shows the step and the time left; the PC beeps when it is done. Changed only paper, placement, smoothing or machine settings? **Re-export (Ctrl+E)** writes new files in a second, without recomputing.

### Views

- **Long jumps** (straight moves much longer than the dot spacing round them) are red in the Quick preview and Result views. With no pen lift they are drawn too.
- **Plot simulator:** replays the drawing as the plotter draws it. Play, drag the timeline, or type a G-code line number (e.g. where a plot stopped) to see where the pen was.
- **Variants:** pick Line styles, Contrast or Corner rounding and press *Make variants* for quick previews side by side; click one to use it.
- **Before / after:** the picture next to the drawing at real pen width; drag the divider.
- **History tab:** every change; click one to go back to it. **Gallery tab:** every Generate with its settings; *Use these settings* brings them back, *Open picture too* also reopens the picture and its edits.
- **Presets** (top right): pick one, or set things up and *Save as preset...*.

### Plotter link (Output tab)

*Send to plotter...* copies the G-code to the plotter folder (`\\polargraph\gcode`) after showing a thumbnail; the file appears there whole or not at all. With the CNCjs secret pasted in (the `secret` line of `~/.cncrc` on the Pi), *Check GRBL $$* compares `$28`, `$29`, `$120`, `$11` and the max speed with what grbl reports, and *Follow the plotter* shows in the simulator how far the real plot is. All of this only reads from CNCjs; it never sends anything to the Uno.

**Safety check:** every point is compared with the firmware drawing area (machine X 60 to `$28`-60, machine Y 80 to 500). If anything is outside you get **NOT SAFE TO PLOT** and no G-code is written, because the firmware would refuse those moves with `error:33`.

### Window

- Menu bar (File, Edit, Drawing, View, Help) and a step bar: 1 Picture > 2 Drawing > 3 Paper > 4 Generate > 5 Send. The blue step is the next one; click a step to go there.
- Start screen with Open picture, Blank page, Open project and recent files.
- Click a section heading to fold it away. Sliders have a number box (type and press Enter); double-click a slider for its default.
- Mouse wheel zooms the Dots, Preview and Result views; drag to move, double-click or *Fit* to see all of it.
- Dark mode (top right or View menu). Polish interface: View > Language > Polski, then restart (only when the Polish texts file is present).
- Keyboard: Ctrl+O open, Ctrl+S save project, F5 Generate, Ctrl+E Re-export, Esc cancel, Ctrl+T auto-tune, Ctrl+1..8 views (Help > Keyboard shortcuts).
- Settings are remembered between runs.

## More

- [ARCHITECTURE.md](ARCHITECTURE.md): how the code is organised (`engine/` = picture to G-code, `gui/` = the window, `styles/` = line style plugins), and the machine limits
- Tests: `pip install -r requirements-dev.txt`, then `python -m pytest -q tests`. This includes a test that opens the real window and clicks through it by itself (about a minute).
- Build the exe: `.\build_exe.bat` makes `dist\TSPArt.exe`. Pushing a tag like `v2026.12.31` builds it on GitHub and attaches it to a release.

## Licence

[MIT](LICENSE). Third-party parts: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Sample photo: NASA, public domain.
