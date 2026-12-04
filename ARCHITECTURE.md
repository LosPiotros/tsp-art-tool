# TSP art tool - architecture and constraints

Read this first.

## Files
| File | Role |
|---|---|
| `tsp_core.py` | Engine, no GUI. Also a CLI for already-prepared images. |
| `tsp_gui.py` | tkinter window. Imports `tsp_core as core`. All heavy work in worker threads. |
| `tests/` | pytest. `test_core.py` (engine), `test_golden.py` (exact regression; regenerate with `python tests/test_golden.py --update` only for intentional changes), `test_gui_flow.py` (real tkinter, skipped when unavailable), `test_thread_safety.py` (static check that worker threads only use the queue). |
| `CHECKLIST.md` | Manual click-through check of the window. |
| `build_exe.bat` | PyInstaller one-file build -> `dist\TSPArt.exe`. |

## Pipeline (tsp_core)
1. **Picture prep**: `load_photo` (EXIF turn, max 3000 px) -> `orient` (rotate/mirror) ->
   `compute_mask` (OpenCV GrabCut at <= 600 px from subject box + keep/remove strokes; or
   `compute_mask_ai` with optional rembg) -> `prepare` (brightness/contrast, mask with soft edge
   onto white, crop) -> grey PIL image.
   All crop/box/stroke coordinates are fractions (0..1) of the *oriented* image, so they are
   resolution independent; rotating or mirroring clears them and the mask.
2. **Density**: `density` (resize to working res, optional CLAHE detail boost that keeps white
   >= 250 white, white cutoff, darkness limit, gamma). Gamma ~2.5 because line darkness on paper
   grows with sqrt(dot density).
3. **Stippling**: `stipple` - weighted Voronoi (Secord 2002) by Lloyd iterations on the pixel grid
   (cKDTree nearest-dot query per dark pixel, weighted centroids with bincount). Coarse-to-fine:
   the first 70 % (`COARSE_SHARE`) of the iterations run on a half-size density, the rest at full
   size (~2x faster, same fidelity/evenness). Seeded -> deterministic.
4. **Path**: `tsp_path(..., style=)` - open path through all dots. Start route: `greedy_order`
   (greedy edge matching, style 'flowing', default) or `hilbert_order` (style 'classic', the
   look of earlier versions). Then 2-opt (successor and predecessor side) and Or-opt (runs of
   1-3 points) on 8 nearest neighbours with neighbour-list pruning and a work queue
   (don't-look bits). Optional fixed first/last point (`_endpoint`: bottom/top/left/right of the
   drawing or closest to home); moves that would change a fixed end are skipped.
5. **Placement**: `fit_params` (fit image on paper minus margin, centred, like `vpype layout -m`),
   `paper_to_work`, `work_to_machine`, `check_area`, `plot_minutes` (GRBL planner estimate).
6. **Export**: `place` (fast, no recompute; used for re-export) and `export` (writes
   .gcode, .svg, _preview.png, _prepared.png, _settings.txt).
`compute(gray, s, quick=...)` runs 2-4; `quick=True` is the ~6000-dot live preview.

## GUI (tsp_gui)
- Tabs: Picture (mouse tools crop/box/keep/remove, cut-out, tone sliders), Drawing, Paper & board, Output.
- Views: Picture editor, What the dots see (`density_view`), Quick preview (debounced 700 ms,
  stale jobs dropped by job id), Result, Board placement diagram.
- Threads: cut-out, quick preview and Generate run in daemon threads and talk to the UI **only**
  through `self.q` (polled every 100 ms by `_poll`). Worker code must never call tkinter.
- Settings persist in `~/.tsp_gui_settings.json`; user presets in `~/.tsp_gui_presets.json`.

## Machine constraints (never change these behaviours)
- Arduino Uno + CNC Shield v3, grbl-polargraph (GRBL 0.9j), G-code streamed by CNCjs on a Raspberry Pi.
- No pen lift: every drawing is ONE continuous line.
- G-code format exactly: `G21` / `G90` / `G1 F<feed>` / `G0 X Y` to the start / `M0` /
  `G1 X Y` moves with 2 decimals / optional `M0` + `G0 X0.00 Y0.00` / `M2`.
  No comments, no blank lines, no other commands. Consecutive duplicate points (after rounding) dropped.
- Coordinates: G-code X=0 is home (middle of the board). Machine X = work X + $28/2,
  machine Y = work Y + $29 (Y grows downward). Firmware drawing area: machine X 60..$28-60,
  machine Y 80..500 (refused with error:33; Y < 150 = steep belts, warning only).
  Defaults $28=645, $29=174.4, accel 100 ($120/$121), $11=0.010,
  paper centre X 0, paper top edge Y -37 (= old vpype `layout -m 0mm a4` + `translate -105mm -37mm`).
- Windows 11, python.org Python. The .exe must build without optional packages (rembg optional).
- Pure Python + numpy/scipy/pillow/opencv only (no numba, no compiled helpers) - decision 2026-12-04.
