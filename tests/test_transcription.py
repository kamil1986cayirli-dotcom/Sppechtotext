from types import SimpleNamespace

from core import export
from core.transcription import Options, Segment, speaker_names, to_text, transcribe

CALL = [
    Segment(0.0, 2.0, "İyi günler.", 0.9, 0),
    Segment(2.5, 4.0, "Merhaba.", 0.9, 1),
    Segment(4.2, 5.0, "Bariyer açılmıyor.", 0.4, 1),
]


def test_long_pause_splits_turns():
    words = [
        SimpleNamespace(start=0.0, end=0.5, word=" Merhaba."),
        SimpleNamespace(start=5.0, end=5.5, word=" Evet."),
    ]
    raw = SimpleNamespace(start=0.0, end=5.5, text=" Merhaba. Evet.", avg_logprob=-0.1, words=words)
    model = SimpleNamespace(
        transcribe=lambda *args, **kwargs: (iter([raw]), SimpleNamespace(language="tr"))
    )
    language, segments = transcribe(model, None, Options(), channel=0)
    assert language == "tr"
    assert [(s.start, s.text) for s in segments] == [(0.0, "Merhaba."), (5.0, "Evet.")]


def test_dialogue_merges_consecutive_turns():
    text = to_text(CALL, speaker_names(CALL))
    assert text == "Operatör: İyi günler.\n\nArayan: Merhaba. Bariyer açılmıyor."


def test_speakers_can_be_swapped():
    assert speaker_names(CALL, swapped=True) == {1: "Operatör", 0: "Arayan"}


def test_srt_timestamps():
    srt = export.segments_to_srt([Segment(3661.5, 3662.0, "Test", 0.9)], {})
    assert "01:01:01,500 --> 01:01:02,000" in srt


def test_csv_escapes_formulas():
    content = export.segments_to_csv([Segment(0, 1, "=1+1", 0.9)], {}).decode("utf-8-sig")
    assert ";'=1+1;" in content
