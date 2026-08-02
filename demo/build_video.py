"""Assemble the one-minute text-to-3d-print demo from real artifacts.

Nothing on screen is mocked: the opening photo is the actual printed
bead-chain winder on the wall, the generation transcript is a verbatim
capture of `say-it-print-it "a wall bracket for a 608 bearing"` running
against the live Zoo text-to-cad API, the part render is the STEP that run
produced, the orientation table is the real winder wheel's, and the
pre-flight capture shows the gate refusing a live machine that really was
mid-print at the time.

    python build_video.py            # needs pillow + imageio-ffmpeg

Frames are composed with Pillow and encoded with the ffmpeg bundled in
imageio-ffmpeg, so no system ffmpeg is required.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
BUILD = HERE / "build"

W, H = 1920, 1080
FPS = 30

INK = (16, 21, 31)
MUTED = (110, 120, 136)
PAPER = (242, 244, 248)
RED = (192, 57, 43)
AMBER = (176, 128, 11)
GREEN = (46, 125, 50)
TERM_BG = (17, 21, 28)
TERM_FG = (214, 222, 235)

SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

_fonts: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    if (path, size) not in _fonts:
        _fonts[(path, size)] = ImageFont.truetype(path, size)
    return _fonts[(path, size)]


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def fit(img: Image.Image, bw: int, bh: int) -> Image.Image:
    s = min(bw / img.width, bh / img.height)
    return img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.LANCZOS)


def base_frame() -> Image.Image:
    return Image.new("RGB", (W, H), PAPER)


def paste_centred(canvas: Image.Image, img: Image.Image, cy: int | None = None) -> None:
    x = (W - img.width) // 2
    y = ((H - img.height) // 2) if cy is None else cy - img.height // 2
    canvas.paste(img, (x, y))


def text(d, xy, s, f, fill=INK, anchor=None, alpha=1.0):
    if alpha < 1.0:
        fill = tuple(int(PAPER[i] + (fill[i] - PAPER[i]) * alpha) for i in range(3))
    d.text(xy, s, font=f, fill=fill, anchor=anchor)


def wrap(s: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    words, lines, line = s.split(), [], ""
    for w in words:
        trial = f"{line} {w}".strip()
        if f.getlength(trial) <= max_w:
            line = trial
        else:
            if line:
                lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def lower_third(canvas, title: str, sub: str, alpha: float = 1.0) -> None:
    d = ImageDraw.Draw(canvas)
    text(d, (120, H - 190), title, font(SANS_B, 46), INK, alpha=alpha)
    for i, line in enumerate(wrap(sub, font(SANS, 30), 1560)):
        text(d, (120, H - 124 + i * 40), line, font(SANS, 30), MUTED, alpha=alpha)


def line_colour(line: str) -> tuple[tuple[int, int, int], bool]:
    s = line.lstrip()
    if s.startswith("$"):
        return (255, 255, 255), True
    if s.startswith("BLOCK") or s.startswith("REFUSED") or s.startswith("FAIL"):
        return (244, 118, 104), True
    if s.startswith("ok"):
        return (126, 196, 137), False
    if s.startswith("?"):
        return (232, 186, 90), False
    if "<-- best" in s or s.startswith("BEST"):
        return (126, 196, 137), True
    return TERM_FG, False


def terminal_panel(lines: list[str], reveal_chars: int | None = None,
                   scroll: float = 0.0, highlight: tuple[int, int] | None = None,
                   title: str = "text-to-3d-print") -> Image.Image:
    panel_w, panel_h = 1640, 830
    panel = Image.new("RGB", (panel_w, panel_h), TERM_BG)
    d = ImageDraw.Draw(panel)
    d.rectangle([0, 0, panel_w, 46], fill=(28, 34, 44))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([24 + i * 28, 16, 38 + i * 28, 30], fill=c)
    d.text((panel_w // 2, 23), title, font=font(MONO, 22), fill=(150, 160, 176), anchor="mm")

    f, fb = font(MONO, 25), font(MONO_B, 25)
    line_h = 34
    top = 70 - int(scroll * line_h)
    for i, line in enumerate(lines):
        y = top + i * line_h
        if y < 52 or y > panel_h - 24:
            continue
        shown = line[:reveal_chars] if (reveal_chars is not None and i == 0) else line
        if highlight and highlight[0] <= i < highlight[1]:
            d.rectangle([16, y - 4, panel_w - 16, y + line_h - 6], fill=(46, 32, 24))
        colour, bold = line_colour(line)
        d.text((36, y), shown, font=fb if bold else f, fill=colour)
        if reveal_chars is not None and i == 0 and reveal_chars <= len(line):
            cx = 36 + f.getlength(shown)
            d.rectangle([cx + 2, y + 2, cx + 14, y + 28], fill=(255, 255, 255))
    return panel


@dataclass
class Scene:
    start: float
    end: float
    render: object

    def __contains__(self, t: float) -> bool:
        return self.start <= t < self.end


ORIENT_LINES = [
    "$ python -m say_it_print_it.orient bead_chain_winder_wheel.stl",
    "",
    "Which way up:",
    "",
    "  orientation                overhang    bed contact   height",
    "  as generated               2087.7mm2     13067.6mm2   14.0mm",
    "  flipped 180 about X        1630.0mm2     13509.9mm2   14.0mm  <-- best",
    "  on its side, +90 about X   4530.2mm2       105.0mm2  160.0mm",
    "  on its side, -90 about X   4530.4mm2       104.9mm2  160.0mm",
    "  on its side, +90 about Y   4552.7mm2        98.0mm2  160.0mm",
    "  on its side, -90 about Y   4572.2mm2        79.8mm2  160.0mm",
    "",
    "Flip it. The file as generated prints worse than upside down.",
]


def build_scenes(duration: float):
    winder = Image.open(ASSETS / "winder_real.jpg").convert("RGB")
    bracket = Image.open(ASSETS / "generated_bracket_render.png").convert("RGB")
    gen_lines = ["$ say-it-print-it \"a wall bracket for a 608 bearing\""] + \
        (ASSETS / "gen_transcript.txt").read_text().rstrip().splitlines()
    def wrap_mono(lines: list[str], width: int = 92) -> list[str]:
        out: list[str] = []
        for line in lines:
            if len(line) <= width:
                out.append(line)
                continue
            lead = len(line) - len(line.lstrip())
            indent = " " * (lead + 10)
            cur = " " * lead
            for w in line.split():
                trial = f"{cur} {w}" if cur.strip() else cur + w
                if len(trial) <= width:
                    cur = trial
                else:
                    out.append(cur)
                    cur = indent + w
            if cur:
                out.append(cur)
        return out

    pf_lines = wrap_mono(
        ["$ say-it-print-it preflight bead_chain_winder_wheel.gcode"] +
        (ASSETS / "preflight_transcript.txt").read_text().rstrip().splitlines())

    def scene_opening(t: float) -> Image.Image:
        f = base_frame()
        img = fit(winder, 1400, 800)
        # slow push-in
        z = 1.0 + 0.06 * ease(t / 8.0)
        img = img.resize((int(img.width * z), int(img.height * z)), Image.LANCZOS)
        paste_centred(f, img, cy=470)
        lower_third(
            f, "One part, spoken description to the wall",
            "Bead-chain winder — 7 printed parts, 12 review rounds, and every "
            "failure was reported as success by the stage that produced it.",
            alpha=ease((t - 0.4) / 0.6))
        return f

    def scene_generate(t: float) -> Image.Image:
        local = t - 8.0
        f = base_frame()
        first = gen_lines[0]
        reveal = int(min(1.0, local / 1.6) * len(first)) if local < 1.6 else None
        shown = gen_lines if local >= 1.6 else [first]
        max_scroll = max(0, len(gen_lines) - 21)
        scroll = ease(max(0.0, (local - 2.2) / 9.0)) * max_scroll
        paste_centred(f, terminal_panel(shown, reveal_chars=reveal, scroll=scroll), cy=470)
        lower_third(
            f, "Zoo text-to-cad generates it. The assay decides if it is real.",
            "Live run. The Agent API returns KCL and a STEP; every generated part "
            "then faces the same battery hand-written CAD gets.",
            alpha=ease((local - 0.6) / 0.6))
        return f

    def scene_bracket(t: float) -> Image.Image:
        local = t - 22.0
        f = base_frame()
        img = fit(bracket, 1000, 720)
        paste_centred(f, img, cy=440)
        d = ImageDraw.Draw(f)
        a = ease(local / 0.5)
        text(d, (1330, 300), "7 checks passed", font(MONO_B, 46), GREEN, alpha=a)
        for i, (k, v) in enumerate([
                ("solid.count", "1 connected solid"),
                ("dimension.bbox", "72 x 86 x 19 mm"),
                ("mesh_agreement", "0.01% apart"),
                ("min_feature", "> 0.42 mm"),
                ("overhang", "self-supporting")]):
            text(d, (1330, 380 + i * 52), f"{k:>14}", font(MONO, 27), MUTED, alpha=a)
            text(d, (1330 + 320, 380 + i * 52), v, font(MONO, 27), INK, alpha=a)
        lower_third(
            f, "Findings, not booleans",
            "What was checked, what was measured, and what it means for the "
            "physical part.", alpha=ease((local - 0.4) / 0.6))
        return f

    def scene_orient(t: float) -> Image.Image:
        local = t - 32.0
        f = base_frame()
        hl = (6, 7) if local > 1.6 else None
        paste_centred(f, terminal_panel(ORIENT_LINES, highlight=hl), cy=470)
        lower_third(
            f, "Orientation is measured, not judged",
            "Six candidate orientations of the real winder wheel. A render "
            "cannot see that the file prints better upside down; the numbers can.",
            alpha=ease(local / 0.6))
        return f

    def scene_preflight(t: float) -> Image.Image:
        local = t - 42.0
        f = base_frame()
        block = next(i for i, l in enumerate(pf_lines) if l.lstrip().startswith("BLOCK"))
        refused = next(i for i, l in enumerate(pf_lines) if l.startswith("REFUSED"))
        hl = None
        if local > 3.4:
            hl = (refused, refused + 1)
        elif local > 1.6:
            hl = (block, block + 1)
        paste_centred(f, terminal_panel(pf_lines, highlight=hl), cy=470)
        lower_third(
            f, "The last gate reads the machine, not the plan",
            "Not staged: at capture time the printer really was mid-print, and "
            "the gate really refused. Three states — ok, BLOCK, and ? for what "
            "the machine cannot answer.", alpha=ease(local / 0.6))
        return f

    def scene_end(t: float) -> Image.Image:
        local = t - 53.0
        f = base_frame()
        img = fit(winder, 760, 420)
        paste_centred(f, img, cy=300)
        d = ImageDraw.Draw(f)
        a = ease(local / 0.6)
        text(d, (W // 2, 640), '"It worked" is not a claim any single stage gets to make.',
             font(SANS_B, 52), INK, anchor="mm", alpha=a)
        if local > 1.0:
            a2 = ease((local - 1.0) / 0.6)
            text(d, (W // 2, 760), "github.com/vasparshin/text-to-3d-print",
                 font(MONO_B, 46), RED, anchor="mm", alpha=a2)
            text(d, (W // 2, 850), "#ZooAPIMakeathon", font(SANS, 36), MUTED,
                 anchor="mm", alpha=a2)
        return f

    return [
        Scene(0.0, 8.0, scene_opening),
        Scene(8.0, 22.0, scene_generate),
        Scene(22.0, 32.0, scene_bracket),
        Scene(32.0, 42.0, scene_orient),
        Scene(42.0, 53.0, scene_preflight),
        Scene(53.0, duration + 0.5, scene_end),
    ]


def narration_duration(ffmpeg: str) -> float:
    p = subprocess.run([ffmpeg, "-i", str(HERE / "narration.mp3")],
                       capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
    if not m:
        raise RuntimeError("could not read narration duration")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def main() -> int:
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    duration = narration_duration(ffmpeg) + 0.7
    print(f"narration {duration - 0.7:.1f}s -> video {duration:.1f}s")

    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)

    scenes = build_scenes(duration)
    total = int(duration * FPS)
    for n in range(total):
        t = n / FPS
        scene = next((s for s in scenes if t in s), scenes[-1])
        scene.render(t).save(BUILD / f"f{n:05d}.png")
        if n % 300 == 0:
            print(f"  {n}/{total} frames", flush=True)

    out = HERE / "text-to-3d-print-demo.mp4"
    subprocess.run([
        ffmpeg, "-y",
        "-framerate", str(FPS), "-i", str(BUILD / "f%05d.png"),
        "-i", str(HERE / "narration.mp3"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium",
        "-c:a", "aac", "-b:a", "160k", "-shortest",
        str(out),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
