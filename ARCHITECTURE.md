# TSP art tool - architecture and constraints

Read this first.

## Files
| File | Role |
|---|---|
| `engine/` | Everything with no tkinter: the drawing engine (picture -> dots -> line -> G-code) plus the plotter link and project files. The Android app can use all of it. |
| `gui/` | The desktop window's parts and helpers (tkinter). |
| `tsp_core.py` | Engine facade, no GUI: re-exports the public engine names (its `__all__`; no private helpers, no stdlib or third-party modules) for the window and tests (`import tsp_core as core`, `core.<name>`), plus the CLI for already-prepared images. The Android app imports the `engine.*` modules directly instead. The engine itself is split by stage (2026-12-08, code moved unchanged): `engine/defaults.py` (settings, defaults, papers, style lists), `engine/paper.py` (paper, placement, work/machine coordinates, area check, start/end points), `engine/image.py` (picture prep, cut-out, faces, auto-crop, regions), `engine/stipple.py` (density map, stippling), `engine/route.py` (TSP / Hilbert / greedy route, jumps, smoothing, plot time), `engine/export.py` (compute, previews, auto-tune, variants, G-code/SVG export), `engine/layers.py` (colour layers). Each imports only from the ones before it in this list. `engine.defaults` does not import the style plugins: its style tables (`LINE_STYLES`, `LINE_STYLE_LABELS`, ...) are built from `engine/style_registry.py` on first use. |
| `engine/types.py` | Shared types only: `Literal` vocabularies (`StyleKind`, `Smooth`, `Endpoint`, `MachineKind`, ...), array aliases (`Points`, `JumpMask`, `Polyline`, `PathJumps`), `ProgressFn`, the `CancelToken` protocol and the `Settings` / `PrepSettings` / `Computed` / `Placed` TypedDicts. Imports nothing from the engine. |
| `engine/opencv_support.py` | The optional OpenCV import: `has_cv2()`, `require_cv2(feature)` (raises `OpenCVMissing`, a ValueError with the install hint). Both scipy and OpenCV blurs stay in use on purpose: swapping either changes the G-code. |
| `requirements.txt`, `requirements-dev.txt` | The one dependency list (README, build_exe.bat and CI install from it). |
| `engine/line_styles.py` | Line styles that are not a plain TSP path: spiral, squiggle rows, Hilbert curve, contour drawing, circles and Voronoi cells. Also the public building blocks plugins use (`sample_darkness`, `zigzag_along`, `loops_around`, `chain_polylines`, `long_joins`, `skip_white`). No GUI. |
| `gui/history.py` | Undo/redo stack (`History`) and `Ref` (compare a mask by identity). Labels, `timeline()` and `jump()` for the History tab. No GUI. |
| `engine/style_registry.py`, `styles/` | Line-style plugins: `LineStyle(key, label, kind, make)`; every `styles/*.py` not starting with `_` is imported and calls `register()`. `styles.BUNDLED` lists them for the frozen exe (built with `--collect-submodules styles`). Kinds: `tsp` (dots → path), `loop`, `pattern` (no dots; `skip_white` leaves out white background). Plugins use only public names from `line_styles` and `styles.builtin`. `reset()` / `unregister()` are for tests. |
| `engine/machine.py` | `MachineConfig`: `$28`, `$29`, firmware drawing area, steep zone, accel, junction; `parse_grbl_settings`, `grbl_differences` ($$ vs the tool). No GUI. |
| `engine/models/` | YuNet face model (OpenCV `FaceDetectorYN`) for face-aware detail; packed into the exe. |
| `gui/gallery.py` | Gallery of past drawings: `~/.tsp_gui_gallery/<time>_<name>/` with `thumb.png` + `entry.json` (form fields, picture edits, result info), written atomically, pruned to 300. No GUI. |
| `engine/cncjs.py` | Plotter link. Read-only CNCjs web API (`GET /api/controllers`, HS256 token from the `~/.cncrc` secret in an `Authorization` header): sender progress and the `$$` values CNCjs read at connect. Never writes to the serial port or opens a port (that resets the Uno). Atomic copy to the share + thumbnail in hidden `.thumbs/`. Connection details in `~/.tsp_gui_cncjs.json`, never in the form fields. No GUI. |
| `engine/project_file.py` | Save/open a `.tspart` project (zip: settings, picture edits, original picture, mask, computed line). No GUI. |
| `engine/borders.py` | Decorative frames (plain, double, wavy, meander) as one closed loop round the picture; `content_margin` keeps the drawing inside the frame. No GUI. |
| `engine/colour.py` | Colour layers: `parse_pens` (up to 4 names or #rrggbb), `split` (absorbance NNLS: how much of each pen a pixel needs), `ink_shares`, `mix` (preview of the inks together). No GUI. |
| `gui/tips.py` | Hover help: `TIPS` (one text per setting, slider and mouse tool), `Tooltip`, `attach_all`. |
| `gui/translate.py`, `gui/i18n.py` | Interface language: `T()` looks the English text up in `PL`, the Polish table in `gui/i18n.py` (kept out of git; without it the window is English only) (templates for texts with numbers), `translate_tree` (labels, tabs, menus), `translating` (labels changed at run time), `Dialogs` (message boxes). Drop-down labels translated, stored keys unchanged. Language in View > Language, applied at the next start. |
| `gui/ui_prefs.py` | `~/.tsp_gui_ui.json`: recent files, theme, language, folded sections, window size/place, panel width. Never in presets, projects or the gallery. No GUI. |
| `gui/win_drop.py` | Files dropped from Explorer (ctypes `WM_DROPFILES` hook); the callback only queues the paths. |
| `gui/plot_sim.py` | The "Plot simulator" view (tkinter widget, main thread only). |
| `tsp_gui.py` | tkinter window. Imports `tsp_core as core`. All heavy work in worker threads. |
| `gui/tabs.py`, `gui/picture.py`, `gui/render.py`, `gui/library.py`, `gui/look.py`, `gui/style_picker.py` | Parts of the window, one mixin class each (settings tabs; picture editor and cut-out; previews, variants and generate; history and gallery; look, zoom, start screen and board diagram). `tsp_gui.App` inherits them. They reach `tsp_gui`'s module-level names as `G.<name>` (G = the running tsp_gui module), so tests that patch `tsp_gui.CONFIG` see the same values. |
| `engine/signature.py`, `engine/hershey_data.py` | Signature in the same line: Hershey single-stroke letters joined by retracing, spliced into the drawing at its nearest point. |
| `tests/` | pytest. `test_core.py` (engine and styles), `test_extras.py` (history, project files, timing), `test_golden.py` (exact regression; regenerate with `python tests/test_golden.py --update` only for intentional changes), `test_gui_flow.py` (real tkinter, skipped when unavailable), `test_thread_safety.py` (static check that worker threads only use the queue), `test_round3.py` (round-3 features), `test_gui_look.py` (menu, steps, palette, folds, cards, zoom, window memory), `test_i18n.py` (Polish texts complete, templates keep their fields, window works in Polish, no Polish text left for English that is gone), `test_machine_settings.py` (defaults = the live `$$` dump in `tests/data/`), `test_gcode_guard.py` (only single-line G0/G1 the firmware accepts: no arcs, Z or servo), `test_plotter.py` (CNCjs link), `test_gallery.py`, `test_styles.py`, `test_views.py`, `test_review_fixes.py` (fixes from the 2026-12-05 review). |
| `build_exe.bat` | PyInstaller one-file build -> `dist\TSPArt.exe`. |

The folder is a git repository (baseline v3 = first commit); each upgrade step is one commit.

## Pipeline (tsp_core)
1. **Picture prep**: `load_photo` (EXIF turn, max 3000 px) -> `orient` (rotate/mirror) ->
   `compute_mask` (OpenCV GrabCut at <= 600 px from subject box + keep/remove strokes; or
   `compute_mask_ai` with optional rembg) -> `prepare` (brightness/contrast, mask with soft edge
   onto white, crop, then `levels_sharpen`: black/white point and unsharp mask) -> grey PIL image.
   `auto_crop` crops to the paper's shape round the largest face (head and shoulders), the
   cut-out subject or the Subject box. `prepare_region` gives the "Second style" brush area.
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
     with pruning and a work queue; optional fixed first/last point via `endpoint_index`).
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
   .gcode, .svg; _preview.png and _prepared.png with `save_preview`, _settings.txt with `save_settings`). `gcode_line_numbers` maps each
   point to its G-code line (used by the simulator's "G-code line" box).
`compute(gray, s, quick=...)` runs 2-3; `quick=True` is the ~6000-dot live preview.
Round 3 additions:
- `orient_line` applies Start at / End at to every style (reverse the line or roll a closed loop).
- Second style (`region_map`): `split_region` cuts the density in two, each part gets its own
  style (white skipped), `join_lines` joins them by the shortest of four end-to-end joins.
- Border: `place` puts the frame (`borders.border_line`) in front of the line; the connecting move
  counts as a jump and the frame has zero tone.
- Colour layers (`pens`): `prepare_rgb` -> `compute_layers` (dots shared by `colour.ink_shares`,
  one line per pen) -> `export_layers` (`NAME.gcode`, `NAME_2.gcode`, ... and `NAME_colour.png`).
- `auto_tune` tries gamma x (0.6 .. 1.6) with white cutoff (0, 0.05, 0.12) on quick previews and
  keeps the pair whose blurred darkness correlates best with the picture (`tune_score`).
- `blank_page` makes a white picture in the paper's shape for the pattern-art styles.

### Plot time model
`plot_times` follows grbl-polargraph's `planner.c`: every junction uses the
junction-deviation formula with cos clamped to -0.999999 (a full reversal stops; there is no
straight-line shortcut), entry speeds are limited by both blocks' nominal speeds, trapezoids
with $120 acceleration. TSP moves are short (about 1 mm), so plots are acceleration-limited:
F above about 600-700 mm/min barely changes the time, while smoothing (gentler corners) and a
higher $120 do. The firmware scales acceleration per motor (pen accel >= $120), so real plots
can be a little faster than the estimate in places and slower elsewhere (serial streaming).

### Errors
- Bad user input or a broken user file (settings, `.tspart` project, picture, unknown style or
  paper) raises `ValueError` with a message the window can show as it is.
- A missing optional part (OpenCV, rembg, face model) raises `OpenCVMissing` (a ValueError)
  when it is needed; `has_cv2()` / `face_detector_available()` / `rembg_available()` ask first.
- The tool's own preference files (`~/.tsp_gui_cncjs.json`, ...) fall back to the defaults when
  missing or unreadable: losing them must never stop a drawing.
- Cleanup after a failed write removes the temporary file and re-raises the first error.
- Stop raises `Cancelled`.

## GUI (tsp_gui)
- Menu bar (`_menus`): File (open picture, blank page, projects, Recent, send), Edit (undo,
  auto-crop, auto-tune, presets), Drawing (Generate, Re-export, Cancel, variants), View (the
  views, zoom, dark mode, panel width, Language), Help (getting started, shortcuts). Top row:
  Undo/Redo, picture name, preset box with a ⋯ menu, Dark mode.
- Step bar (`STEPS`, `_refresh_bars` from `_poll`): Picture > Drawing > Paper > Generate > Send;
  the first step not done is blue, done steps get a tick, a click opens the tab and view.
- Status line at the bottom: paper, margin, style, dots, pens, Ready/Working, CNCjs answer.
- Look: one clam theme in `LIGHT` or `DARK` colours (`_style`), plain tk widgets coloured in
  `_apply_theme`. Settings pages scroll (`_form`); section headings fold (`_fold`, remembered
  in `ui_prefs` by "Tab/Section"); sliders have a number box and reset on double-click.
- Mouse tools as a palette (`TOOLS`, `_palette_refresh`). Start screen (`_start_screen`) on the
  Picture view when no picture is open. Result cards (`_update_cards`) under the views.
- Zoom and pan on the Dots, Preview and Result views (`_zoom`, `_show` crops the visible part).
- Window size, place, maximised state and panel width saved on close (`_close`).
- Tabs: Picture (mouse tools crop/box/keep/remove, more/less/no detail brushes, second-style
  brush, face-aware detail, auto-crop, cut-out, tone sliders), Drawing (incl. second style,
  colour layers, auto-tune), Paper & board (incl. border), Output (folders; Plotter: share,
  CNCjs address and secret, Send, Check GRBL $$, Follow), History, Gallery.
- Views: Picture editor, Dots (What the dots see, `density_view`), Preview (a draft at 80 ms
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
- Settings persist in `~/.tsp_gui_settings.json`; user presets in `~/.tsp_gui_presets.json`;
  window preferences in `~/.tsp_gui_ui.json` (`ui_prefs`).
- Files can be dropped on the window (`win_drop`) and are opened from the queue.
- Language: every shown text goes through `i18n.T`; new texts need a `PL` entry (tests check the
  tips, drop-down labels, tools and steps). Texts with values are templates: `T('... {x}').format(x=...)`.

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
