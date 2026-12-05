# TSP art tool - architecture and constraints

Read this first.

## Files
| File | Role |
|---|---|
| `tsp_core.py` | Engine, no GUI. Also a CLI for already-prepared images. |
| `line_styles.py` | Line styles that are not a plain TSP path: spiral, squiggle rows, Hilbert curve, contour drawing, circles and Voronoi cells. No GUI. |
| `history.py` | Undo/redo stack (`History`) and `Ref` (compare a mask by identity). Labels, `timeline()` and `jump()` for the History tab. No GUI. |
| `style_registry.py`, `styles/` | Line-style plugins: `LineStyle(key, label, kind, make)`; every `styles/*.py` not starting with `_` is imported and calls `register()`. `styles.BUNDLED` lists them for the frozen exe (built with `--collect-submodules styles`). Kinds: `tsp` (dots → path), `loop`, `pattern` (no dots; `skip_white` leaves out white background). |
| `machine.py` | **Used outside this repo** by `polargraph	ools\gcode_check.py` (with `tsp_core.plot_times`): keep these names and signatures stable. `MachineConfig`: `$28`, `$29`, firmware drawing area, steep zone, accel, junction; `parse_grbl_settings`, `grbl_differences` ($$ vs the tool). No GUI. |
| `models/` | YuNet face model (OpenCV `FaceDetectorYN`) for face-aware detail; packed into the exe. |
| `gallery.py` | Gallery of past drawings: `~/.tsp_gui_gallery/<time>_<name>/` with `thumb.png` + `entry.json` (form fields, picture edits, result info), written atomically, pruned to 300. No GUI. |
| `cncjs.py` | Plotter link. Read-only CNCjs web API (`GET /api/controllers`, HS256 token from the `~/.cncrc` secret in an `Authorization` header): sender progress and the `$$` values CNCjs read at connect. Never writes to the serial port or opens a port (that resets the Uno). Atomic copy to the share + thumbnail in hidden `.thumbs/`. Connection details in `~/.tsp_gui_cncjs.json`, never in the form fields. No GUI. |
| `project_file.py` | Save/open a `.tspart` project (zip: settings, picture edits, original picture, mask, computed line). No GUI. |
| `plot_sim.py` | The "Plot simulator" view (tkinter widget, main thread only). |
| `tsp_gui.py` | tkinter window. Imports `tsp_core as core`. All heavy work in worker threads. |
| `tests/` | pytest. `test_core.py` (engine and styles), `test_extras.py` (history, project files, timing), `test_golden.py` (exact regression; regenerate with `python tests/test_golden.py --update` only for intentional changes), `test_gui_flow.py` (real tkinter, skipped when unavailable), `test_thread_safety.py` (static check that worker threads only use the queue). |
| `CHECKLIST.md` | Manual click-through check of the window. |
| `build_exe.bat` | PyInstaller one-file build -> `dist\TSPArt.exe`. |

The folder is a git repository (baseline v3 = first commit); each upgrade step is one commit.

## Pipeline (tsp_core)
1. **Picture prep**: `load_photo` (EXIF turn, max 3000 px) -> `orient` (rotate/mirror) ->
   `compute_mask` (OpenCV GrabCut at <= 600 px from subject box + keep/remove strokes; or
   `compute_mask_ai` with optional rembg) -> `prepare` (brightness/contrast, mask with soft edge
   onto white, crop) -> grey PIL image.
   All crop/box/stroke coordinates are fractions (0..1) of the *oriented* image, so they are
   resolution independent; rotating or mirroring clears them and the mask.
2. **Density**: `density` (resize to working res, optional CLAHE detail boost that keeps white
   >= 250 white, white cutoff, darkness limit, then the tone curve). Tone curve `tone_model`:
   'gamma' (default 2.5, because line darkness on paper grows with sqrt(dot density)) or
   'ink' (`ink_level`: coverage 1 - exp(-pen/spacing), solved so the chosen dot count adds up;
   the log line says how dark the darkest areas can get).
3. **Line** (`compute`, by `line_style`):
   - Dot styles 'flowing', 'classic': `stipple` (weighted Voronoi, Lloyd, coarse-to-fine) ->
     `tsp_path` (greedy-edge or Hilbert start, then 2-opt + Or-opt on 8 nearest neighbours
     with pruning and a work queue; optional fixed first/last point via `_endpoint`).
   - Loop styles 'circles', 'cells': stipple a quarter of the dots, TSP them, then a loop
     round each dot (`line_styles.circles_path` / `cells_path`).
   - Pattern styles 'spiral', 'squiggle', 'hilbert', 'contour': no stippling; `stipples` only
     sets the detail (row spacing = `LINE_SPACING` x the spacing of that many dots).
   `compute` also returns `tone` (blurred darkness at each point, for speed by area) and
   `jumps` (which moves are long jumps; `jump_mask` compares a move with the local dot spacing).
