SOLID TAG - Broadcast Bug Kit
=============================

A template & generator that renders a tight-cropped transparent broadcast bug
("LIVE" pulsing red badge + custom text) with a unified ease-out wipe/mask
intro & outro, ready to drop directly into CapCut, Premiere Pro, DaVinci
Resolve, Vegas Pro, OBS, or FFmpeg.

What's in here
--------------
  generate_bug.py             Template script that generates custom animated bugs
  solid_bug_left.mov          Default "BREAKING NEWS" bug, top-left  (352x62, ProRes 4444 BT.709 alpha, 6s)
  solid_bug_left.webm         Default "BREAKING NEWS" bug, top-left  (352x62, VP9/yuva420p alpha, 6s)
  solid_bug_right.mov         Default "BREAKING NEWS" bug, top-right (352x62, ProRes 4444 BT.709 alpha, 6s)
  solid_bug_right.webm        Default "BREAKING NEWS" bug, top-right (352x62, VP9/yuva420p alpha, 6s)
  solid_bug_left_filter.txt   Original FFmpeg static-loop recipe (left)
  solid_bug_right_filter.txt  Original FFmpeg static-loop recipe (right)
  fonts\                      Barlow Condensed 600 / 700 / 800 (SIL OFL)

Animation & Specs
-----------------
  - Tight-cropped to the bug itself (352 x 62 px for "BREAKING NEWS" at 1080p)
  - 60 fps, 6.0 s total default timeline:
      0.0s -> 0.5s  In:   Unified cubic ease-out masking wipe across the whole
                          bug (starts fast, slows smoothly to a stop at 0.5s).
                          Opacity ramps 0% -> 100% by 20% (0.10s).
                          (Left bug wipes left -> right;
                           Right bug wipes right -> left.)
      0.5s -> 5.5s  Hold: Stays on screen for 5.0 s while the LIVE dot pulses.
      5.5s -> 6.0s  Out:  Opposite direction with the same ease-out feel —
                          starts retracting fast at 5.5s, then gradually slows
                          down to rest at 6.0s, fading to 0% over final 20%.
  - Dark block is 90% opaque so background footage shows through slightly.
  - Default .mov uses Apple ProRes 4444 (BT.709, intra-frame alpha) to avoid
    legacy QuickTime Animation (qtrle) decoder glitches in CapCut Desktop.

1) GENERATE A CUSTOM BUG (template usage)
-----------------------------------------
Requires Python 3.9+, fonttools (`pip install fonttools`), and ffmpeg on PATH.
Run from this folder:

  python generate_bug.py                                    # default "BREAKING NEWS" (6s in/hold/out, both corners)
  python generate_bug.py "SOLID BUG GENERATOR"              # custom text
  python generate_bug.py "SPECIAL REPORT" --corner left
  python generate_bug.py "ALERT" --scale 4k                 # native 2x render for 4K video
  python generate_bug.py "LIVE UPDATE" --hold 10            # 0.5s in + 10s hold + 0.5s out
  python generate_bug.py "UPDATE" --live-text "NEW"         # change the red badge label too
  python generate_bug.py "BREAKING NEWS" --mov-codec png    # lossless PNG-in-MOV (~500 KB)
  python generate_bug.py "BREAKING NEWS" --mov-codec qtrle  # keyframe-only Animation (-g 1)
  python generate_bug.py "BREAKING NEWS" --mov-codec all    # export ProRes, PNG, and QTRLE .movs
  python generate_bug.py "BREAKING NEWS" --loop-only        # 1.4s seamless pulse loop (no intro/outro)

2) USE IN CAPCUT / VIDEO EDITORS
--------------------------------
  1. Import solid_bug_left.mov (or solid_bug_right.mov) into your media bin.
  2. Drag it onto a video track ABOVE your main footage.
  3. Resize/reposition it anywhere on the canvas — there is no background padding.
  4. If your CapCut build has trouble with ProRes 4444 alpha (or shows black),
     try `--mov-codec png` or `--mov-codec qtrle` (or disable Hardware Decoding
     in CapCut Settings -> Performance).
  5. Note: CapCut Desktop generally does not import .webm with alpha; .webm is
     included for Chrome / OBS / web overlays.

3) OVERLAY VIA FFMPEG (optional)
--------------------------------
Top-left starting at 2s into input video (1080p, 5% safe margin):

  ffmpeg -i input.mp4 -itsoffset 2 -i solid_bug_left.mov -filter_complex "[0:v][1:v]overlay=x=main_w*0.05:y=main_h*0.05:eof_action=pass[v]" -map "[v]" -map 0:a? -c:a copy -c:v libx264 -crf 16 -pix_fmt yuv420p output.mp4

Top-right starting at 2s into input video (1080p, 5% safe margin):

  ffmpeg -i input.mp4 -itsoffset 2 -i solid_bug_right.mov -filter_complex "[0:v][1:v]overlay=x=main_w-overlay_w-main_w*0.05:y=main_h*0.05:eof_action=pass[v]" -map "[v]" -map 0:a? -c:a copy -c:v libx264 -crf 16 -pix_fmt yuv420p output.mp4
