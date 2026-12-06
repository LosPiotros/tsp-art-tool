TSP art for the polargraph - picture in, finished G-code out
============================================================

Files (keep them in the same folder):
  tsp_gui.py      the window - start this one
  tsp_core.py     the engine (also works on its own from the command line)
  line_styles.py  spiral, squiggle rows, Hilbert curve, contour drawing, circles, cells
  style_registry.py, styles\   the line styles; drop a new style file into styles\
  machine.py      the plotter's geometry and firmware drawing area
  history.py      undo / redo and the History tab
  gallery.py      the Gallery tab (past drawings and their settings)
  cncjs.py        the plotter link: send to the share, follow the plot, GRBL $$ check
  models\         the face finder for "Face-aware detail"
  project_file.py .tspart project files
  plot_sim.py     the Plot simulator view
  borders.py      decorative frames round the drawing
  colour.py       colour layers (one drawing per pen)
  tips.py         hover help for every setting
  i18n.py         the Polish interface
  ui_prefs.py     window preferences (recent files, theme, language, size)
  win_drop.py     dropping files on the window
  build_exe.bat   builds TSPArt.exe so you can start it with a double-click

Setup
-----
Option A - run with Python (one-time setup in a terminal):
    pip install numpy scipy pillow opencv-python
    python tsp_gui.py

Option B - make an .exe: double-click build_exe.bat. After a few minutes you get
    dist\TSPArt.exe, which you can copy anywhere and double-click. It is a big file
    (around 100-200 MB) and takes a few seconds to open - that is normal.

Optional: pip install rembg  enables the "Automatic (AI)" cut-out button
(downloads a ~170 MB model the first time). Not included in the .exe.

Workflow
--------
1. Open picture... (top left). Phone photos are turned the right way up.
   Open project... / Save project... keep everything about a drawing in one .tspart
   file: the picture, crop, cut-out, settings and (after Generate) the line itself.
   Undo / Redo (or Ctrl+Z / Ctrl+Y) step back and forth through your changes.

2. Picture tab
   - Rotate / mirror if needed.
   - Crop tool: drag a rectangle on the picture.
   - Subject tool: drag a box around the cat (or whatever), press
     "Cut out background". Removed areas turn pale red.
   - Wrong somewhere? Keep brush / Remove brush: paint over it, press
     "Cut out background" again.
   - Soft edge, brightness and contrast sliders.

