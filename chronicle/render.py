import os
import random
import subprocess
import textwrap
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = (720, 1280)
FONT = Path(__file__).resolve().parents[1] / "fonts/PTSans-Bold.ttf"


def _wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        if draw.textlength(word, font=font) > width:
            pieces = textwrap.wrap(word, width=16)
        else:
            pieces = [word]
        for piece in pieces:
            combined = f"{line} {piece}".strip()
            if line and draw.textlength(combined, font=font) > width:
                lines.append(line)
                line = piece
            else:
                line = combined
    return "\n".join([*lines, line])


def _draw_card(path, title, narration, index, total):
    image = Image.new("RGB", SIZE, "#141310")
    draw = ImageDraw.Draw(image)
    rng = random.Random(index)
    for _ in range(3500):
        x, y = rng.randrange(SIZE[0]), rng.randrange(SIZE[1])
        draw.point((x, y), fill=rng.choice(("#211d17", "#33271a", "#10100d")))
    for inset, color in ((36, "#725833"), (43, "#453622")):
        draw.rectangle((inset, inset, SIZE[0] - inset, SIZE[1] - inset), outline=color, width=2)
    label = ImageFont.truetype(FONT, 25)
    header = ImageFont.truetype(FONT, 49)
    draw.text((360, 130), "ИМПЕРСКИЙ АРХИВ   •   W40K", font=label, fill="#c6a577", anchor="mm")
    draw.multiline_text((360, 178), _wrap(draw, title[:96], header, 550), font=header,
                        fill="#e9d5ad", anchor="ma", align="center", spacing=4)
    draw.line((140, 380, 580, 380), fill="#725833", width=2)
    for font_size in (43, 39, 35, 31, 27):
        body = ImageFont.truetype(FONT, font_size)
        lines = _wrap(draw, narration, body, 540)
        box = draw.multiline_textbbox((0, 0), lines, font=body, spacing=12)
        if box[3] - box[1] <= 640:
            break
    draw.multiline_text((360, 440), lines, font=body, fill="#f0e6cf",
                        anchor="ma", align="center", spacing=12)
    draw.text((360, 1144), f"ФРАГМЕНТ {index + 1:02d} / {total:02d}",
              font=label, fill="#c6a577", anchor="mm")
    image.save(path)


def _ffmpeg(*args, cwd=None):
    try:
        subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args],
            cwd=cwd, check=True, capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("FFmpeg could not encode the episode") from exc


def render_episode(script, wavs, scratch: Path, destination: Path):
    scenes = script["scenes"]
    if not scenes or len(scenes) != len(wavs):
        raise ValueError("Expected one WAV per scene")
    clips = []
    for index, (scene, wav) in enumerate(zip(scenes, wavs, strict=True)):
        png, clip = scratch / f"card-{index}.png", scratch / f"clip-{index}.mp4"
        _draw_card(png, script["title"], scene["narration"], index, len(scenes))
        with wave.open(str(wav)) as audio:
            duration = audio.getnframes() / audio.getframerate()
        if duration <= 0:
            raise ValueError("Empty narration")
        _ffmpeg("-loop", "1", "-framerate", "24", "-i", png, "-i", wav,
                "-t", f"{duration:.6f}", "-c:v", "libx264", "-preset", "fast",
                "-tune", "stillimage", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-ar", "44100", "-ac", "1", clip)
        clips.append(f"file '{clip.name}'\n")
    manifest = scratch / "clips.txt"
    manifest.write_text("".join(clips), encoding="utf-8")
    _ffmpeg("-f", "concat", "-safe", "1", "-i", manifest.name, "-c", "copy",
            "-movflags", "+faststart", destination.absolute(), cwd=scratch)


def synthesize(script, scratch: Path) -> list[Path]:
    import json

    manifest = scratch / "scenes.json"
    manifest.write_text(
        json.dumps([scene["narration"] for scene in script["scenes"]], ensure_ascii=False),
        encoding="utf-8",
    )
    try:
        subprocess.run(
            ["uv", "run", "--offline", "--no-project", "--python", "3.13", "--with",
             "mlx-speech==0.5.6", "python", str(Path(__file__).with_name("fish_worker.py")),
             str(manifest)],
            env={**os.environ, "HF_HUB_OFFLINE": "1"}, check=True, capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("Fish S2 Pro failed; check the offline WAV probe in README.md") from exc
    return [scratch / f"voice-{index}.wav" for index in range(len(script["scenes"]))]
