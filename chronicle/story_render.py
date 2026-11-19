import hashlib
import json
import os
import re
import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont, ImageOps

HERE = Path(__file__).parent
FONT = HERE.parent / "fonts/PTSans-Bold.ttf"
STYLES = (
    ("calm conversational tone", 0.94), ("measured firm voice", 0.98),
    ("dry amused tone", 1.03), ("brisk confident tone", 1.08),
    ("restrained skeptical tone", 1.12),
)
FPS = 24
PORTRAIT_ROLES = {
    "mechanicus": r"\b(?:техножрец\w*|техно-жрец\w*|магос\w*|скитари\w*)\b",
    "sororitas": r"\b(?:канонисс\w*|сорорит\w*|сестр[аы] битвы)\b",
    "astra-militarum": r"\b(?:гвардеец\w*|гвардейц\w*|астра милитарум|имперск\w+ гварди\w+)\b",
    "custodes": r"\b(?:кустодес\w*|кустодиан\w*)\b",
    "astartes": r"\b(?:астартес\w*|космодесантник\w*|ультрамарин\w*)\b",
}


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def style(speaker, voice):
    if voice == "narrator":
        return "", 1.0
    if voice == "vox":
        return "urgent clipped radio dispatch", 0.95
    return STYLES[hashlib.sha256(speaker.encode()).digest()[0] % len(STYLES)]


def wrap(draw, text, font, limit):
    lines, current = [], ""
    for word in text.split():
        line = f"{current} {word}".strip()
        if current and draw.textlength(line, font=font) > limit:
            lines.append(current)
            current = word
        else:
            current = line
    return [*lines, current]


def captions(text):
    draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lines = wrap(draw, text, ImageFont.truetype(FONT, 37), 625)
    return ["\n".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]


def select_portrait(speaker, rows):
    if re.search(r"\b(?:хаос\w*|еретик\w*|предател\w*)\b", speaker, re.IGNORECASE):
        return None
    roles = [key for key, pattern in PORTRAIT_ROLES.items() if re.search(pattern, speaker, re.IGNORECASE)]
    if len(roles) != 1:
        return None
    candidates = sorted(
        (row for row in rows if {"portrait", "role:" + roles[0]}.issubset(row["tags"])),
        key=lambda row: row["file"],
    )
    if not candidates:
        return None
    slot = int.from_bytes(hashlib.sha256(speaker.casefold().encode()).digest()[:2], "big")
    return candidates[slot % len(candidates)]


def overlay(path, title, speaker, caption, role, credit, day, portrait=None, username=None):
    layer = Image.new("RGBA", (720, 1280))
    draw = ImageDraw.Draw(layer)
    small, large, sub = (ImageFont.truetype(FONT, x) for x in (20, 39, 37))
    draw.rectangle((0, 0, 720, 230), fill=(16, 19, 16, 220))
    draw.line((28, 229, 692, 229), fill="#ac8852", width=2)
    draw.text((33, 30), f"ИМПЕРСКИЙ АРХИВ   /   {day:%d·%m·%Y}", font=small, fill="#c0a77f")
    heading = "\n".join(wrap(draw, title, large, 652)[:2])
    draw.multiline_text((32, 63), heading, font=large, fill="#ece3ce", spacing=1)
    color = {"narrator": "#f1c77d", "vox": "#9ed8bc", "character": "#e6dec7"}[role]
    label = f"@{username} · {speaker}" if username else speaker
    lines = wrap(draw, label, small, 652)
    if len(lines) > 2:
        lines = lines[:2]
        lines[-1] += "…"
    draw.multiline_text((34, 164), "\n".join(lines), font=small, fill=color, spacing=3)
    draw.rounded_rectangle((24, 1046, 696, 1174), radius=12, fill=(10, 12, 11, 224))
    draw.multiline_text((360, 1071), caption, font=sub, fill="#fff3d7",
                        anchor="ma", align="center", spacing=7)
    draw.text((360, 1230), credit,
              font=small, fill="#e5dccc", anchor="mm", stroke_width=2, stroke_fill="#111111")
    if portrait is not None:
        draw.rectangle((460, 253, 688, 550), fill="#111310", outline="#ac8852", width=3)
        with Image.open(portrait) as source:
            inset = ImageOps.fit(source.convert("RGBA"), (216, 285), centering=(0.5, 0.35))
        layer.alpha_composite(inset, (466, 259))
    layer.save(path)