3. Drawing tab - watch the "What the dots see" and "Quick preview" tabs
   while you change things (they update by themselves).
   - Pen width, stipples (slider or type a number), "Suggest" picks a
     dot count for the paper size and pen.
   - Contrast (gamma), white cutoff, darkness limit (lower = black
     areas keep some texture instead of going solid), detail boost.
   - Tone curve: Gamma (set by hand, as before) or Ink-aware, which works
     out the curve from the pen width, the number of dots and the paper
     size. The status line then says how dark the darkest areas can get.
   - Line style:
       Flowing (default; smooth parallel runs, 2-4 % shorter line)
       Classic (looks like the earlier versions)
       Circles (a small loop round every 4th dot, halftone look)
       Voronoi cells (a loop round each dot's cell, stained-glass look)
       Spiral (one spiral from the centre, zig-zag where it is dark)
       Squiggle rows (rows joined at the ends, zig-zag where it is dark)
       Hilbert curve (maze look, finer where it is dark)
       Contour drawing (edges and tone lines, a sketch look)
     For Spiral, Squiggle rows, Hilbert curve and Contour drawing the
     stipples number only sets the detail, and Start / End at do not apply.
   - Start at / End at: e.g. start at the bottom where the pen is easy
     to reach, end closest to home.
   - Smooth curves: Light or Strong rounds the corners of the line. Plots
     get faster (about 13 % / 35 % on the cat) but the G-code has 2x / 4x
     as many lines.

4. Paper & board tab - paper size, orientation, margin, where the paper sits
   (defaults = your vpype setup: centred under home, top edge at Y -37),
   $28 / $29, feed rate. The "Board placement" view shows paper, drawing,
   start point, home and the firmware drawing area.
   Feed in darkest areas: lower than Feed = speed by area (slower in dark
   parts, for more ink there). The plotter is limited by acceleration on
   these short moves, so values above about 600 change little; try 300-400.

5. Output tab - name and folders (the G-code can go to its own folder).

6. Generate (about 20 s for 30,000 dots, 30 s for 50,000 - measured here, your PC
   may differ). The progress bar shows step 1-3 and the time left.
   The PC beeps and the taskbar button flashes when it is done.

Changed only the paper, placement, smoothing or machine settings afterwards?
Press "Re-export ..." - new files in a second, no recomputing.

Long jumps (straight moves much longer than the dot spacing around them, e.g.
between separate parts of the picture) are drawn in red in the Quick preview
and Result views; the summary counts them. With no pen lift they are drawn too.

Plot simulator view: replays the drawing as the plotter would draw it. Play,
drag the timeline, choose the speed, or type a G-code line number (e.g. where
a plot stopped) and press Go to see where the pen was.

Presets (top right): pick one, or set things up and "Save as preset...".

Variants view: pick Line styles, Contrast or Corner rounding and press "Make
variants" to see quick previews side by side. Click one to use it.

Before / after view: the picture next to the drawing at the real pen width;
drag the divider. History tab: every change, click one to go back to it.
Gallery tab: every Generate is kept with its settings; "Use these settings"
brings them back, "Open picture too" also reopens the picture and its edits
(make the cut-out again if you used one).

Plotter (Output tab): "Send to plotter..." copies the G-code to the plotter
folder (\\polargraph\gcode) after showing a thumbnail; the file appears there
whole or not at all. With the CNCjs secret pasted in (the "secret" line of
~/.cncrc on the Pi), "Check GRBL $$" compares $28, $29, $120, $11 and the max
speed with what GRBL reports, and "Follow the plotter" shows in the Plot
simulator how far the real plot is. All of this only reads from CNCjs; it
never sends anything to the Uno.

What you get
------------
  name.gcode           for CNCjs. Moves to the start point, pauses (M0) so
                       you can insert the pen, Resume draws the whole line,
                       M2 at the end. No comments (GRBL 0.9j friendly).
  name.svg             the drawing on the paper, in mm
  name_preview.png     true size (10 px per mm, real pen width); view at 100%
  name_prepared.png    the cropped, cut-out picture the dots were made from
  name_settings.txt    every setting used plus the results

Safety check: every point is compared with the firmware drawing area
(machine X 60 to $28-60, machine Y 80 to 500). If anything is outside you get
NOT SAFE TO PLOT, because the firmware refuses those moves with error:33.

Settings are remembered between runs.

New in round 3 (2026-12-06)
---------------------------
Window
  - Menu bar (File, Edit, Drawing, View, Help) instead of the row of buttons.
  - Step bar under the menu: 1 Picture > 2 Drawing > 3 Paper > 4 Generate > 5 Send.
    The blue step is the next one to do; click a step to go there.
  - Start screen when no picture is open: Open picture, Blank page, Open project
    and your recent files. Pictures and .tspart projects can be dropped on the window.
  - Mouse tools are a row of coloured icons (hover one for its name).
  - Click a section heading (e.g. "Tone") to fold it away; the tool remembers it.
  - Sliders have a number box: type a value and press Enter. Double-click a slider
    to put it back to its default.
  - Cards under the views: plot time, line length, long jumps and Safe / Not safe.
  - Status line at the bottom: paper, margin, style, dots, and the CNCjs answer.
  - Mouse wheel zooms the Dots, Preview and Result views; drag to move,
    double-click or Fit to see all of it.
  - Dark mode (top right or View menu). The window remembers its size, place and
    the panel width (drag the divider).
  - Polish interface: View > Language > Polski, then restart the tool.
  - Keyboard: Ctrl+O open, Ctrl+S save project, F5 Generate, Ctrl+E Re-export,
    Esc cancel, Ctrl+T auto-tune, Ctrl+1..8 views (Help > Keyboard shortcuts).
Picture
  - Sharpen, black point and white point sliders.
  - Auto-crop: crops to the paper's shape round the face (or the cut-out subject).
  - Second style brush: paint an area that gets the "Second style" (Drawing tab).
Drawing
  - New line styles: Outline + fill, Harmonograph, Spiral dots, and pattern art
    that needs no picture (Spirograph, Rose, Dragon curve, Koch snowflake; use
    File > Blank page). Start at / End at now work for every style.
  - Auto-tune tone: tries contrast and white cutoff values and keeps the best.
  - Colour layers: type your pens in order (e.g. "black, red"). You get one
    G-code file per pen (name.gcode, name_2.gcode ...), lined up on the same
    paper: plot them one after the other and change the pen at the start pause.
Paper & board
  - Border: plain, double, wavy or meander frame, drawn in the same line.

Tests (optional, for checking changes)
--------------------------------------
    pip install pytest
    python -m pytest -q tests
This includes a test that opens the real window and clicks through it by itself
(about a minute). CHECKLIST.md is the manual version of that check.
ARCHITECTURE.md explains how the code is organised.
