# TSP art tool

**Polargraph project:** **TSP art tool** · [grbl firmware](https://github.com/LosPiotros/polargraph-grbl) · [Raspberry Pi side](https://github.com/LosPiotros/polargraph-pi)

Turns a picture into **one continuous line** and ready-to-plot G-code for a polargraph with no pen lift. Windows desktop app (Python + Tkinter), also built as a single `TSPArt.exe`.

Picture → dots (stippling) → shortest tour through the dots (TSP) → line style → G-code checked against the firmware's drawing area.

## Features

**Picture**
- Crop, rotate, mirror. Phone photos are turned the right way up.
- Background cut-out with a subject box plus keep/remove brushes. Optional AI cut-out with `rembg`.
- Brightness, contrast, sharpen, black/white point, soft edge.
- Auto-crop to the paper's shape round the face or subject; face-aware detail.

**Drawing**
- Stipple count with *Suggest* for the paper and pen; *Ink-aware* tone curve or manual gamma; *Auto-tune tone*.
- **Line styles:** Flowing, Classic, Circles, Voronoi cells, Spiral, Squiggle rows, Hilbert curve, Contour drawing, Outline + fill, Scribble, Tree trace, Spiral dots, Flow-field hatching, and pattern art that needs no picture (Harmonograph, Spiral of circles, Spirograph, Rose, Dragon curve, Koch snowflake). New styles are drop-in files in `styles/`.
- Second-style brush, light/strong corner smoothing, choice of start and end point.
- **Colour layers:** one G-code file per pen, lined up on the same paper.
- Borders: plain, double, wavy or meander, drawn in the same line.

**Paper and machine**
- Paper size, orientation, margin and position on the board; `$28`/`$29` and feed rate.
- Slower feed in dark areas (speed by area).
- **Safety check:** every point is compared with the firmware drawing area, and anything outside shows **NOT SAFE TO PLOT**. The area is the rectangle of the flashed build (20221230). Build 20261206 also refuses a belt-tension zone near the top, which the tool only warns about (steep-belt warning above machine Y 150): after flashing it, a line there can still get `error:33`.
- Plot time estimate, line length, and long jumps highlighted in red.

**Views**
- What the dots see · Quick preview · Result · Before/after slider · Variants side by side.
- **Plot simulator:** replay the plot, scrub the timeline, or jump to a G-code line number.
- History (undo/redo) and Gallery (every Generate with its settings).

**Plotter link (read-only)**
- *Send to plotter* copies the G-code to the CNCjs watch folder (`\\polargraph\gcode`). The file appears whole or not at all.
- *Check GRBL `$$`* compares the machine settings with what grbl reports.
- *Follow the plotter* shows the live plot position in the simulator.
- Talks only to the CNCjs web API, never to the Uno directly.

**App**
- Menu bar, step bar, start screen, drag and drop, dark mode, keyboard shortcuts, hover help on every setting.
- `.tspart` project files (picture, edits, settings and the line), presets, *Re-export* without recomputing.
- English and Polish interface (*View › Language*).

## Output

| File | What |
|---|---|
| `name.gcode` | `G0` to start, `M0` pause to insert the pen, `G1` line, `M2`. No comments (grbl 0.9j friendly) |
| `name.svg` | the drawing on the paper, in mm |
| `name_preview.png` | true size at real pen width (10 px/mm) |
| `name_prepared.png` | the picture the dots were made from |
| `name_settings.txt` | every setting plus the results |

## Run

```powershell
pip install numpy scipy pillow opencv-python
python tsp_gui.py
```

- **Exe:** `.\build_exe.bat` builds `dist\TSPArt.exe`.
- **Tests:** `pip install pytest`, then `python -m pytest -q tests` (includes a test that clicks through the real window).

## Docs

- [README.txt](README.txt): full user guide and workflow
- [ARCHITECTURE.md](ARCHITECTURE.md): code map and machine constraints
- [CHECKLIST.md](CHECKLIST.md): manual test checklist
