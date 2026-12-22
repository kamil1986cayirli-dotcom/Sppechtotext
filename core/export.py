import csv
import io
from collections.abc import Iterable

from core.ticketing import Ticket
from core.transcription import Segment


def clock(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def segments_to_srt(segments: list[Segment], speakers: dict[int, str]) -> str:
    blocks = []
    for index, segment in enumerate(segments, start=1):
        prefix = f"{speakers[segment.channel]}: " if speakers else ""
        blocks.append(
            f"{index}\n{_srt_time(segment.start)} --> {_srt_time(segment.end)}\n"
            f"{prefix}{segment.text}\n"
        )
    return "\n".join(blocks)


def segments_to_csv(segments: list[Segment], speakers: dict[int, str]) -> bytes:
    return _csv(
        ["Başlangıç", "Bitiş", "Konuşan", "Metin", "Kontrol"],
        (
            [clock(s.start), clock(s.end), speakers.get(s.channel, ""), s.text,
             "Kontrol edin" if s.needs_review else ""]
            for s in segments
        ),
    )


def tickets_to_csv(tickets: list[tuple[str, Ticket]]) -> bytes:
    return _csv(
        ["Kayıt no", "Birim", "Öncelik", "Tür", "Konu", "Otopark", "Plaka",
         "Başlık", "Not", "Kayıt içeriği", "Ses dosyası"],
        (
            [t.number, t.unit, t.priority, t.type, t.topic, t.car_park, t.plate,
             t.title, t.note, t.description, filename]
            for filename, t in tickets
        ),
    )


def _srt_time(seconds: float) -> str:
    total, millis = divmod(round(seconds * 1000), 1000)
    return f"{total // 3600:02d}:{total // 60 % 60:02d}:{total % 60:02d},{millis:03d}"


def _csv(header: list[str], rows: Iterable[list[str]]) -> bytes:
    """Türkçe Excel ayracı ve UTF-8 BOM ile yazar."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(header)
    writer.writerows([_escape(cell) for cell in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")


def _escape(cell: str) -> str:
    # CSV injection
    return f"'{cell}" if cell.startswith(("=", "+", "-", "@")) else cell
