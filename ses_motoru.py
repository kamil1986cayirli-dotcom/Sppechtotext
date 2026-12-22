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


def hazirla(kaynak: Path, klasor: Path) -> tuple[Path, bytes, SesBilgisi]:
    """Model için 16 kHz mono WAV, tarayıcıda dinlemek için küçük bir MP3 üretir."""
    bilgi = incele(kaynak)
    wav, mp3 = klasor / "ses.wav", klasor / "dinle.mp3"
    _calistir("ffmpeg", "-y", "-v", "error", "-protocol_whitelist", "file", "-i", str(kaynak),
              "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav))
    bilgi.sure = max(0, wav.stat().st_size - 44) / 32000  # 16 kHz x 16 bit = 32.000 bayt/sn
    if bilgi.sure < 0.1:
        raise SesHatasi("Bu dosyada ses bulunamadı.")
    _calistir("ffmpeg", "-y", "-v", "error", "-i", str(wav), "-b:a", "40k", str(mp3))
    return wav, mp3.read_bytes(), bilgi


def cevir(model, wav: Path, dil: str | None, baglam: str, sessizlik_atla: bool, hassasiyet: int):
    """(algılanan dil, bölüm üreteci) döndürür. Bölümler hazır oldukça gelir."""
    # Ses diziye burada çevrilir; faster-whisper'ın kendi okuyucusu yeni PyAV sürümlerinde hata veriyor.
    with wave.open(str(wav)) as w:
        ses = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    bolumler, bilgi = model.transcribe(
        ses,
        language=dil,
        beam_size=hassasiyet,
        initial_prompt=baglam.strip() or None,
        vad_filter=sessizlik_atla,
        # Önceki metne bağlanınca Whisper uzun kayıtlarda aynı cümleyi tekrarlayabiliyor.
        condition_on_previous_text=False,
    )

    def uret():
        for b in bolumler:
            if b.text.strip():
                yield Bolum(b.start, b.end, b.text.strip(), min(1.0, math.exp(b.avg_logprob)))

    return bilgi.language, uret()


def saat(saniye: float) -> str:
    s = int(saniye)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def duz_metin(bolumler: list[Bolum]) -> str:
    """Konuşmada 1,5 saniyeden uzun ara varsa yeni paragraf açar."""
    parcalar = []
    for i, b in enumerate(bolumler):
        if i:
            parcalar.append("\n\n" if b.baslangic - bolumler[i - 1].bitis > 1.5 else " ")
        parcalar.append(b.metin)
    return "".join(parcalar)


def srt(bolumler: list[Bolum]) -> str:
    def damga(t: float) -> str:
        ms = round(t * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    return "\n".join(f"{i}\n{damga(b.baslangic)} --> {damga(b.bitis)}\n{b.metin}\n"
                     for i, b in enumerate(bolumler, 1))


def excel_csv(bolumler: list[Bolum]) -> bytes:
    """Türkçe Excel'de çift tıklayınca doğru açılan CSV (noktalı virgül, UTF-8 BOM)."""
    cikti = io.StringIO()
    yazici = csv.writer(cikti, delimiter=";")
    yazici.writerow(["Başlangıç", "Bitiş", "Metin", "Kontrol"])
    for b in bolumler:
        metin = "'" + b.metin if b.metin[0] in "=+-@" else b.metin  # Excel formül sanmasın
        yazici.writerow([saat(b.baslangic), saat(b.bitis), metin, "Kontrol edin" if b.supheli else ""])
    return cikti.getvalue().encode("utf-8-sig")
