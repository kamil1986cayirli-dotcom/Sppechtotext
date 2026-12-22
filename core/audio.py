import json
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16_000
MIN_DURATION = 0.1
SILENT_CHANNEL_STD = 0.002
MAX_CHANNEL_CORRELATION = 0.3
PLAYLIST_FORMATS = {"hls", "applehttp", "concat", "dash"}


class AudioError(Exception):
    pass


@dataclass(frozen=True)
class Audio:
    channels: list[np.ndarray]
    preview: bytes
    duration: float

    @property
    def is_split(self) -> bool:
        return len(self.channels) == 2


def load(source: Path, workdir: Path) -> Audio:
    """Dosyayı 16 kHz örneklere çevirir. Taraflar ayrı kanaldaysa iki kanal döner."""
    channel_count = _probe_channels(source)

    mono = workdir / "mono.wav"
    _decode(source, mono, "-ac", "1")
    samples = _read_wav(mono)
    duration = len(samples) / SAMPLE_RATE
    if duration < MIN_DURATION:
        raise AudioError("Bu dosyada ses bulunamadı.")

    preview = workdir / "preview.mp3"
    _run("ffmpeg", "-y", "-v", "error", "-i", str(mono), "-b:a", "40k", str(preview))

    channels = [samples]
    if channel_count == 2:
        left, right = (_read_channel(source, workdir, index) for index in range(2))
        if _has_separate_speakers(left, right):
            channels = [left, right]
    return Audio(channels, preview.read_bytes(), duration)


def _run(*command: str) -> str:
    result = subprocess.run(
        command, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL
    )
    if result.returncode != 0:
        raise AudioError("Dosya okunamadı. Bozuk, şifreli veya ses dosyası olmayabilir.")
    return result.stdout


def _probe_channels(source: Path) -> int:
    output = _run(
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "a:0",
        "-show_entries", "stream=channels:format=format_name", "-of", "json", str(source),
    )
    info = json.loads(output)
    formats = info.get("format", {}).get("format_name", "").split(",")
    # Çalma listesi sunucudaki başka dosyalara referans verebilir.
    if PLAYLIST_FORMATS.intersection(formats):
        raise AudioError("Çalma listeleri desteklenmiyor.")
    if not info.get("streams"):
        raise AudioError("Bu dosyada ses bulunamadı.")
    return int(info["streams"][0].get("channels", 1))


def _decode(source: Path, target: Path, *filters: str) -> None:
    _run(
        "ffmpeg", "-y", "-v", "error", "-protocol_whitelist", "file", "-i", str(source),
        "-map", "0:a:0", *filters, "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(target),
    )


def _read_channel(source: Path, workdir: Path, index: int) -> np.ndarray:
    target = workdir / f"channel_{index}.wav"
    _decode(source, target, "-af", f"pan=mono|c0=c{index}")
    return _read_wav(target)


def _read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as wav:
        frames = wav.readframes(wav.getnframes())
    return np.frombuffer(frames, np.int16).astype(np.float32) / 32768


def _has_separate_speakers(left: np.ndarray, right: np.ndarray) -> bool:
    if min(left.std(), right.std()) < SILENT_CHANNEL_STD:
        return False
    return abs(float(np.corrcoef(left, right)[0, 1])) < MAX_CHANNEL_CORRELATION
