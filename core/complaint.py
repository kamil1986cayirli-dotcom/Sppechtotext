import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from html.parser import HTMLParser

from core.text import normalize, sentence_case

SUBJECT = re.compile(r"(\d+-\d+)\s+nolu\s+çözüm merkezi başvurunuz hakkında", re.IGNORECASE)

# ad, tckn, doğum tarihi, iletişim ve güvenlik no kaydedilmiyor
KEPT = (
    "başvuru no", "dış birim numarası", "başvuru tarihi", "çözüm süresi", "birim", "konu", "ilçe",
    "mahalle", "cadde", "sokak", "kapı no", "daire no", "adres", "şehir rehberi linki",
    "olay tarihi", "plaka", "hat no", "otobüs numarası", "sözleşme numarası",
    "başvuru açıklaması", "özet", "notlar",
)
PERSONAL = ("ad", "soyad", "tckn", "doğum tarihi", "güvenlik no", "iletişim bilgisi")
_LINE = re.compile(r"^\s*([^:\n]{2,70}?)\s*:[ \t]*(.*)$")


class ComplaintError(ValueError):
    pass


@dataclass(frozen=True)
class Complaint:
    reference: str
    body: str
    text: str
    category: str = ""
    district: str = ""
    plate: str = ""
    due_at: str = ""

    @property
    def subject(self) -> str:
        return f"{self.reference} Nolu Çözüm Merkezi Başvurunuz Hakkında"


def parse(body: str, subject: str = "") -> Complaint:
    if re.search(r"<(?:html|body|div|p|br|table)\b", body, re.IGNORECASE):
        body = html_to_text(body)
    fields = read_fields(body)
    reference = fields.get("başvuru no", "")
    if not re.fullmatch(r"\d+-\d+", reference):
        raise ComplaintError("BAŞVURU NO alanı bulunamadı. E-postanın tamamını yapıştırın.")
    match = SUBJECT.search(subject)
    if subject and (not match or match.group(1) != reference):
        raise ComplaintError("Konu satırı başvuru numarasıyla uyuşmuyor.")

    category = fields.get("konu", "")
    text = fields.get("başvuru açıklaması") or fields.get("özet") or category
    if not text:
        raise ComplaintError("BAŞVURU AÇIKLAMASI alanı boş.")
    return Complaint(
        reference=reference,
        body="\n".join(f"{name.replace('i', 'İ').upper()}: {fields[name]}"
                       for name in KEPT if fields.get(name)),
        text=sentence_case(text),
        category=category,
        district=sentence_case(fields.get("ilçe", "")).title(),
        plate=_format_plate(fields.get("plaka", "")),
        due_at=_due_date(fields.get("başvuru tarihi", ""), fields.get("çözüm süresi", "")),
    )


def read_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    current = None
    for line in body.replace("\xa0", " ").splitlines():
        match = _LINE.match(line)
        label = _label(match.group(1)) if match else None
        if label:
            current, value = label, match.group(2)
        else:
            value = line
        if current in KEPT:
            fields[current] = re.sub(r"\s+", " ", f"{fields.get(current, '')} {value}").strip()
    return fields


def description(body: str) -> str:
    fields = read_fields(body)
    return fields.get("başvuru açıklaması") or fields.get("özet") or fields.get("konu", "")


def _label(raw: str) -> str | None:
    name = re.sub(r"\s+", " ", normalize(raw)).strip()
    if name in KEPT or name in PERSONAL:
        return name
    return "iletişim bilgisi" if name.startswith("iletişim bilgisi") else None


def _format_plate(raw: str) -> str:
    compact = re.sub(r"[^0-9A-Z]", "", raw.upper())
    match = re.fullmatch(r"(\d{2})([A-Z]{1,3})(\d{2,5})", compact)
    return " ".join(match.groups()) if match else raw.strip()


def _due_date(applied_at: str, days: str) -> str:
    match = re.match(r"\d{2}\.\d{2}\.\d{4}", applied_at)
    if not match or not days.isdecimal():
        return ""
    try:
        start = datetime.strptime(match.group(), "%d.%m.%Y")
    except ValueError:
        return ""
    return (start + timedelta(days=int(days))).date().isoformat()


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    lines = (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in "".join(parser.parts).split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


class _TextExtractor(HTMLParser):
    _BREAKS = {"br", "p", "div", "tr", "li", "h1", "h2", "h3", "table"}
    _SKIPPED = {"style", "script", "head", "title"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIPPED:
            self._skip += 1
        elif tag in self._BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIPPED:
            self._skip = max(0, self._skip - 1)
        elif tag in self._BREAKS:
            self.parts.append("\n")
        elif tag == "td":
            self.parts.append(" ")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(re.sub(r"\s+", " ", data))
