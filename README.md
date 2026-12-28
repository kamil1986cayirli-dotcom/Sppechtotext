# Ses Çözümleme

Çağrı kayıtlarını metne çevirip ilgili şeflik için destek kaydı hazırlar. 153 Çözüm Merkezi
e-postalarından iş açar, iş kapanınca cevabı hazırlar.

## Kurulum

Python 3.11+ ve ffmpeg gerekir.

    ./setup.sh
    ./run.sh

Windows'ta `setup.bat` ve `run.bat`. Uygulama http://localhost:8501 adresinde açılır. İlk
çözümlemede model iner (1,6 GB civarı).

Operatör/arayan ayrımı için kayıt stereo olmalı, taraflar ayrı kanalda kaydedilmeli.

`.env.example` dosyasını `.env` olarak kopyalayıp `BOARD_PASSWORD` tanımlayın. Boş bırakılırsa
uygulama deneme modunda açılır: giriş istemez, işler sadece o oturumda tutulur. Gerçek kayıtları
kurum ağı dışında çalıştırmayın.

## 153

E-posta metni ekrandan elle girilebilir ya da n8n ile otomatik alınır. n8n için `.env` içinde
`API_KEY`, `BOARD_PASSWORD` ve `ORGANIZATION` dolu olmalı. `LLM_*` boşsa cevaplar şablondan
üretilir. Ad, TCKN, doğum tarihi, iletişim ve güvenlik no alanları kaydedilmez.

Servis ayrıca başlatılır (port 8600):

    ./run-api.sh

n8n tarafı için `n8n/153_basvurulari.json` içe aktarılır. IMAP ve SMTP hesapları, HTTP
düğümlerine `X-API-Key` için Header Auth ve gönderen adresi tanımlanmalı. n8n başka
sunucudaysa servis adresini de değiştirin, servisi `--host 0.0.0.0` ile açın.

    POST /complaints          sender, subject, body
    POST /jobs/{id}/resolve   resolution
    POST /replies/claim       onaylı cevapları verir
    POST /jobs/{id}/sent

Cevaplar ekrandan onaylanınca gönderilir. `AUTO_APPROVE=true` onayı kaldırır, şablon cevaplar
yine onay bekler.

## Kurallar

Konu ve şeflik eşleşmeleri `core/rules.py` içinde, `TOPICS`.

## Test

    pip install -r requirements-dev.txt
    pytest
