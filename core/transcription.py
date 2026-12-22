import math
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

LOW_CONFIDENCE = 0.55
TURN_GAP = 0.7
PARAGRAPH_GAP = 1.5


@dataclass(frozen=True)
class Options:
    language: str | None = "tr"
    vocabulary: str = ""
    skip_silence: bool = True
    beam_size: int = 5


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    confidence: float
    channel: int | None = None

    @property
    def needs_review(self) -> bool:
        return self.confidence < LOW_CONFIDENCE


def transcribe(
    model, samples: np.ndarray, options: Options, channel: int | None = None
) -> tuple[str, Iterator[Segment]]:
    split = channel is not None
    segments, info = model.transcribe(
        samples,
        language=options.language,
        beam_size=options.beam_size,
        initial_prompt=options.vocabulary or None,
        vad_filter=options.skip_silence or split,
        word_timestamps=split,
        condition_on_previous_text=False,
    )
    return info.language, _convert(segments, channel)


def _convert(segments, channel: int | None) -> Iterator[Segment]:
    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue
        confidence = min(1.0, math.exp(segment.avg_logprob))
        if channel is None or not segment.words:
            yield Segment(segment.start, segment.end, text, confidence, channel)
            continue
        for words in _split_turns(segment.words):
            turn = "".join(word.word for word in words).strip()
            yield Segment(words[0].start, words[-1].end, turn, confidence, channel)


def _split_turns(words) -> Iterator[list]:
    """Karşı taraf araya girdiğinde sıranın bozulmaması için uzun duraklardan böler."""
    turn = []
    for word in words:
        if turn and word.start - turn[-1].end > TURN_GAP:
            yield turn
            turn = []
        turn.append(word)
    if turn:
        yield turn


def speaker_names(segments: list[Segment], swapped: bool = False) -> dict[int, str]:
    """İlk konuşan operatör kabul edilir. Tek kanallı kayıtta boş döner."""
    if not segments or segments[0].channel is None:
        return {}
    operator = segments[0].channel
    if swapped:
        operator = 1 - operator
    return {operator: "Operatör", 1 - operator: "Arayan"}


def to_text(segments: list[Segment], speakers: dict[int, str]) -> str:
    return _dialogue(segments, speakers) if speakers else _paragraphs(segments)


def _dialogue(segments: list[Segment], speakers: dict[int, str]) -> str:
    lines: list[str] = []
    previous = None
    for segment in segments:
        if segment.channel == previous:
            lines[-1] += f" {segment.text}"
        else:
            lines.append(f"{speakers[segment.channel]}: {segment.text}")
        previous = segment.channel
    return "\n\n".join(lines)


def _paragraphs(segments: list[Segment]) -> str:
    text = ""
    previous_end = 0.0
    for segment in segments:
        if text:
            text += "\n\n" if segment.start - previous_end > PARAGRAPH_GAP else " "
        text += segment.text
        previous_end = segment.end
    return text
