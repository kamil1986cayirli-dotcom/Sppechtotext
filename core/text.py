import re


def normalize(text: str) -> str:
    return lower(text).translate(str.maketrans("âîû", "aiu"))


def lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def sentence_case(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) < 0.7 * len(letters):
        return text
    # plaka, tutar gibi rakamlı parçalar olduğu gibi kalıyor
    words = (w if any(c.isdigit() for c in w) else lower(w) for w in text.split(" "))
    return re.sub(
        r"(^|[.!?]\s+)([a-zçğıöşü])",
        lambda m: m.group(1) + m.group(2).replace("i", "İ").upper(),
        " ".join(words),
    )
