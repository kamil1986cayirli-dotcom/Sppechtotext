# Ses Çözümleme

Çağrı kayıtlarını metne çevirir, konusunu belirler ve ilgili şeflik için destek kaydı hazırlar.
Konuşma tanıma faster-whisper ile yerelde çalışır.

## Kurulum

Gereksinimler: Python 3.10+, ffmpeg

| | Kurulum | Çalıştırma |
|---|---|---|
| macOS / Linux | `./setup.sh` | `./run.sh` |
| Windows | `setup.bat` | `run.bat` |

Uygulama http://localhost:8501 adresinde açılır. Model ilk çözümlemede indirilir
(`large-v3-turbo`, yaklaşık 1,6 GB); sonrasında internet gerekmez.

## Yapı

```
app.py                  Streamlit arayüzü
core/audio.py           Dosya okuma, kanal ayrımı
core/transcription.py   Konuşma tanıma
core/rules.py           Konu ve birim kuralları
core/models.py          Oturum tipleri
core/ticketing.py       Destek kaydı üretimi
core/export.py          TXT, CSV, SRT çıktıları
```

## Yönlendirme

Konular ve sorumlu birimler `core/rules.py` içindeki `TOPICS` sözlüğünde tanımlıdır.
Birimi `None` olan konular otomatik açılmaz, ekranda elle yönlendirilir.

## Test

```
pip install -r requirements-dev.txt
pytest
```

## Bilinen sınırlar

- Operatör ve arayan ayrımı yalnızca tarafların ayrı kanala kaydedildiği stereo dosyalarda çalışır.
- Destek kayıtları oturumda tutulur; talep sistemi entegrasyonu yoktur.
- Giriş kontrolü yoktur. Gerçek kayıtlar yalnızca kurum ağı içinde işlenmelidir.
