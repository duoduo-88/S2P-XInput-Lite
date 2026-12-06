"""Record what Windows is playing (WASAPI loopback) to a WAV file.

Usage:
    runtime\\python.exe tests\\record_loopback.py [seconds] [output.wav]

The recording stays on this computer; nothing is uploaded.  It captures the
default playback device the same way audio rumble does.
"""

import sys
import time
import wave
from pathlib import Path

import numpy as np
import pyaudiowpatch as pyaudio


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 20.0
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else (
        Path(__file__).resolve().parents[1] / "build" / "loopback_capture.wav"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    audio = pyaudio.PyAudio()
    try:
        wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)
        device = audio.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if not device.get("isLoopbackDevice"):
            device = audio.get_wasapi_loopback_analogue_by_dict(device)
        rate = int(device["defaultSampleRate"])
        channels = max(1, int(device["maxInputChannels"]))
        print(f"錄音裝置：{device['name']}（{rate} Hz，{channels} 聲道）")
        frames = []
        stream = audio.open(
            format=pyaudio.paFloat32, channels=channels, rate=rate,
            input=True, input_device_index=int(device["index"]),
            frames_per_buffer=1024,
        )
        try:
            end = time.perf_counter() + seconds
            last_shown = None
            while time.perf_counter() < end:
                if stream.get_read_available() >= 1024:
                    frames.append(stream.read(1024, exception_on_overflow=False))
                else:
                    time.sleep(0.005)
                left = int(end - time.perf_counter()) + 1
                if left != last_shown:
                    print(f"  錄音中… 剩 {left} 秒", end="\r")
                    last_shown = left
        finally:
            stream.stop_stream()
            stream.close()
    finally:
        audio.terminate()
    samples = np.frombuffer(b"".join(frames), dtype=np.float32)
    if samples.size == 0:
        print("\n沒有錄到任何聲音：錄音時要有聲音正在播放。")
        return
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(output), "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(pcm.tobytes())
    print(f"\n已存檔：{output}（{samples.size / channels / rate:.1f} 秒）")


if __name__ == "__main__":
    main()
