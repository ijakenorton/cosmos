"""Local speech-to-text using faster-whisper on CUDA."""

import numpy as np
from faster_whisper import WhisperModel


class Transcriber:
    def __init__(self, model_size="small.en", device="cuda", compute_type="float16"):
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(audio, language="en", beam_size=1)
        return " ".join(segment.text for segment in segments).strip()


if __name__ == "__main__":
    import time

    from voice_control.audio import SpeechSegmenter

    transcriber = Transcriber()
    segmenter = SpeechSegmenter()

    print("Listening... speak a few phrases (Ctrl+C to stop)")
    for segment in segmenter.segments():
        start = time.time()
        text = transcriber.transcribe(segment)
        elapsed = time.time() - start
        print(f"heard ({elapsed * 1000:.0f}ms): {text!r}")
