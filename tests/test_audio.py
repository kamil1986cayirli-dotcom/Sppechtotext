import wave

import numpy as np
import pytest

from core import audio


def write_wav(path, *channels):
    data = (np.stack(channels, axis=1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(len(channels))
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(data.tobytes())
    return path


@pytest.fixture
def voices():
    rng = np.random.default_rng(7)
    return rng.normal(0, 0.1, (2, 16000)).clip(-1, 1)


def test_separate_speakers_are_kept_apart(tmp_path, voices):
    recording = audio.load(write_wav(tmp_path / "call.wav", *voices), tmp_path)
    assert recording.is_split
    assert recording.duration == pytest.approx(2, abs=0.05)


def test_identical_channels_are_treated_as_mono(tmp_path, voices):
    recording = audio.load(write_wav(tmp_path / "a.wav", voices[0], voices[0]), tmp_path)
    assert not recording.is_split


def test_silent_channel_is_ignored(tmp_path, voices):
    source = write_wav(tmp_path / "a.wav", voices[0], np.zeros_like(voices[0]))
    assert not audio.load(source, tmp_path).is_split


def test_rejects_non_audio(tmp_path):
    source = tmp_path / "note.mp3"
    source.write_text("ses değil")
    with pytest.raises(audio.AudioError):
        audio.load(source, tmp_path)
