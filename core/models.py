"""Oturumda saklanan tipler. app.py her etkileşimde yeniden yürütüldüğü için burada tutulur."""
from dataclasses import dataclass

from core.ticketing import Ticket
from core.transcription import Options, Segment


@dataclass(frozen=True)
class Settings:
    quality: str
    compute_type: str
    options: Options


@dataclass
class Result:
    settings: Settings | None
    error: str = ""
    segments: list[Segment] | None = None
    preview: bytes = b""
    duration: float = 0.0
    elapsed: float = 0.0
    language: str = ""
    ticket: Ticket | None = None
    swapped: bool = False
