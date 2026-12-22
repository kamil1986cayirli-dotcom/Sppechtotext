"""Ses dosyalarını okur, metne çevirir ve dışa aktarır. Ekrandan bağımsızdır."""
import csv
import io
import json
import math
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Bu değerin altındaki bölümler ekranda "Kontrol edin" diye işaretlenir.
GUVEN_ESIGI = 0.55

# Çift kanallı kayıtta aynı kişinin sözü bu kadar saniye kesilirse yeni bölüm başlar.
SOZ_ARASI = 0.7


class SesHatasi(Exception):
    """Kullanıcıya gösterilebilecek, anlaşılır ses dosyası hatası."""


@dataclass
class SesBilgisi:
    sure: float
    kanal: int
    codec: str


@dataclass
class Bolum:
    baslangic: float
    bitis: float
    metin: str
    guven: float
    kanal: int | None = None  # yalnızca konuşmacılar ayrı kanaldaysa dolu

    @property
    def supheli(self) -> bool:
        return self.guven < GUVEN_ESIGI


def _calistir(*komut: str) -> str:
    sonuc = subprocess.run(komut, capture_output=True, text=True, errors="replace",
                           stdin=subprocess.DEVNULL)
    if sonuc.returncode != 0:
        raise SesHatasi("Dosya okunamadı. Bozuk, şifreli veya ses dosyası olmayabilir.")
    return sonuc.stdout


def incele(yol: Path) -> SesBilgisi:
    """Uzantıya değil içeriğe bakar: ffmpeg'in tanıdığı ve ses içeren her dosya kabul edilir."""
    veri = json.loads(_calistir(
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "a:0",
        "-show_entries", "stream=codec_name,channels:format=format_name", "-of", "json", str(yol)))
    # Çalma listeleri sunucudaki başka dosyalara işaret edebilir; ses dosyası sayılmaz.
    bicim = veri.get("format", {}).get("format_name", "")
    if any(ad in bicim.split(",") for ad in ("hls", "concat", "dash", "applehttp")):
        raise SesHatasi("Çalma listeleri desteklenmiyor. Ses dosyasının kendisini yükleyin.")
    if not veri.get("streams"):
        raise SesHatasi("Bu dosyada ses bulunamadı.")
    akis = veri["streams"][0]
    return SesBilgisi(0.0, int(akis.get("channels", 1)), akis.get("codec_name", ""))


