# Ses Çözümleme

Çağrı kayıtlarını metne çevirir, konusunu belirler ve ilgili şeflik için destek kaydı hazırlar.
Konuşma tanıma faster-whisper ile yerelde çalışır.

## Kurulum

Gereksinimler: Python 3.11+, ffmpeg

| | Kurulum | Çalıştırma |
|---|---|---|
| macOS / Linux | `./setup.sh` | `./run.sh` |
| Windows | `setup.bat` | `run.bat` |

Uygulama http://localhost:8501 adresinde açılır. Model ilk çözümlemede indirilir
(`large-v3-turbo`, yaklaşık 1,6 GB); sonrasında internet gerekmez.

## Yapı

```
app.py                  Giriş noktası ve menü
views/calls.py          Çağrı çözümleme ekranı
views/complaints.py     153 başvuruları ekranı (BOARD_PASSWORD tanımlıysa görünür)
api.py                  n8n için HTTP servisi
n8n/                    n8n akışı
core/audio.py           Dosya okuma, kanal ayrımı
core/transcription.py   Konuşma tanıma
core/rules.py           Konu ve birim kuralları
core/models.py          Oturum tipleri
core/ticketing.py       Destek kaydı üretimi
core/complaint.py       153 e-postasını ayrıştırma
core/jobs.py            İş kayıtları (SQLite)
core/reply.py           Cevap hazırlama
core/export.py          TXT, CSV, SRT çıktıları
```

## 153 başvuruları

```
153 e-postası → n8n → POST /complaints → iş açılır, şeflik belirlenir
iş çözülür → çözüm notundan cevap hazırlanır → personel onaylar
n8n (5 dk) → POST /replies/claim → e-posta gönderilir → POST /jobs/{id}/sent
```

1. `.env.example` dosyasını `.env` adıyla kopyalayın; `API_KEY`, `BOARD_PASSWORD` ve `ORGANIZATION` değerlerini doldurun.
2. Cevapların modelle yazılması için `LLM_*` değerlerini girin. Boş kalırsa sabit şablon kullanılır.
3. Uygulamanın yanında servisi başlatın: `./run-api.sh` veya `run-api.bat` (port 8600).
4. n8n'de `n8n/153_basvurulari.json` dosyasını içe aktarın:
   - İlk düğüme posta kutusunun IMAP, "Cevabı Gönder" düğümüne SMTP bilgisini tanımlayın.
   - HTTP düğümleri için *Header Auth* oluşturun: ad `X-API-Key`, değer `.env` içindeki `API_KEY`.
   - Gönderen adresini ve n8n başka bir sunucudaysa servis adresini değiştirin.

| Uç nokta | İşlev |
|---|---|
| `POST /complaints` | `sender`, `subject`, `body` alır, iş açar. Aynı başvuru numarası ikinci iş açmaz |
| `POST /jobs/{id}/resolve` | `resolution` ile işi çözer, cevabı hazırlar |
| `POST /replies/claim` | Onaylı cevapları gönderim için devralır |
| `POST /jobs/{id}/sent` | Cevabı gönderildi olarak işaretler |

`AUTO_APPROVE=true` onay adımını kaldırır. Şablondan üretilen cevaplar her durumda onay bekler.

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
- Çağrılardan açılan destek kayıtları oturumda tutulur; talep sistemi entegrasyonu yoktur.
- Çağrı ekranında giriş kontrolü yoktur. Gerçek kayıtlar yalnızca kurum ağı içinde işlenmelidir.
