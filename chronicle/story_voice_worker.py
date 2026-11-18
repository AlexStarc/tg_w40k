import json
import sys
from pathlib import Path

import mlx.core as mx
import mlx_speech
from mlx_speech.audio import write_wav


def main():
    root = Path(sys.argv[1])
    turns = json.loads((root / "turns.json").read_text())
    model = mlx_speech.tts.load("fish-s2-pro")
    profile = Path(sys.argv[2])
    archivist = model.prepare_reference(
        str(profile / "archivist.wav"),
        reference_text=(profile / "archivist.txt").read_text(encoding="utf-8").strip(),
    )
    for i, turn in enumerate(turns):
        tag = turn["style"]
        if turn["voice"] == "narrator":
            result = model.generate(turn["text"], reference_audio=archivist)
        else:
            result = model.generate(f"[{tag}] {turn['text']}")
        if not result.waveform.size:
            raise ValueError(f"Empty voice at turn {i + 1}")
        write_wav(str(root / f"voice-{i:02d}.wav"), result.waveform, sample_rate=result.sample_rate)
        mx.clear_cache()
        print(f"Fish: {i + 1}/{len(turns)}", flush=True)


if __name__ == "__main__":
    main()
