import json
import sys
import time
from collections import deque

import pyaudiowpatch as pa


def capture(audio, device):
    channels = device["maxInputChannels"]
    sample_rate = int(device["defaultSampleRate"])
    frames = sample_rate // 50
    bytes_per_frame = channels * 2
    chunk_size = frames * bytes_per_frame
    packets = deque(maxlen=6)
    pending = bytearray()

    def collect(data, frame_count, time_info, status_flags):
        if data:
            packets.append(data)
        return None, pa.paContinue

    with audio.open(
        format=pa.paInt16,
        channels=channels,
        rate=sample_rate,
        input=True,
        input_device_index=device["index"],
        frames_per_buffer=frames,
        stream_callback=collect,
    ) as stream:
        header = dict(name=device["name"], channels=channels, rate=sample_rate)
        sys.stdout.buffer.write(json.dumps(header).encode("ascii") + b"\n")
        sys.stdout.buffer.flush()

        next_tick = time.monotonic()
        while stream.is_active():
            # WASAPI may stop delivering packets when the output goes idle.
            while len(pending) < chunk_size:
                try:
                    pending.extend(packets.popleft())
                except IndexError:
                    break
            chunk = pending[:chunk_size]
            del pending[:chunk_size]
            sys.stdout.buffer.write(chunk.ljust(chunk_size, b"\0"))
            sys.stdout.buffer.flush()

            next_tick += frames / sample_rate
            now = time.monotonic()
            if next_tick < now:
                next_tick = now
            time.sleep(next_tick - now)
        raise RuntimeError("WASAPI audio stream stopped")


if __name__ == "__main__":
    with pa.PyAudio() as audio:
        device = audio.get_default_wasapi_loopback()
        capture(audio, device)