def _oku(wav: Path) -> np.ndarray:
    with wave.open(str(wav)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def _ayri_konusmacilar(sol: np.ndarray, sag: np.ndarray) -> bool:
    """Kanallarda farklı kişiler mi var, yoksa aynı ses mi iki kanala yazılmış?"""
    if min(sol.std(), sag.std()) < 0.002:  # kanallardan biri boş
        return False
    return abs(float(np.corrcoef(sol, sag)[0, 1])) < 0.3


def hazirla(kaynak: Path, klasor: Path) -> tuple[list[np.ndarray], bytes, SesBilgisi]:
    """Model için 16 kHz ses, tarayıcıda dinlemek için küçük bir MP3 üretir.

    Santral kaydında operatör ve arayan ayrı kanallardaysa iki ses, diğer durumlarda tek ses döner.
    """
    bilgi = incele(kaynak)
    wav, mp3 = klasor / "ses.wav", klasor / "dinle.mp3"
    _calistir("ffmpeg", "-y", "-v", "error", "-protocol_whitelist", "file", "-i", str(kaynak),
              "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav))
    bilgi.sure = max(0, wav.stat().st_size - 44) / 32000  # 16 kHz x 16 bit = 32.000 bayt/sn
    if bilgi.sure < 0.1:
        raise SesHatasi("Bu dosyada ses bulunamadı.")
    _calistir("ffmpeg", "-y", "-v", "error", "-i", str(wav), "-b:a", "40k", str(mp3))
    sesler = [_oku(wav)]
    if bilgi.kanal == 2:
        yollar = [klasor / "sol.wav", klasor / "sag.wav"]
        for i, yol in enumerate(yollar):
            _calistir("ffmpeg", "-y", "-v", "error", "-protocol_whitelist", "file", "-i", str(kaynak),
                      "-map", "0:a:0", "-af", f"pan=mono|c0=c{i}", "-ar", "16000",
                      "-c:a", "pcm_s16le", str(yol))
        kanallar = [_oku(yol) for yol in yollar]
        if _ayri_konusmacilar(*kanallar):
            sesler = kanallar
    return sesler, mp3.read_bytes(), bilgi


def _sozlere_bol(b, guven: float, kanal: int):
    """Karşı taraf konuşurken susulan yerlerden böler; yoksa konuşma sırası karışır."""
    grup = []
    for kelime in b.words:
        if grup and kelime.start - grup[-1].end > SOZ_ARASI:
            yield Bolum(grup[0].start, grup[-1].end, "".join(k.word for k in grup).strip(), guven, kanal)
            grup = []
        grup.append(kelime)
    if grup:
        yield Bolum(grup[0].start, grup[-1].end, "".join(k.word for k in grup).strip(), guven, kanal)


def cevir(model, ses: np.ndarray, kanal: int | None, dil: str | None, baglam: str, sessizlik_atla: bool, hassasiyet: int):
    """(algılanan dil, bölüm üreteci) döndürür. Bölümler hazır oldukça gelir."""
    # Ses dizi olarak verilir; faster-whisper'ın kendi okuyucusu yeni PyAV sürümlerinde hata veriyor.
    bolumler, bilgi = model.transcribe(
        ses,
        language=dil,
        beam_size=hassasiyet,
        initial_prompt=baglam.strip() or None,
        # Ayrı kanalda diğer kişi konuşurken uzun sessizlik olur; Whisper orada metin uydurabilir.
        vad_filter=sessizlik_atla or kanal is not None,
        word_timestamps=kanal is not None,
        # Önceki metne bağlanınca Whisper uzun kayıtlarda aynı cümleyi tekrarlayabiliyor.
        condition_on_previous_text=False,
    )

    def uret():
        for b in bolumler:
            if not b.text.strip():
                continue
            guven = min(1.0, math.exp(b.avg_logprob))
            if kanal is not None and b.words:
                yield from _sozlere_bol(b, guven, kanal)
            else:
                yield Bolum(b.start, b.end, b.text.strip(), guven, kanal)

    return bilgi.language, uret()


def saat(saniye: float) -> str:
    s = int(saniye)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def duz_metin(bolumler: list[Bolum], adlar: dict[int, str]) -> str:
    """Konuşmacılar belliyse her sözü yeni satıra, değilse uzun aralarda yeni paragrafa yazar."""
    if adlar:
        satirlar, son = [], None
        for b in bolumler:
            if b.kanal == son:
                satirlar[-1] += " " + b.metin
            else:
                satirlar.append(f"{adlar[b.kanal]}: {b.metin}")
            son = b.kanal
        return "\n\n".join(satirlar)
    parcalar = []
    for i, b in enumerate(bolumler):
        if i:
            parcalar.append("\n\n" if b.baslangic - bolumler[i - 1].bitis > 1.5 else " ")
        parcalar.append(b.metin)
    return "".join(parcalar)


def srt(bolumler: list[Bolum], adlar: dict[int, str]) -> str:
    def damga(t: float) -> str:
        ms = round(t * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    return "\n".join(f"{i}\n{damga(b.baslangic)} --> {damga(b.bitis)}\n"
                     f"{adlar[b.kanal] + ': ' if adlar else ''}{b.metin}\n"
                     for i, b in enumerate(bolumler, 1))


def excel_csv(bolumler: list[Bolum], adlar: dict[int, str]) -> bytes:
    """Türkçe Excel'de çift tıklayınca doğru açılan CSV (noktalı virgül, UTF-8 BOM)."""
    cikti = io.StringIO()
    yazici = csv.writer(cikti, delimiter=";")
    yazici.writerow(["Başlangıç", "Bitiş", "Konuşan", "Metin", "Kontrol"])
    for b in bolumler:
        metin = "'" + b.metin if b.metin[0] in "=+-@" else b.metin  # Excel formül sanmasın
        yazici.writerow([saat(b.baslangic), saat(b.bitis), adlar.get(b.kanal, ""), metin,
                         "Kontrol edin" if b.supheli else ""])
    return cikti.getvalue().encode("utf-8-sig")
