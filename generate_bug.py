#!/usr/bin/env python3
"""
Solid Tag — Broadcast Bug Generator
====================================
Generates a tight-cropped transparent video overlay ("bug") with a pulsing LIVE
indicator, customizable text, and a unified ease-out wipe/masking intro & outro,
ready to drop directly into CapCut, Premiere, Resolve, Vegas, or OBS.

Default animation timeline (6.0 s total at 60 fps):
  - 0.0s -> 0.5s  In:   Unified cubic ease-out masking wipe across the whole bug
                        (starts fast, gradually slows to a stop at 0.5s). Opacity
                        ramps from 0% at start to 100% by 20% of the intro (0.10s).
  - 0.5s -> 5.5s  Hold: Full solid tag stays on screen for 5.0 s while the
                        LIVE dot pulses continuously.
  - 5.5s -> 6.0s  Out:  Opposite direction with the same ease-out feel — starts
                        sliding out fast at 5.5s, then gradually slows down to
                        rest at 6.0s, fading to 0% over the final 20%.

  For "left", the mask reveals left -> right and retracts right -> left.
  For "right", the mask reveals right -> left and retracts left -> right.

Output formats:
  - .mov   Apple ProRes 4444 by default (intra-frame, BT.709, 8/10-bit alpha) —
           avoids legacy QuickTime Animation (qtrle) decoder glitches in CapCut
           Desktop. Also supports `--mov-codec png` (tiny lossless RGBA) and
           `--mov-codec qtrle` (keyframe-only `-g 1`).
  - .webm  VP9 with alpha (yuva420p) — tiny file size for Chrome / OBS / web.

Usage:
  python generate_bug.py                                 # "BREAKING NEWS", both corners, 6s in/hold/out
  python generate_bug.py "EXCLUSIVE"                     # custom text
  python generate_bug.py "SPECIAL REPORT" --corner left  # only left corner
  python generate_bug.py "ALERT" --scale 4k              # native 2× render for 4K video
  python generate_bug.py "SOLID BUG GENERATOR" --mov-codec all  # export ProRes, PNG, and QTRLE .movs
  python generate_bug.py "BREAKING NEWS" --loop-only     # 1.4s seamless pulse loop (no intro/outro)

Requires:
  - Python 3.9+
  - fonttools  (pip install fonttools)
  - ffmpeg on PATH (with drawtext/freetype and libvpx-vp9 support)
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

try:
    from fontTools.ttLib import TTFont
except ImportError:
    sys.exit("ERROR: fonttools is required. Install it with: pip install fonttools")

# ═══════════════════════════════════════════════════════════════════════════════
#  Design constants — matched to the Solid Tag CSS artifact
# ═══════════════════════════════════════════════════════════════════════════════

OVERSAMPLE_1080P = 8       # 8× internal text render at 1080p, area-downscaled
OVERSAMPLE_4K    = 4       # 4× internal text render at 4K (already 2× pixel size)
HEIGHT_1X        = 62      # bug height at 1080p
FPS              = 60
PULSE_PERIOD     = 1.4     # seconds — one full dot-pulse cycle

# Default intro / hold / outro animation timings
DEFAULT_IN_DUR   = 0.5     # seconds
DEFAULT_HOLD_DUR = 5.0     # seconds
DEFAULT_OUT_DUR  = 0.5     # seconds
DEFAULT_FADE_PCT = 20.0    # % of intro where opacity reaches 100% (mirrored in outro)

# Colours (hex without #)
COL_BG       = "0a0e16"    # dark navy body
COL_LIVE_BOX = "d7132a"    # red LIVE pill
COL_ALPHA_BG = "e6e6e6"    # ~90% opaque body (230/255 in alpha channel)

# ── LIVE section (Barlow Condensed 800) ──────────────────────────────────────
LIVE_WEIGHT             = 800
LIVE_FONTSIZE_CSS       = 31.5     # CSS px (1×)
LIVE_LETTER_SPACING_CSS = 3.78     # CSS px (≈ 0.12 em)
LIVE_BASELINE_Y_1X      = 43.0     # baseline from top (344 / 8)

# ── Pulsing dot ──────────────────────────────────────────────────────────────
DOT_MARGIN_LEFT_1X      = 33.4971  # center X inside LIVE box (from box left edge)
DOT_CENTER_Y_1X         = 30.4726  # center Y at 1×
DOT_RADIUS_BASE         = 7.4207   # base radius at 1×
DOT_GAP_TO_TEXT_1X      = 20.5029  # dot center (33.4971) + gap -> 54.0 at 1×
DOT_POLYNOMIAL = (                 # polynomial fit for Chrome's CSS pulse curve
    -5.27811250180724e-05,
    0.006849722061358001,
    1.680751818283063,
    3.508799886771968,
    -17.45437904512461,
    62.06961068845746,
    -134.57753571683133,
    152.00740541397943,
    -85.16751069258659,
    18.926113487239412,
)

# ── Text section (Barlow Condensed 600) ──────────────────────────────────────
TEXT_WEIGHT             = 600
TEXT_FONTSIZE_CSS       = 24.6     # CSS px (1×)
TEXT_LETTER_SPACING_CSS = 1.79     # CSS px
TEXT_BASELINE_Y_1X      = 40.0     # baseline from top (320 / 8)

# ── Layout spacing (1×) ─────────────────────────────────────────────────────
LIVE_BOX_RIGHT_PAD_1X   = 29.7     # padding after last LIVE glyph inside red box
GAP_BOX_TO_TEXT_1X      = 20.5     # gap between LIVE box and text
TEXT_OUTER_PAD_1X       = 22.9     # outer padding after/before text


# ═══════════════════════════════════════════════════════════════════════════════
#  Font measurement
# ═══════════════════════════════════════════════════════════════════════════════

SCRIPT_DIR = Path(__file__).resolve().parent


def font_path(weight: int) -> str:
    p = SCRIPT_DIR / "fonts" / f"BarlowCondensed-{weight}.ttf"
    if not p.exists():
        sys.exit(f"ERROR: font not found: {p}")
    return str(p)


def glyph_advances(font_path_str: str, chars: str, font_size_px: float) -> dict[str, float]:
    """Return {char: advance_width_in_px} for every unique char in *chars*."""
    font = TTFont(font_path_str)
    upem = font["head"].unitsPerEm
    hmtx = font["hmtx"]
    cmap = font.getBestCmap()
    scale = font_size_px / upem
    result = {}
    for ch in set(chars):
        gn = cmap.get(ord(ch))
        if gn is None:
            gn = cmap.get(ord(" "), ".notdef")
        adv, _ = hmtx[gn]
        result[ch] = adv * scale
    font.close()
    return result


def layout_text(
    text: str,
    font_path_str: str,
    font_size_px: float,
    letter_spacing_px: float,
) -> tuple[list[tuple[str, float]], float]:
    """
    Compute ([(char, x_px), ...], visual_width_px) at the given render pixel scale.
    Space characters advance the cursor without emitting a drawtext filter.
    Trailing letter-spacing after the final character is excluded from visual_width_px.
    """
    if not text:
        return [], 0.0

    advs = glyph_advances(font_path_str, text, font_size_px)
    positions: list[tuple[str, float]] = []
    x = 0.0
    for i, ch in enumerate(text):
        if ch != " ":
            positions.append((ch, round(x, 3)))
        x += advs[ch]
        if i < len(text) - 1:
            x += letter_spacing_px
    return positions, x


# ═══════════════════════════════════════════════════════════════════════════════
#  FFmpeg filter generation
# ═══════════════════════════════════════════════════════════════════════════════

def _escape_fontfile(path: str) -> str:
    """Escape a font path for ffmpeg drawtext on Windows and Unix."""
    return path.replace("\\", "/").replace(":", "\\\\:")


def _escape_drawtext_char(ch: str) -> str:
    """Escape a single character for ffmpeg drawtext text=... inside filter_complex."""
    if ch == "'":
        return "\\\\\\'"
    if ch == "\\":
        return "\\\\\\\\"
    if ch == ":":
        return "\\\\:"
    if ch in (";", "[", "]", ",", "="):
        return f"\\{ch}"
    return ch


def _drawtext_chain(
    positions: list[tuple[str, float]],
    fp_escaped: str,
    font_size_render: float,
    baseline_render: float,
    x_offset_render: float,
) -> str:
    parts = []
    for ch, x in positions:
        esc = _escape_drawtext_char(ch)
        parts.append(
            f"drawtext=fontfile={fp_escaped}:text={esc}:expansion=none:"
            f"fontsize={round(font_size_render, 3)}:fontcolor=white:"
            f"x={round(x + x_offset_render, 3)}:y={round(baseline_render, 3)}:"
            f"y_align=baseline:text_shaping=0:ft_load_flags=no_hinting"
        )
    return ",".join(parts)


def _dot_polynomial_expr() -> str:
    poly = str(DOT_POLYNOMIAL[-1])
    for i in range(len(DOT_POLYNOMIAL) - 2, -1, -1):
        poly = f"({DOT_POLYNOMIAL[i]}+ld(1)*{poly})"
    return poly


def _width_factor_expr(in_dur: float, hold_dur: float, out_dur: float) -> str:
    """
    Normalized revealed width factor w_frac in [0, 1] stored via st(0, ...):
      - In  [0, in_dur):                1 - (1 - t_in)^3   (ease-out: fast start, slow finish)
      - Hold [in_dur, in_dur+hold_dur): 1
      - Out [in_dur+hold_dur, total]:   (1 - t_out)^3      (ease-out: fast start, slow finish)
    """
    t_hold_end = in_dur + hold_dur
    in_expr = f"(1-pow(1-clip(T/{in_dur},0,1),3))" if in_dur > 0 else "1"
    out_expr = f"pow(1-clip((T-{t_hold_end})/{out_dur},0,1),3)" if out_dur > 0 else "0"
    return f"st(0,if(lt(T,{in_dur}),{in_expr},if(lt(T,{t_hold_end}),1,{out_expr})))"


def _fade_progress_expr(in_dur: float, hold_dur: float, out_dur: float, fade_frac: float) -> str:
    """
    Normalized opacity fade progress u in [0, 1] stored via st(1, ...):
      - In:   0 -> 1 over first fade_frac of intro
      - Hold: 1
      - Out:  1 -> 0 over final fade_frac of outro
    """
    t_hold_end = in_dur + hold_dur
    total = t_hold_end + out_dur
    in_expr = f"clip(T/{in_dur * fade_frac},0,1)" if in_dur > 0 else "1"
    out_expr = f"clip(({total}-T)/{out_dur * fade_frac},0,1)" if out_dur > 0 else "0"
    return f"st(1,if(lt(T,{in_dur}),{in_expr},if(lt(T,{t_hold_end}),1,{out_expr})))"


def build_filter(
    text: str,
    corner: str,
    scale_mult: float = 1.0,
    live_text: str = "LIVE",
    in_dur: float = DEFAULT_IN_DUR,
    hold_dur: float = DEFAULT_HOLD_DUR,
    out_dur: float = DEFAULT_OUT_DUR,
    fade_frac: float = DEFAULT_FADE_PCT / 100.0,
    loop_only: bool = False,
) -> tuple[str, int, int, float]:
    """
    Build the full ffmpeg filter_complex string for a given text and corner.
    Returns (filter_string, final_width, final_height, total_duration).
    """
    lfp = font_path(LIVE_WEIGHT)
    tfp = font_path(TEXT_WEIGHT)

    oversample = OVERSAMPLE_4K if scale_mult >= 2.0 else OVERSAMPLE_1080P
    px_per_1x = scale_mult
    render_per_1x = scale_mult * oversample

    # ── Measure LIVE text & user text ────────────────────────────────────────
    live_pos, live_w_render = layout_text(
        live_text, lfp,
        LIVE_FONTSIZE_CSS * render_per_1x,
        LIVE_LETTER_SPACING_CSS * render_per_1x,
    )
    live_w_out = live_w_render / oversample

    text_pos, text_w_render = layout_text(
        text, tfp,
        TEXT_FONTSIZE_CSS * render_per_1x,
        TEXT_LETTER_SPACING_CSS * render_per_1x,
    )
    text_w_out = text_w_render / oversample

    # ── Output dimensions (align width to multiple of 4 for GPU/stride safety) ─
    dot_margin = DOT_MARGIN_LEFT_1X * px_per_1x
    dot_gap = DOT_GAP_TO_TEXT_1X * px_per_1x
    live_text_start_out = dot_margin + dot_gap
    live_box_w_out = round(live_text_start_out + live_w_out + LIVE_BOX_RIGHT_PAD_1X * px_per_1x)

    if text_pos:
        total_w_out = round(
            live_box_w_out
            + GAP_BOX_TO_TEXT_1X * px_per_1x
            + text_w_out
            + TEXT_OUTER_PAD_1X * px_per_1x
        )
    else:
        total_w_out = live_box_w_out

    if total_w_out % 4:
        total_w_out += 4 - (total_w_out % 4)
    h_out = round(HEIGHT_1X * px_per_1x)
    if h_out % 2:
        h_out += 1

    if corner == "left":
        live_x0_render = live_text_start_out * oversample
        text_x0_render = (live_box_w_out + GAP_BOX_TO_TEXT_1X * px_per_1x) * oversample
        box_x_out = 0
        dot_cx_out = dot_margin
    else:
        text_x0_render = (TEXT_OUTER_PAD_1X * px_per_1x) * oversample
        box_x_out = total_w_out - live_box_w_out
        live_x0_render = (box_x_out + live_text_start_out) * oversample
        dot_cx_out = box_x_out + dot_margin

    cw_render = total_w_out * oversample
    ch_render = h_out * oversample
    live_bl_render = LIVE_BASELINE_Y_1X * render_per_1x
    text_bl_render = TEXT_BASELINE_Y_1X * render_per_1x

    lfp_e = _escape_fontfile(lfp)
    tfp_e = _escape_fontfile(tfp)

    chains = []
    if live_pos:
        chains.append(_drawtext_chain(live_pos, lfp_e, LIVE_FONTSIZE_CSS * render_per_1x, live_bl_render, live_x0_render))
    if text_pos:
        chains.append(_drawtext_chain(text_pos, tfp_e, TEXT_FONTSIZE_CSS * render_per_1x, text_bl_render, text_x0_render))
    drawtext_part = ("," + ",".join(chains)) if chains else ""

    poly = _dot_polynomial_expr()
    dot_cy_out = round(DOT_CENTER_Y_1X * px_per_1x, 4)
    dot_r_out = round(DOT_RADIUS_BASE * px_per_1x, 4)
    dot_cx_out_r = round(dot_cx_out, 4)

    # ── Base solid bug RGB + static alpha ────────────────────────────────────
    L1 = (
        f"color=c=black:s={cw_render}x{ch_render}:r={FPS},format=rgb24"
        f"{drawtext_part},"
        f"scale={total_w_out}:{h_out}:flags=area,format=gray,"
        f"lut=y='clip(255*pow(val/255,0.82),0,255)',split[m1][m2]"
    )
    L2 = (
        f"color=c=0x{COL_BG}:s={total_w_out}x{h_out}:r={FPS},format=rgb24,"
        f"drawbox=x={box_x_out}:y=0:w={live_box_w_out}:h={h_out}:"
        f"color=0x{COL_LIVE_BOX}:t=fill[base]"
    )
    L3 = (
        f"color=c=white:s={total_w_out}x{h_out}:r={FPS},format=rgba,"
        f"geq=r=255:g=255:b=255:a='"
        f"st(1,mod(T,{PULSE_PERIOD})/{PULSE_PERIOD / 2});"
        f"st(1,if(lt(ld(1),1),ld(1),2-ld(1)));"
        f"st(2,{poly});"
        f"st(3,{dot_r_out}*(1-0.3*ld(2)));"
        f"st(4,1-0.75*ld(2));"
        f"255*ld(4)*clip(ld(3)-hypot(X+0.5-{dot_cx_out_r},Y+0.5-{dot_cy_out})+0.5,0,1)'[dot]"
    )
    L4 = "[base][dot]overlay=format=auto,format=rgb24[b2]"
    L5 = (
        f"color=c=white:s={total_w_out}x{h_out}:r={FPS},format=rgb24[wh];"
        f"[wh][m1]alphamerge[wl];[b2][wl]overlay=format=rgb[rgb]"
    )
    L6 = (
        f"color=c=0x{COL_ALPHA_BG}:s={total_w_out}x{h_out}:r={FPS},format=rgb24,"
        f"drawbox=x={box_x_out}:y=0:w={live_box_w_out}:h={h_out}:"
        f"color=white:t=fill,format=gray[A]"
    )
    L7 = "[A][m2]blend=all_expr='A+(255-A)*B/255'[alp]"

    if loop_only:
        L8 = "[rgb][alp]alphamerge[out]"
        return ";\n".join([L1, L2, L3, L4, L5, L6, L7, L8]), total_w_out, h_out, PULSE_PERIOD

    # ── Unified ease-out wipe mask + opacity ramp on [alp] ───────────────────
    total_dur = in_dur + hold_dur + out_dur
    w_factor_expr = _width_factor_expr(in_dur, hold_dur, out_dur)
    fade_expr = _fade_progress_expr(in_dur, hold_dur, out_dur, fade_frac)
    if corner == "left":
        mask_expr = "clip(ld(3)-X,0,1)"
    else:
        mask_expr = f"clip(ld(3)-({total_w_out - 1}-X),0,1)"

    L8 = (
        f"[alp]geq=lum='"
        f"{w_factor_expr};"
        f"{fade_expr};"
        f"st(2,ld(1)*ld(1)*(3-2*ld(1)));"
        f"st(3,{total_w_out}*ld(0));"
        f"st(4,{mask_expr});"
        f"lum(X,Y)*ld(2)*ld(4)'[alp_anim]"
    )
    L9 = "[rgb][alp_anim]alphamerge[out]"

    return ";\n".join([L1, L2, L3, L4, L5, L6, L7, L8, L9]), total_w_out, h_out, total_dur


# ═══════════════════════════════════════════════════════════════════════════════
#  FFmpeg invocation
# ═══════════════════════════════════════════════════════════════════════════════

def _mov_codec_args(mov_codec: str) -> tuple[str, list[str]]:
    """Return (extra_post_filter, ffmpeg_codec_args) for a .mov codec choice."""
    if mov_codec == "prores":
        return (
            ",scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le",
            [
                "-c:v", "prores_ks",
                "-profile:v", "4444",
                "-alpha_bits", "8",
                "-q:v", "9",
                "-color_primaries", "bt709",
                "-color_trc", "bt709",
                "-colorspace", "bt709",
                "-color_range", "tv",
            ],
        )
    if mov_codec == "png":
        return (
            "",
            ["-c:v", "png", "-pix_fmt", "rgba"],
        )
    if mov_codec == "qtrle":
        return (
            "",
            ["-c:v", "qtrle", "-pix_fmt", "argb", "-g", "1"],
        )
    raise ValueError(f"Unknown mov_codec: {mov_codec}")


def run_ffmpeg(filt: str, out: str, duration: float, codec: list[str], post_filter: str = "") -> bool:
    full_filt = filt.replace("\n", "")
    if post_filter:
        full_filt = full_filt.replace("[out]", f"[pre_out];[pre_out]{post_filter.lstrip(',')}[out]")

    cmd = [
        "ffmpeg", "-y",
        "-filter_complex", full_filt,
        "-map", "[out]",
        "-t", str(duration),
        *codec,
        out,
    ]
    print(f"  ffmpeg → {os.path.basename(out)} …")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print("  ✗ ffmpeg error:")
        print(r.stderr[-2000:])
        return False
    sz = os.path.getsize(out)
    print(f"  ✓ {os.path.basename(out)}  ({sz:,} bytes, {sz / 1024:.1f} KB)")
    return True


# ═══════════════════════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    ap = argparse.ArgumentParser(
        description="Generate tiny transparent broadcast-bug overlay videos (.mov and .webm).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples
  python generate_bug.py                                    # BREAKING NEWS, both corners, 0.5s in + 5s hold + 0.5s out
  python generate_bug.py "EXCLUSIVE"                        # custom text
  python generate_bug.py "SPECIAL REPORT" --corner left     # only left corner
  python generate_bug.py "ALERT" --scale 4k                 # native 2× size for 4K footage
  python generate_bug.py "SOLID BUG GENERATOR" --mov-codec all  # ProRes 4444, PNG, and QTRLE .movs
  python generate_bug.py "BREAKING NEWS" --loop-only        # 1.4s endless pulse loop (no intro/outro)
  python generate_bug.py "GAME DAY" --live-text "FINAL"     # customize the red box label too
""")
    ap.add_argument("text", nargs="?", default="BREAKING NEWS",
                    help='Text to show (default: "BREAKING NEWS")')
    ap.add_argument("--live-text", default="LIVE",
                    help='Text inside the red pulsing box (default: "LIVE")')
    ap.add_argument("--corner", choices=["left", "right", "both"], default="both",
                    help="Which corner variant (default: both)")
    ap.add_argument("--scale", choices=["1080p", "4k"], default="1080p",
                    help="Target resolution (default: 1080p; 4k renders natively at 2×)")
    ap.add_argument("--format", choices=["both", "mov", "webm"], default="both",
                    help="Output format(s) with alpha channel (default: both)")
    ap.add_argument("--mov-codec", choices=["prores", "png", "qtrle", "all"], default="prores",
                    help="Codec inside .mov (default: prores = ProRes 4444 BT.709; png = lossless RGBA; qtrle = keyframe Animation)")
    ap.add_argument("--in-dur", type=float, default=DEFAULT_IN_DUR,
                    help=f"Intro animation duration in seconds (default: {DEFAULT_IN_DUR})")
    ap.add_argument("--hold-dur", "--hold", type=float, default=DEFAULT_HOLD_DUR,
                    help=f"Hold/wait duration in seconds (default: {DEFAULT_HOLD_DUR})")
    ap.add_argument("--out-dur", type=float, default=DEFAULT_OUT_DUR,
                    help=f"Outro animation duration in seconds (default: {DEFAULT_OUT_DUR})")
    ap.add_argument("--fade-pct", type=float, default=DEFAULT_FADE_PCT,
                    help=f"Intro %% at which opacity reaches 100%% (default: {DEFAULT_FADE_PCT})")
    ap.add_argument("--loop-only", action="store_true",
                    help="Generate only the static 1.4s pulsing loop without intro/outro")
    ap.add_argument("--name", default="solid_bug",
                    help='Base filename prefix (default: "solid_bug")')
    ap.add_argument("--save-recipe", action="store_true",
                    help="Save the generated *_filter.txt recipe files alongside outputs")
    ap.add_argument("-o", "--output-dir", default=".",
                    help="Output directory (default: .)")
    args = ap.parse_args()

    if not (1.0 <= args.fade_pct <= 99.0):
        sys.exit("ERROR: --fade-pct must be between 1 and 99.")

    text = args.text.strip().upper()
    live_text = args.live_text.strip().upper() or "LIVE"
    scale_mult = 2.0 if args.scale == "4k" else 1.0
    outdir = os.path.abspath(args.output_dir)
    os.makedirs(outdir, exist_ok=True)

    corners = ["left", "right"] if args.corner == "both" else [args.corner]
    formats = ["mov", "webm"] if args.format == "both" else [args.format]
    mov_codecs = ["prores", "png", "qtrle"] if args.mov_codec == "all" else [args.mov_codec]

    print("=" * 64)
    print("  Solid Tag — Broadcast Bug Generator")
    print("=" * 64)
    print(f"  Badge:     {live_text}")
    print(f"  Text:      {text or '(none)'}")
    print(f"  Corner:    {args.corner}")
    print(f"  Scale:     {args.scale} ({scale_mult:g}×)")
    print(f"  Format:    {', '.join(formats)}" + (f" (mov codec: {', '.join(mov_codecs)})" if "mov" in formats else ""))
    if args.loop_only:
        print(f"  Timeline:  {PULSE_PERIOD}s endless pulse loop (no intro/outro)")
    else:
        tot = args.in_dur + args.hold_dur + args.out_dur
        print(
            f"  Timeline:  {args.in_dur:g}s ease-out wipe (100% alpha by {args.fade_pct:g}%) "
            f"+ {args.hold_dur:g}s hold + {args.out_dur:g}s ease-out out = {tot:g}s"
        )
    print(f"  Output:    {outdir}")
    print("=" * 64)

    all_ok: list[str] = []

    for corner in corners:
        filt, w, h, dur = build_filter(
            text,
            corner,
            scale_mult=scale_mult,
            live_text=live_text,
            in_dur=args.in_dur,
            hold_dur=args.hold_dur,
            out_dur=args.out_dur,
            fade_frac=args.fade_pct / 100.0,
            loop_only=args.loop_only,
        )
        base = os.path.join(outdir, f"{args.name}_{corner}")
        if args.scale == "4k":
            base += "_4k"

        print(f"\n── {corner.upper()} corner ({w}×{h}, {FPS} fps, {dur:g}s) ──")

        if args.save_recipe:
            recipe_path = base + "_filter.txt"
            Path(recipe_path).write_text(filt, encoding="utf-8")
            print(f"  ✓ Saved recipe {os.path.basename(recipe_path)}")

        if "mov" in formats:
            for mc in mov_codecs:
                suffix = f"_{mc}" if len(mov_codecs) > 1 else ""
                mov = f"{base}{suffix}.mov"
                post, cargs = _mov_codec_args(mc)
                if run_ffmpeg(filt, mov, dur, cargs, post_filter=post):
                    all_ok.append(mov)

        if "webm" in formats:
            webm = base + ".webm"
            if run_ffmpeg(
                filt,
                webm,
                dur,
                [
                    "-c:v", "libvpx-vp9",
                    "-pix_fmt", "yuva420p",
                    "-b:v", "0",
                    "-crf", "18",
                    "-auto-alt-ref", "0",
                ],
            ):
                all_ok.append(webm)

    if not all_ok:
        sys.exit("\nNo files generated — see errors above.")

    print("\n" + "=" * 64)
    print("  ✓ Done! Generated files:")
    for f in all_ok:
        print(f"    {f}")

    print()
    print("  HOW TO USE IN CAPCUT / PREMIERE / RESOLVE / VEGAS:")
    print("    Drop the .mov onto a track ABOVE your footage.")
    print("    (If one codec acts up in your editor, try --mov-codec png or qtrle.)")
    print("=" * 64)


if __name__ == "__main__":
    main()
