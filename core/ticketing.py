import re
from dataclasses import dataclass, field

from core import rules

TYPES = ["Arıza", "Şikâyet", "Arıza ve şikâyet", "Talep", "Bilgi"]
PRIORITIES = ["Yüksek", "Normal"]
OPERATOR = "Operatör"
SUMMARY_SENTENCES = 2

_MENTIONED, _REPORTED = 1, 2


@dataclass
class Ticket:
    number: str = ""
    unit: str = ""
    type: str = "Bilgi"
    topic: str = rules.OTHER_TOPIC
    related_topics: list[str] = field(default_factory=list)
    priority: str = "Normal"
    car_park: str = ""
    plate: str = ""
    title: str = ""
    summary: str = ""
    description: str = ""
    note: str = ""
    hold_reason: str = ""

    @property
    def is_open(self) -> bool:
        return bool(self.number)

    @property
    def can_auto_open(self) -> bool:
        return bool(self.unit) and self.type != "Bilgi"


def build(turns: list[tuple[str, str]]) -> Ticket:
    """(konuşan, metin) sırasından kaydın sınıflandırmasını üretir."""
    sentences = _sentences(turns)
    # Operatörün karşılama cümleleri konu tespitini yanıltmasın diye dışarıda bırakılır.
    caller = [text for speaker, text in sentences if speaker != OPERATOR]
    caller_text = normalize(" ".join(caller))
    full_text = " ".join(text for _, text in sentences)

    topics = _rank_topics(caller)
    ranked = sorted(topics, key=topics.get, reverse=True)
    ticket = Ticket(
        priority="Yüksek" if _matches(rules.URGENT, caller_text) else "Normal",
        car_park=_find_car_park(full_text),
        plate=_find_plate(full_text),
    )
    if ranked:
        ticket.topic = ranked[0]
        ticket.unit = rules.TOPICS[ranked[0]][0] or ""
        ticket.related_topics = [t for t in ranked[1:] if topics[t] == _REPORTED]

    has_problem = _REPORTED in topics.values()
    ticket.type = _classify(caller_text, has_problem, is_technical=bool(ticket.unit))
    ticket.title = " - ".join(
        filter(None, [ticket.car_park, f"{ticket.topic}: {ticket.type.lower()}"])
    )
    ticket.summary = _summarize(caller)
    ticket.note = _note(caller_text, ticket.related_topics)
    ticket.hold_reason = _hold_reason(ticket)
    return ticket


def normalize(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "ı").lower()
    return text.translate(str.maketrans("âîû", "aiu"))


def _matches(pattern: str, text: str) -> bool:
    return re.search(rf"(?<!\w)(?:{pattern})", text) is not None


def _sentences(turns: list[tuple[str, str]]) -> list[tuple[str, str]]:
    merged: list[tuple[str, str]] = []
    for speaker, text in turns:
        if merged and merged[-1][0] == speaker:
            merged[-1] = (speaker, f"{merged[-1][1]} {text}")
        else:
            merged.append((speaker, text))
    return [
        (speaker, sentence)
        for speaker, text in merged
        for sentence in re.split(r"(?<=[.!?])\s+", text.strip())
        if sentence
    ]


def _rank_topics(caller: list[str]) -> dict[str, int]:
    scores: dict[str, int] = {}
    for sentence in map(normalize, caller):
        score = _REPORTED if _matches(rules.PROBLEM, sentence) else _MENTIONED
        for topic, (_, pattern) in rules.TOPICS.items():
            if _matches(pattern, sentence):
                scores[topic] = max(scores.get(topic, 0), score)
    return scores


def _classify(caller_text: str, has_problem: bool, is_technical: bool) -> str:
    complaint = _matches(rules.COMPLAINT, caller_text)
    if has_problem and is_technical:
        return "Arıza ve şikâyet" if complaint else "Arıza"
    if has_problem or complaint:
        return "Şikâyet"
    return "Talep" if _matches(rules.REQUEST, caller_text) else "Bilgi"


def _find_plate(text: str) -> str:
    match = rules.PLATE.search(text)
    return " ".join(match.groups()) if match else ""


def _find_car_park(text: str) -> str:
    for pattern in rules.CAR_PARK:
        if match := pattern.search(text):
            return match.group(1)
    return ""


def _summarize(sentences: list[str]) -> str:
    """Sorunu en iyi anlatan en fazla iki cümleyi özgün sırasıyla seçer."""
    topics = "|".join(pattern for _, pattern in rules.TOPICS.values())

    def weight(sentence: str) -> int:
        text = normalize(sentence)
        return (
            2 * _matches(rules.PROBLEM, text)
            + 2 * _matches(topics, text)
            + _matches(rules.URGENT, text)
            + _matches(rules.RECURRING, text)
        )

    ranked = sorted(range(len(sentences)), key=lambda i: -weight(sentences[i]))
    chosen = [i for i in ranked[:SUMMARY_SENTENCES] if weight(sentences[i])] or ranked[:1]
    return " ".join(sentences[i] for i in sorted(chosen))


def _note(caller_text: str, related: list[str]) -> str:
    parts = []
    if _matches(rules.RECURRING, caller_text):
        parts.append("Tekrar eden sorun")
    if related:
        names = (f"{t} ({rules.TOPICS[t][0] or 'birim belirlenmeli'})" for t in related)
        parts.append("İlgili diğer konular: " + ", ".join(names))
    return " · ".join(parts)


def _hold_reason(ticket: Ticket) -> str:
    if ticket.topic == rules.OTHER_TOPIC:
        return "Metinde bilinen bir konu bulunamadı."
    if not ticket.unit:
        return f"“{ticket.topic}” konusu üç şeflikten birine tanımlı değil."
    if ticket.type == "Bilgi":
        return "Arıza, şikâyet veya talep ifadesi bulunamadı."
    return ""