4. **Placement**: `place` -> `fit_params` (fit on paper minus margin, centred, like
   `vpype layout -m`), `smooth_line` ('smooth': Chaikin corner cutting, 1 or 2 passes),
   `paper_to_work`, `work_to_machine`, `check_area`, `point_feeds` (speed by area: F per point
   from `feed` to `feed_dark`, rounded to 50 with hysteresis), `plot_times` / `plot_minutes`.
5. **Export**: `place` (fast, no recompute; used for re-export) and `export` (writes
   .gcode, .svg, _preview.png, _prepared.png, _settings.txt). `gcode_line_numbers` maps each
   point to its G-code line (used by the simulator's "G-code line" box).
`compute(gray, s, quick=...)` runs 2-3; `quick=True` is the ~6000-dot live preview.

### Plot time model
`plot_times` follows grbl-polargraph's `planner.c`: every junction uses the
junction-deviation formula with cos clamped to -0.999999 (a full reversal stops; there is no
straight-line shortcut), entry speeds are limited by both blocks' nominal speeds, trapezoids
with $120 acceleration. TSP moves are short (about 1 mm), so plots are acceleration-limited:
F above about 600-700 mm/min barely changes the time, while smoothing (gentler corners) and a
higher $120 do. The firmware scales acceleration per motor (pen accel >= $120), so real plots
can be a little faster than the estimate in places and slower elsewhere (serial streaming).

## GUI (tsp_gui)
- Top bar: Open picture, Open/Save project (.tspart), Undo/Redo (also Ctrl+Z, Ctrl+Y,
  Ctrl+Shift+Z), presets.
- Tabs: Picture (mouse tools crop/box/keep/remove, more/less/no detail brushes, face-aware
  detail, cut-out, tone sliders), Drawing, Paper & board, Output (folders; Plotter: share,
  CNCjs address and secret, Send, Check GRBL $$, Follow), History, Gallery.
- Views: Picture editor, What the dots see (`density_view`), Quick preview (a draft at 80 ms
  while sliders move, then the quick one at 700 ms; stale jobs dropped by job id, long jumps
  in red), Variants (`core.variants` + `core.quick_image` on up to 6 threads; click = use it),
  Result (long jumps in red), Before / after (`render_true` at real pen width, drag divider),
  Board placement diagram, Plot simulator (replay, "go to G-code line", `follow()` for the
  real plotter).
- Multi-core: `_lloyd`'s nearest-dot search already uses every core (`workers=-1`, ~80% of
  Generate); variants run on threads (6 styles: 3.2 s one by one, 2.0 s threaded; a fresh
  process pool was slower, 4.4 s).
- Undo: every form field and tone slider has a trace that calls `_checkpoint`; picture edits
  (mouse up, turn, clear strokes, reset crop, new cut-out) call it too. After 600 ms of quiet
  the state (`_state`: fields, picture edits, mask by identity) is recorded if it changed.
  Opening a picture or project starts a new history.
- Threads: cut-out, quick preview and Generate run in daemon threads and talk to the UI **only**
  through `self.q` (polled every 100 ms by `_poll`). Worker code must never call tkinter.
- Settings persist in `~/.tsp_gui_settings.json`; user presets in `~/.tsp_gui_presets.json`.

## Machine constraints (never change these behaviours)
- Arduino Uno + CNC Shield v3, grbl-polargraph (GRBL 0.9j), G-code streamed by CNCjs on a Raspberry Pi.
- No pen lift: every drawing is ONE continuous line (the owner declined M0 pauses at long jumps, 2026-12-04).
- G-code format exactly: `G21` / `G90` / `G1 F<feed>` / `G0 X Y` to the start / `M0` /
  `G1 X Y` moves with 2 decimals (with ` F<feed>` appended only where speed by area changes
  the speed) / optional `M0` + `G0 X0.00 Y0.00` / `M2`.
  No comments, no blank lines, no other commands. Consecutive duplicate points (after rounding) dropped.
- Coordinates: G-code X=0 is home (middle of the board). Machine X = work X + $28/2,
  machine Y = work Y + $29 (Y grows downward). Firmware drawing area: machine X 60..$28-60,
  machine Y 80..500 (refused with error:33; Y < 150 = steep belts, warning only).
  Defaults $28=645, $29=174.4, accel 100 ($120/$121), $11=0.010,
  paper centre X 0, paper top edge Y -37 (= old vpype `layout -m 0mm a4` + `translate -105mm -37mm`).
- Windows 11, python.org Python. The .exe must build without optional packages (rembg optional).
- Pure Python + numpy/scipy/pillow/opencv only (no numba, no compiled helpers) - decision 2026-12-04.
  A stronger path finder (segment moves, wider neighbour lists) was tried on 2026-12-04 and
  gained only 0.1-0.5 % line length, so it was not kept; real gains would need a compiled
  solver such as LKH.
