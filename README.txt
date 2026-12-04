TSP art for the polargraph - picture in, finished G-code out
============================================================

Files (keep them in the same folder):
  tsp_gui.py      the window - start this one
  tsp_core.py     the engine (also works on its own from the command line)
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
   - Line style: Flowing (default; smooth parallel runs, 2-4 % shorter
     line) or Classic (looks like the earlier versions).
   - Start at / End at: e.g. start at the bottom where the pen is easy
     to reach, end closest to home.

4. Paper & board tab - paper size, orientation, margin, where the paper sits
   (defaults = your vpype setup: centred under home, top edge at Y -37),
   $28 / $29, feed rate. The "Board placement" view shows paper, drawing,
   start point, home and the firmware drawing area.

5. Output tab - name and folders (the G-code can go to its own folder).

6. Generate (about 20 s for 30,000 dots, 30 s for 50,000 - measured here, your PC
   may differ). The progress bar shows step 1-3 and the time left.
   The PC beeps and the taskbar button flashes when it is done.

Changed only the paper, placement or machine settings afterwards?
Press "Re-export ..." - new files in a second, no recomputing.

Presets (top right): pick one, or set things up and "Save as preset...".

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

Tests (optional, for checking changes)
--------------------------------------
    pip install pytest
    python -m pytest -q tests
This includes a test that opens the real window and clicks through it by itself
(about a minute). CHECKLIST.md is the manual version of that check.
ARCHITECTURE.md explains how the code is organised.