def render_story(data, root, day, output):
    voices = {}
    turns = [turn.copy() for turn in data["turns"]]
    for turn in turns:
        speaker, voice = str(turn["speaker_key"]), turn["voice"]
        turn["style"], turn["pitch"] = voices.setdefault((voice, speaker), style(speaker, voice))
    bank = root / "backgrounds"
    catalog = json.loads((bank / "catalog.json").read_text())
    catalog = [
        row for row in catalog
        if Path(row["file"]).name == row["file"] and (bank / row["file"]).is_file()
    ]
    if not catalog:
        raise ValueError("No local background images")
    with TemporaryDirectory(dir=output.parent, prefix=".flash-") as folder:
        work = Path(folder)
        (work / "turns.json").write_text(json.dumps(turns, ensure_ascii=False))
        subprocess.run(
            ["uv", "run", "--offline", "--no-project", "--python", "3.13", "--with",
             "mlx-speech==0.5.6", "python", HERE / "story_voice_worker.py", work, root / "voices"],
            env={"PATH": os.environ["PATH"], "HOME": str(Path.home()), "HF_HUB_OFFLINE": "1"},
            check=True,
        )
        frame_num, section_frame, seq = 0, 0, 0
        last_visual = None
        clips = []
        source = None
        used_assets = set()
        shown_speakers = set()
        last_portrait_frame = -FPS * 12
        portrait_count = 0
        with wave.open(str(work / "sound.wav"), "wb") as mix:
            mix.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
            for i, turn in enumerate(turns):
                ratio = turn["pitch"]
                pace = 0.94 if turn["voice"] == "narrator" else 1.0
                filters = f"asetrate={round(44100 * ratio)},aresample=44100,atempo={pace / ratio:.6f}"
                if turn["voice"] == "narrator":
                    filters = "anull"
                if turn["voice"] == "vox":
                    filters += ",highpass=f=360,lowpass=f=3200,acompressor=threshold=0.09:ratio=3"
                processed = work / "processed.wav"
                ffmpeg("-i", work / f"voice-{i:02d}.wav", "-af", filters,
                       "-ac", "1", "-c:a", "pcm_s16le", processed)
                with wave.open(str(processed)) as clip:
                    count = clip.getnframes()
                    audio = clip.readframes(count)
                sample_frame = 44100 / FPS
                frames = max(1, round((count + 4400) / sample_frame))
                expected_samples = round((frame_num + frames) * sample_frame) - round(frame_num * sample_frame)
                mix.writeframes(audio + bytes(max(0, expected_samples - count) * 2))
                turn_start = frame_num
                frame_num += frames
                visual = (turn["section"], turn["shot"])
                if visual != last_visual:
                    section_frame = 0
                    last_visual = visual
                    matches = [
                        row for row in catalog if turn["shot"] in row["tags"]
                        and not {"text", "ui", "promo"}.intersection(row["tags"])
                    ]
                    available = [row for row in matches if row["file"] not in used_assets]
                    options = available or matches or catalog
                    source = min(options, key=lambda row: (
                        "portrait-format" not in row["tags"], len(set(row["tags"]) & {"battle"}), row["file"],
                    ))
                    used_assets.add(source["file"])
                    with Image.open(bank / source["file"]) as supplied:
                        ImageOps.fit(supplied.convert("RGB"), (1080, 1920),
                                     centering=(0.5, 0.42)).save(work / "background.jpg")
                cues = captions(turn["text"])
                portrait = None
                speaker_key = turn["speaker_key"]
                if (turn["voice"] != "narrator" and speaker_key not in shown_speakers
                        and turn_start - last_portrait_frame >= FPS * 12 and portrait_count < 3):
                    selected = select_portrait(turn["speaker"], catalog)
                    if selected:
                        portrait = bank / selected["file"]
                        shown_speakers.add(speaker_key)
                        last_portrait_frame = turn_start
                        portrait_count += 1
                total = sum(map(len, cues))
                elapsed, used = 0, 0
                for idx, caption in enumerate(cues):
                    used += len(caption)
                    end = frames if idx == len(cues) - 1 else round(frames * used / total)
                    duration = end - elapsed
                    if duration <= 0:
                        continue
                    credit = source["game"].replace("Warhammer 40,000: ", "")
                    overlay(work / "overlay.png", turn["section"], turn["speaker"], caption,
                            turn["voice"], "W40K   •   " + credit, day,
                            portrait=portrait if idx == 0 else None, username=turn["username"])
                    name = f"scene-{seq:03d}.mp4"
                    clips.append(f"file '{name}'\n")
                    zoom = f"1+0.095*(1-exp(-(on+{section_frame})/105))"
                    ffmpeg(
                        "-i", work / "background.jpg", "-i", work / "overlay.png",
                        "-filter_complex_threads", "1", "-filter_complex",
                        f"[0:v]zoompan=z='{zoom}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'"
                        f":d={duration}:s=720x1280:fps={FPS}[bg];[bg][1:v]overlay=format=auto,format=yuv420p",
                        "-frames:v", str(duration), "-c:v", "libx264", "-preset", "ultrafast",
                        "-an", work / name,
                    )
                    elapsed = end
                    section_frame += duration
                    seq += 1
                print(f"Montage: {i + 1}/{len(turns)}", flush=True)
        manifest = work / "scenes.txt"
        manifest.write_text("".join(clips))
        pending = work / "final.mp4"
        ffmpeg("-f", "concat", "-safe", "1", "-i", manifest, "-i", work / "sound.wav",
               "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
               "-b:a", "128k", "-movflags", "+faststart", pending)
        pending.replace(output)
    print(f"{len(used_assets)} different backgrounds loaded from the local bank.")
    print(f"{portrait_count} speaker portrait inserts.")
