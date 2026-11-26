"""Run all scenes in one offline Fish S2 Pro process under Python 3.13."""

import json
import sys
from pathlib import Path


def main():
    import mlx.core as mx
    import mlx_speech
    from mlx_speech.audio import write_wav

    manifest = Path(sys.argv[1])
    model = mlx_speech.tts.load("fish-s2-pro")
    for index, narration in enumerate(json.loads(manifest.read_text(encoding="utf-8"))):
        result = model.generate(narration)
        if result.waveform.size == 0:
            raise RuntimeError("Fish S2 Pro returned empty audio")
        write_wav(str(manifest.with_name(f"voice-{index}.wav")), result.waveform,
                  sample_rate=result.sample_rate)
        mx.clear_cache()


if __name__ == "__main__":
    main()
