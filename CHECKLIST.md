# Manual window check (about 10 minutes)

Run `python tsp_gui.py`. Tick each line, and take a screenshot of anything that looks wrong.

## Looks
- [ ] The window opens without errors, and text is sharp (not blurry) on your screen scaling.
- [ ] Nothing is cut off: all four tabs on the left show every field and button, and Generate, Cancel and Re-export are visible at the bottom.
- [ ] Resizing the window rescales the picture and previews.

## Picture tab
- [ ] **Open picture...** with a phone photo: it shows the right way up.
- [ ] **Crop**: dragging a rectangle shows a yellow dashed box, and the dots view and quick preview change.
- [ ] **Subject**: drag a box, then **Cut out background**. The window stays responsive, the status says it is working, and after a few seconds the background turns pale red.
- [ ] **Remove brush** over a bit of floor that was kept, then **Keep brush** over part of the subject that was removed, then cut out again. Both get fixed.
- [ ] Unticking **Use the cut-out** brings the background back, and ticking it removes it again.
- [ ] The **soft edge / brightness / contrast** sliders change the dots view right away and the quick preview after about a second.
- [ ] **Rotate left/right** and **Mirror** turn the picture and clear crop, box and strokes.

## Drawing tab
- [ ] The stipples slider and the number box stay in sync, both ways.
- [ ] **Suggest** gives about 30,000 on A4 and about 60,000 on A3 with a 0.1 mm pen.
- [ ] Changing gamma, white cutoff, darkness limit and detail boost updates "What the dots see".

## Paper & board
- [ ] Changing paper, orientation and placement updates the **Board placement** view. The paper turns red outside the area.

## Generate
- [ ] At about 30,000 dots: the progress bar moves through step 1, 2 and 3 of 3, with a time left. Generate is disabled while it runs.
- [ ] When it is done: a beep, the taskbar button flashes, the Result tab shows the drawing, and the summary lists the files.
- [ ] The G-code opens in CNCjs and its preview matches.
- [ ] **Cancel** in the middle of a run stops it within a second or two.
- [ ] **Re-export** after moving the paper is instant, and the board view shows the new position.

## New in the upgrade (2026-12-04)
- [ ] **Undo / Redo** (buttons and Ctrl+Z / Ctrl+Y): change a slider, draw a crop, rotate, then undo each step; redo brings them back.
- [ ] **Save project...**, close the program, **Open project...**: picture, crop, cut-out and settings come back, and Re-export works without Generate.
- [ ] Each **Line style** gives a sensible quick preview: Flowing, Classic, Circles, Voronoi cells, Spiral, Squiggle rows, Hilbert curve, Contour drawing.
- [ ] **Smooth curves** Light / Strong: the preview gets rounder and the estimated plot time drops.
- [ ] **Tone curve** Ink-aware: the status line says how dark the darkest areas get.
- [ ] **Feed in darkest areas** 400: the G-code has ` F...` on some lines; the estimate goes up a little.
- [ ] Long jumps show in red in the Quick preview and the Result.
- [ ] **Plot simulator**: Play, drag the timeline, change the speed, type a G-code line number and press Go.
- [ ] **Area bottom (machine Y)** 500: A3 portrait at the default placement is reported as NOT SAFE TO PLOT.

## Presets
- [ ] **Save as preset...**, restart the program: the preset is still there, and loading it restores the settings.
- [ ] **⋯ > Delete this preset** removes your own preset, but not the built-in ones.

## Remembered settings
- [ ] Close and reopen the program: the last picture and settings come back.

## New in round 3 (2026-12-06)
- [ ] With no picture open, the Picture view shows the start screen; its recent files open.
- [ ] **Drop** a photo from Explorer onto the window: it opens. Drop a .tspart: the project opens.
- [ ] The step bar moves on as you work; clicking a step opens its tab and view.
- [ ] Click **Tone** (and other headings) to fold them; restart: they stay folded.
- [ ] Type 250 in the Sharpen box and press Enter: it becomes 100. Double-click the slider: back to 0.
- [ ] **Mouse wheel** on the Preview zooms towards the mouse; drag moves it; double-click fits it again.
- [ ] Drag the divider between the panels, resize the window, close and reopen: size, place and divider come back.
- [ ] **Dark mode**: check boxes, sliders, drop-down arrows and grey hints are all readable.
- [ ] **View > Language > Polski**, restart: menus, tabs, settings, drop-downs, tips and the result summary are Polish. Generate gives the same G-code as in English. Switch back to English.
- [ ] **Auto-crop** on a portrait crops head and shoulders to the paper's shape.
- [ ] **Border** Wavy: the preview and the G-code start with the frame.
- [ ] **Pens** "black, red": two G-code files and a colour preview; the summary says which file is which pen.
- [ ] **File > Blank page** + Art: spirograph gives a pattern with no picture.
- [ ] **Second style brush** over the background + Second style Spiral: the painted area is drawn as a spiral.

## New (2026-12-08)
- [ ] **Choose...** next to Line style opens the style picker; previews fill in, a tile click picks the style.
- [ ] Paper & board: type a **Signature**; Generate shows it under the drawing, joined into the line.
- [ ] Style **Silhouette fill** and **Strong outline** work on a photo with a cut-out background.
