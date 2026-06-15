"""Continuous microphone capture with Silero VAD speech segmentation."""

import numpy as np
import sounddevice as sd
from silero_vad import VADIterator, load_silero_vad

SAMPLE_RATE = 16000
# Silero VAD requires exactly this many samples per chunk at 16kHz.
CHUNK_SAMPLES = 512


class SpeechSegmenter:
    """Yields complete speech segments (as float32 numpy arrays) from the mic."""

    def __init__(self, threshold=0.5, min_silence_duration_ms=400, speech_pad_ms=200):
        model = load_silero_vad()
        self.vad_iterator = VADIterator(
            model,
            sampling_rate=SAMPLE_RATE,
            threshold=threshold,
            min_silence_duration_ms=min_silence_duration_ms,
            speech_pad_ms=speech_pad_ms,
        )

    def segments(self):
        """Generator yielding one numpy array per detected speech segment."""
        import queue

        chunk_queue: queue.Queue = queue.Queue()

        def callback(indata, frames, time_info, status):
            chunk_queue.put(indata[:, 0].copy())

        buffer = []
        recording = False

        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=CHUNK_SAMPLES,
            callback=callback,
        ):
            while True:
                chunk = chunk_queue.get()
                event = self.vad_iterator(chunk, return_seconds=False)

                if recording:
                    buffer.append(chunk)

                if event:
                    if "start" in event:
                        recording = True
                        buffer = [chunk]
                    if "end" in event and recording:
                        recording = False
                        yield np.concatenate(buffer)
                        buffer = []


if __name__ == "__main__":
    print("Listening... speak a few phrases (Ctrl+C to stop)")
    segmenter = SpeechSegmenter()
    for segment in segmenter.segments():
        duration = len(segment) / SAMPLE_RATE
        print(f"Speech segment captured: {duration:.2f}s, {len(segment)} samples")
