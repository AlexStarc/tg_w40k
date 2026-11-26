import json
import shutil
import subprocess
import wave

import pytest

from chronicle.render import render_episode


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required")
def test_render_is_vertical_with_audio(tmp_path):
    wav = tmp_path / "clip.wav"
    with wave.open(str(wav), "wb") as audio:
        audio.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
        audio.writeframes(bytes(44100))
    video = tmp_path / "video.mp4"
    render_episode(
        {"title": "Архив", "scenes": [{"narration": "Начинаем хронику."}] * 2},
        [wav, wav], tmp_path, video,
    )
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", video])
    streams = json.loads(raw)["streams"]
    assert (streams[0]["codec_name"], streams[0]["width"], streams[0]["height"]) == ("h264", 720, 1280)
    assert streams[1]["codec_name"] == "aac"
    assert float(streams[1]["duration"]) == pytest.approx(1, abs=0.15)
