# TSP art tool

[![tests](https://github.com/LosPiotros/tsp-art-tool/actions/workflows/tests.yml/badge.svg)](https://github.com/LosPiotros/tsp-art-tool/actions/workflows/tests.yml)

**Polargraph project:** **TSP art tool** · [Android app](https://github.com/LosPiotros/tsp-art-android) · [grbl firmware](https://github.com/LosPiotros/polargraph-grbl) · [Raspberry Pi side](https://github.com/LosPiotros/polargraph-pi)

A Windows program that turns a photo into **one continuous line** and writes it as G-code for a
**polargraph**: a pen plotter that hangs from two motors on a wall or board. The pen never lifts,
so the whole picture is drawn in a single stroke.

![One photo in eight line styles](docs/screenshots/styles.png)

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

![The window with a photo open](docs/screenshots/picture.png)

## What you see

| Result | Before / after | Plot simulator |
|---|---|---|
| ![Result](docs/screenshots/result.png) | ![Before and after](docs/screenshots/before-after.png) | ![Simulator](docs/screenshots/simulator.png) |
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

| File | What it is |
|---|---|
| `name.gcode` | The plot: `G0` to the start, `M0` pause to put the pen in, `G1` moves, `M2`. No arcs, no pen lifts. |
| `name.svg` | The drawing on the paper, in mm |
| `name_preview.png` | The drawing at real pen width |
| `name_settings.txt` | Every setting and the results |

## More

- [README.txt](README.txt): the full user guide
- [ARCHITECTURE.md](ARCHITECTURE.md): how the code is organised, and the machine limits
- Tests: `pip install -r requirements-dev.txt`, then `python -m pytest -q tests`
- Build the exe: `.\build_exe.bat` makes `dist\TSPArt.exe`. Pushing a tag like `v2026.12.31` builds it on GitHub and attaches it to a release.

## Licence

[MIT](LICENSE). Third-party parts: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Sample photo: NASA, public domain.
