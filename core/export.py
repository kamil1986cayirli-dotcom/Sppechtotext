import csv
import io
from collections.abc import Iterable

from core.jobs import Job
from core.transcription import Segment


def clock(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def day(value: str) -> str:
    return ".".join(reversed(value.split("-"))) if value else ""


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


def jobs_to_csv(jobs: list[Job]) -> bytes:
    return _csv(
        [
            "Kayıt no", "Kaynak", "Durum", "Şeflik", "Öncelik", "Son tarih", "Tür", "Konu",
            "153 konusu", "İlçe", "Otopark", "Plaka", "Başlık", "Özet", "Not", "Kayıt içeriği",
            "Çözüm notu", "Cevap",
        ],
        (
            [
                j.reference, j.source, j.status, j.unit, j.priority, day(j.due_at), j.type, j.topic,
                j.category, j.district, j.car_park, j.plate, j.title, j.summary, j.note, j.body,
                j.resolution, j.reply,
            ]
            for j in jobs
        ),
    )


def _srt_time(seconds: float) -> str:
    total, millis = divmod(round(seconds * 1000), 1000)
    return f"{total // 3600:02d}:{total // 60 % 60:02d}:{total % 60:02d},{millis:03d}"


def _csv(header: list[str], rows: Iterable[list[str]]) -> bytes:
    # Excel TR: ; ayraç, BOM şart
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(header)
    writer.writerows([_escape(cell) for cell in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")


def _escape(cell: str) -> str:
    # formül olarak çalışmasın
    return f"'{cell}" if cell.startswith(("=", "+", "-", "@")) else cell
