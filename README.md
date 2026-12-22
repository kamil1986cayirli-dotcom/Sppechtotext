# Ses Çözümleme

Ses kayıtlarını metne çeviren Streamlit uygulaması. Çevrimdışı Whisper (faster-whisper) kullanır; API anahtarı gerekmez.

## Özellikler

- ffmpeg'in tanıdığı tüm ses biçimleri ve videoların sesi, dosya başına 500 MB'a kadar
- Birden fazla dosya ve mikrofon kaydı
- Çift kanallı santral kayıtlarında operatör ve arayanı ayırma
- Bölüm bölüm dinleme, modelin emin olmadığı yerlerin işaretlenmesi
- Arıza, şikâyet ve talepler için destek kaydı oluşturma ve ilgili şefliğe yönlendirme
- TXT, Excel (CSV) ve altyazı (SRT) çıktısı

## Bilgisayarda çalıştırma

Python 3.10+ ve ffmpeg gerekir (Windows: `winget install ffmpeg`, Mac: `brew install ffmpeg`).

    pip install -r requirements.txt
    streamlit run app.py

Seçilen model ilk kullanımda bir kez indirilir, sonra internet gerekmez.

## Streamlit Cloud

New App → bu repo → `app.py`. Bellek yetmezse kaliteyi "Dengeli" yapın.
Uygulama buluttaysa kayıtlar da o sunucuya yüklenir. Kişisel veri içeren kayıtları kurum içi bir bilgisayarda çözümleyin.

## Dosyalar

- `app.py`: ekran
- `ses_motoru.py`: ses okuma, çözümleme, dışa aktarma
- `kayit.py`: konu, birim ve öncelik kuralları. Yeni konu eklemek için `KONULAR` listesini düzenleyin
- `.streamlit/config.toml`: renkler ve yükleme sınırı

Destek kayıtları şimdilik yalnızca ekranda tutulur; kurumun talep sistemine bağlantı henüz yok.
