import re
from dataclasses import dataclass
from html.parser import HTMLParser

SUBJECT = re.compile(r"(\d+-\d+)\s+nolu\s+çözüm merkezi başvurunuz hakkında", re.IGNORECASE)

# Şikâyet metnini taşıyan alan başlıkları; bulunamazsa gövdenin tamamı kullanılır.
_CONTENT_LABEL = re.compile(
    r"^\s*(?:başvuru|talep|şikayet|şikâyet)?\s*"
    r"(?:detayı|detay|içeriği|içerik|metni|açıklaması|açıklama|konusu ve içeriği)\s*:\s*(.*)$",
    re.IGNORECASE,
)
_LABEL = re.compile(r"^\s*[A-ZÇĞİÖŞÜ][\w .\-/]{1,38}\s*:(?:\s|$)")
_BOILERPLATE = re.compile(
    r"^\s*(?:sayın\b.*|merhaba,?|iyi günler,?|saygılarımızla.*|saygılarımla.*|bilgilerinize.*|"
    r"bu e-?posta.*|bu mesaj.*|lütfen bu e-?posta.*|.*gizlilik.*|-{2,}.*|_{2,}.*)$",
    re.IGNORECASE,
)


class ComplaintError(ValueError):
    pass


@dataclass(frozen=True)
class Complaint:
    reference: str
    subject: str
    body: str
    text: str


def parse(subject: str, body: str) -> Complaint:
    match = SUBJECT.search(subject)
    if not match:
        raise ComplaintError("Konu satırı Çözüm Merkezi başvuru biçiminde değil.")
    is_html = re.search(r"<(?:html|body|div|p|br|table)\b", body, re.IGNORECASE)
    plain = html_to_text(body) if is_html else body
    plain = plain.replace("\r\n", "\n").strip()
    if not plain:
        raise ComplaintError("E-posta gövdesi boş.")
    return Complaint(match.group(1), subject.strip(), plain, _extract_content(plain))


def _extract_content(body: str) -> str:
    lines = body.split("\n")
    for index, line in enumerate(lines):
        if match := _CONTENT_LABEL.match(line):
            content = [match.group(1)]
            for following in lines[index + 1:]:
                if _LABEL.match(following) or _BOILERPLATE.match(following):
                    break
                content.append(following)
            if text := _join(content):
                return text
    return _join(x for x in lines if not _BOILERPLATE.match(x) and not _LABEL.match(x)) or body


def _join(lines) -> str:
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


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
