import re
import tempfile
import time
from pathlib import Path

import streamlit as st
from faster_whisper import WhisperModel

import kayit as destek
import ses_motoru as motor

KALITE = {
    "Hızlı": ("base", "Kısa ve temiz kayıtlar için. Hata payı en yüksek seçenek."),
    "Dengeli": ("small", "Çoğu kayıt için uygun."),
    "En doğru": ("large-v3-turbo", "Önerilen. İlk kullanımda yaklaşık 1,6 GB model indirir."),
}
OZEL_KELIMELER = "otopark, bariyer, plaka, abonelik, ödeme, arıza, şikâyet kaydı"
DILLER = {"Türkçe": "tr", "İngilizce": "en", "Almanca": "de", "Arapça": "ar", "Otomatik algıla": None}

st.set_page_config(page_title="Ses Çözümleme", page_icon=":material/graphic_eq:", layout="wide")
st.html("""<style>
.block-container {max-width: 1080px; padding-top: 3rem;}
h1 {letter-spacing: -.02em; padding-bottom: 0 !important;}
/* Streamlit'in yükleme kutusundaki İngilizce yazıları Türkçeleştirir */
[data-testid="stFileUploaderDropzone"] {padding: 1.75rem; border: 1.5px dashed #9DB4B2;}
[data-testid="stFileUploaderDropzoneInstructions"] > div > span,
[data-testid="stFileUploaderDropzoneInstructions"] small {font-size: 0 !important;}
[data-testid="stFileUploaderDropzoneInstructions"] > div > span::after {
  content: "Ses dosyalarını buraya sürükleyin"; font-size: 1rem;}
[data-testid="stFileUploaderDropzoneInstructions"] small::after {
  content: "Dosya başına en fazla 500 MB"; font-size: .875rem;}
[data-testid="stFileUploaderDropzone"] > button {font-size: 0 !important;}
[data-testid="stFileUploaderDropzone"] > button::after {content: "Dosya seç"; font-size: 1rem;}
</style>""")


@st.cache_resource(max_entries=1, show_spinner=False)  # bellekte tek model tutulur
def model_yukle(ad: str, hesap: str):
    return WhisperModel(ad, device="cpu", compute_type=hesap)


with st.sidebar:
    st.subheader("Ayarlar")
    kalite = st.radio("Kalite", list(KALITE), index=2)
    st.caption(KALITE[kalite][1])
    dil = DILLER[st.selectbox("Kayıttaki dil", list(DILLER))]
    baglam = st.text_area(
        "Özel kelimeler (isteğe bağlı)", OZEL_KELIMELER, height=100,
        placeholder="Örn. bariyer, abonelik, Yamanevler")
    st.caption("Kayıtta geçebilecek yer, kişi ve iş kelimelerini virgülle ekleyin. "
               "Uygulama bunları daha doğru yazar.")
    with st.expander("Gelişmiş"):
        sessizlik = st.toggle("Sessiz bölümleri atla", True,
                              help="Metnin başında veya sonunda eksik varsa kapatıp yeniden deneyin.")
        hassasiyet = st.slider("Arama genişliği", 1, 10, 5,
                               help="Yükseldikçe doğruluk biraz artabilir, işlem yavaşlar.")
        hesap = st.selectbox("Hesaplama türü", ["int8", "float32"],
                             help="int8 daha hızlıdır ve daha az bellek kullanır.")
    otomatik = st.toggle("Destek kaydını otomatik aç", True,
                         help="Birimi belli olan arıza, şikâyet ve talepler için çözümleme biter bitmez kayıt açılır.")
ayarlar = (kalite, dil, baglam.strip(), sessizlik, hassasiyet, hesap)

st.title("Ses Çözümleme")
st.markdown("Çağrıları metne çevirin, destek kaydını ilgili şefliğe otomatik açın.")

sekme_dosya, sekme_mikrofon = st.tabs(["Dosya yükle", "Mikrofonla kaydet"])
with sekme_dosya:
    yuklenen = st.file_uploader("Ses dosyaları", accept_multiple_files=True, label_visibility="collapsed")
    st.caption("MP3, WAV, M4A, OGG, OPUS, AMR, WMA, FLAC, AAC, 3GP ve diğer yaygın ses biçimleri; "
               "MP4 gibi videoların sesi. Birden fazla dosya seçebilirsiniz.")
with sekme_mikrofon:
    kayit = st.audio_input("Kaydı başlatmak için mikrofona basın")

dosyalar = [(d.file_id, d.name, d) for d in yuklenen]
if kayit:
    dosyalar.append((kayit.file_id, "Mikrofon kaydı.wav", kayit))

sonuclar = st.session_state.setdefault("sonuclar", {})
for eski in set(sonuclar) - {kimlik for kimlik, _, _ in dosyalar}:
    del sonuclar[eski]  # listeden kaldırılan dosyanın metni de silinir

if not dosyalar:
    st.info("Kayıtlar uygulamanın çalıştığı sunucuda çözümlenir, harici bir yapay zekâ servisine "
            "gönderilmez.", icon=":material/lock:")
    st.stop()


def konusmaci_adlari(bolumler, degistir: bool) -> dict[int, str]:
    """İlk konuşan operatör sayılır. Konuşmacılar ayrı kanalda değilse boş döner."""
    if not bolumler or bolumler[0].kanal is None:
        return {}
    ilk = bolumler[0].kanal
    operator = 1 - ilk if degistir else ilk
    return {operator: "Operatör", 1 - operator: "Arayan"}


def kayit_ac(k: destek.Kayit):
    sira = st.session_state.get("kayit_sirasi", 0) + 1
    st.session_state["kayit_sirasi"] = sira
    k.no = f"K-{sira:03d}"


def kayit_hazirla(bolumler, adlar) -> destek.Kayit:
    return destek.olustur([(adlar.get(b.kanal, ""), b.metin) for b in bolumler])


def dosyayi_isle(model, ad: str, dosya, durum) -> dict:
    basla = time.monotonic()
    with tempfile.TemporaryDirectory() as gecici:
        uzanti = Path(ad).suffix.lower()
        kaynak = Path(gecici) / f"kaynak{uzanti if re.fullmatch(r'[.][a-z0-9]{1,8}', uzanti) else ''}"
        kaynak.write_bytes(dosya.getbuffer())
        durum.progress(0.0, text=f"{ad}: ses hazırlanıyor")
        sesler, mp3, bilgi = motor.hazirla(kaynak, Path(gecici))
        durum.progress(0.0, text=f"{ad}: çözümleniyor")
        bolumler, algilanan = [], None
        for i, ses in enumerate(sesler):
            kanal = i if len(sesler) > 1 else None
            bulunan, uretec = motor.cevir(model, ses, kanal, dil, baglam, sessizlik, hassasiyet)
            algilanan = algilanan or bulunan
            for b in uretec:
                bolumler.append(b)
                oran = min(1.0, (i + b.bitis / bilgi.sure) / len(sesler))
                durum.progress(oran, text=f"{ad}: %{oran * 100:.0f} çözümlendi")
        bolumler.sort(key=lambda b: b.baslangic)
    return {"bolumler": bolumler, "mp3": mp3, "bilgi": bilgi, "dil": algilanan,
            "gecen": time.monotonic() - basla, "ayarlar": ayarlar}


bekleyen = [d for d in dosyalar if sonuclar.get(d[0], {}).get("ayarlar") != ayarlar]
yeniden = any(d[0] in sonuclar for d in bekleyen)
etiket = ("Tümü hazır" if not bekleyen else
          "Yeni ayarlarla çözümle" if yeniden else
          "Metne çevir" if len(bekleyen) == 1 else f"{len(bekleyen)} dosyayı metne çevir")
if st.button(etiket, type="primary", disabled=not bekleyen):
    model = None
    with st.spinner("Model hazırlanıyor. İlk kullanımda indirildiği için birkaç dakika sürebilir."):
        try:
            model = model_yukle(KALITE[kalite][0], hesap)
        except Exception as hata:  # ağ, disk veya bellek kaynaklı olabilir
            print(f"Model yüklenemedi: {hata!r}")
            st.error("Model yüklenemedi. İnternet bağlantısını kontrol edin veya daha hafif bir kalite seçin.")
    if model:
        for kimlik, ad, dosya in bekleyen:
            durum = st.progress(0.0)
            try:
                eski_no = sonuclar.get(kimlik, {}).get("kayit", destek.Kayit()).no
                sonuc = dosyayi_isle(model, ad, dosya, durum)
                k = kayit_hazirla(sonuc["bolumler"], konusmaci_adlari(sonuc["bolumler"], False))
                if eski_no:
                    k.no = eski_no  # yeniden çözümlenen dosya ikinci bir kayıt açmasın
                elif otomatik and k.otomatik_acilabilir:
                    kayit_ac(k)
                sonuc["kayit"], sonuc["kayit_yonu"] = k, False
                sonuclar[kimlik] = sonuc
                st.session_state.pop(f"degistir-{kimlik}", None)
            except motor.SesHatasi as hata:
                sonuclar[kimlik] = {"hata": str(hata), "ayarlar": ayarlar}
            except Exception as hata:  # bir dosyadaki sorun diğerlerini durdurmasın
                print(f"Çözümleme hatası: {hata!r}")
                sonuclar[kimlik] = {"hata": "Çözümleme tamamlanamadı. Daha hafif bir kaliteyle yeniden deneyin.",
                                    "ayarlar": None}
            durum.empty()
        st.rerun()

for kimlik, ad, _ in dosyalar:
    if "hata" in sonuclar.get(kimlik, {}):
        st.error(f"**{ad}**: {sonuclar[kimlik]['hata']}")

hazir = {k: ad for k, ad, _ in dosyalar if "bolumler" in sonuclar.get(k, {})}
if not hazir:
    st.stop()

st.divider()
secili = next(iter(hazir))
if len(hazir) > 1:
    secili = st.selectbox("Gösterilen kayıt", list(hazir), format_func=hazir.get)
s, ad = sonuclar[secili], hazir[secili]
bolumler, kok = s["bolumler"], Path(ad).stem

st.subheader(ad)
if not bolumler:
    st.audio(s["mp3"], format="audio/mpeg")
    st.warning("Bu kayıtta konuşma bulunamadı. Ses çok kısıksa Gelişmiş ayarlardan "
               "“Sessiz bölümleri atla” seçeneğini kapatıp yeniden deneyin.")
    st.stop()

supheli = sum(b.supheli for b in bolumler)
ozet = [f"Süre {motor.saat(s['bilgi'].sure)}", f"{sum(len(b.metin.split()) for b in bolumler)} kelime",
        f"{motor.saat(max(1, s['gecen']))} içinde çözümlendi"]
if dil is None:
    ozet.append(f"Algılanan dil: {s['dil']}")
st.caption(" · ".join(ozet))

oynatici = st.empty()
degistir = False
if bolumler[0].kanal is not None:
    degistir = st.toggle("Operatör ve arayanı yer değiştir", key=f"degistir-{secili}",
                         help="Çağrıda ilk konuşan operatör sayılır. Yanlışsa açın. "
                              "Metindeki elle düzeltmeleriniz sıfırlanır.")
adlar = konusmaci_adlari(bolumler, degistir)
if s["kayit_yonu"] != degistir:  # konuşmacılar değişince sorunu anlatan kişi de değişir
    no = s["kayit"].no
    s["kayit"], s["kayit_yonu"] = kayit_hazirla(bolumler, adlar), degistir
    s["kayit"].no = no
sekme_kayit, sekme_metin, sekme_zaman = st.tabs(
    ["Destek kaydı", "Metin", f"Bölümler ({supheli} kontrol edilecek)" if supheli else "Bölümler"])
surum = f"{secili}-{hash(s['ayarlar'])}-{degistir}"

with sekme_kayit:
    k = s["kayit"]
    if k.no:
        st.success(f"**{k.no}** açıldı: {k.birim}", icon=":material/check_circle:")
    else:
        st.warning(f"Kayıt açılmadı. {k.gerekce or 'Otomatik açma kapalı.'} "
                   "Gerekiyorsa birimi seçip kaydı açın.", icon=":material/pending:")

    def alan(yer, tur, etiket: str, ozellik: str, **ek):
        """Kutudaki düzeltmeyi kayda yazar; başka dosyaya geçince düzeltme kaybolmaz."""
        anahtar = f"{ozellik}-{surum}"
        if anahtar not in st.session_state:
            st.session_state[anahtar] = getattr(k, ozellik) or (None if "options" in ek else "")
        setattr(k, ozellik, getattr(yer, tur)(etiket, key=anahtar, **ek) or "")

    alan(st, "text_input", "Başlık", "baslik")
    a, b, c = st.columns(3)
    alan(a, "selectbox", "Birim", "birim", options=destek.BIRIMLER, placeholder="Birim seçin")
    alan(b, "selectbox", "Konu", "konu", options=[*destek.KONULAR, "Diğer"])
    alan(c, "selectbox", "Tür", "tur", options=destek.TURLER)
    alan(a, "selectbox", "Öncelik", "oncelik", options=destek.ONCELIKLER)
    alan(b, "text_input", "Otopark", "otopark")
    alan(c, "text_input", "Plaka", "plaka")
    alan(st, "text_area", "Kayıt içeriği", "aciklama", height=340)
    if not k.no and st.button("Kaydı aç", type="primary", disabled=not k.birim):
        kayit_ac(k)
        st.rerun()

with sekme_metin:
    metin = st.text_area("Metin", motor.duz_metin(bolumler, adlar), height=360, key=f"metin-{surum}",
                         label_visibility="collapsed")
    st.caption("Metni burada düzeltebilirsiniz. Düzeltmeler TXT dosyasına yansır.")
    st.download_button("Metni indir (TXT)", metin.encode("utf-8-sig"), f"{kok}.txt", "text/plain",
                       icon=":material/download:")

with sekme_zaman:
    st.caption("Bir satırın solundaki kutuyu işaretleyin, kayıt o andan çalsın. "
               "“Kontrol edin” yazan bölümlerde model kendinden daha az emin.")
    konusan = {"Konuşan": [adlar[b.kanal] for b in bolumler]} if adlar else {}
    tablo = st.dataframe(
        {"Zaman": [motor.saat(b.baslangic) for b in bolumler], **konusan,
         "Metin": [b.metin for b in bolumler],
         "Durum": ["Kontrol edin" if b.supheli else "" for b in bolumler]},
        column_config={"Zaman": st.column_config.TextColumn(width="small"),
                       "Konuşan": st.column_config.TextColumn(width="small"),
                       "Metin": st.column_config.TextColumn(width="large"),
                       "Durum": st.column_config.TextColumn(width="small")},
        hide_index=True, use_container_width=True,
        on_select="rerun", selection_mode="single-row", key=f"tablo-{surum}")
    sol, sag, _ = st.columns([1, 1, 2])
    sol.download_button("Excel (CSV)", motor.excel_csv(bolumler, adlar), f"{kok}.csv", "text/csv",
                        icon=":material/download:", use_container_width=True)
    sag.download_button("Altyazı (SRT)", motor.srt(bolumler, adlar), f"{kok}.srt", "text/plain",
                        icon=":material/download:", use_container_width=True)

satir = tablo.selection.rows
oynatici.audio(s["mp3"], format="audio/mpeg",
               start_time=int(bolumler[satir[0]].baslangic) if satir else 0, autoplay=bool(satir))

acilan = [(ad, sonuclar[kimlik]["kayit"]) for kimlik, ad in hazir.items() if sonuclar[kimlik]["kayit"].no]
if acilan:
    acilan.sort(key=lambda x: x[1].no)
    st.divider()
    st.subheader(f"Açılan kayıtlar ({len(acilan)})")
    st.dataframe(
        {"No": [k.no for _, k in acilan], "Birim": [k.birim for _, k in acilan],
         "Öncelik": [k.oncelik for _, k in acilan], "Başlık": [k.baslik for _, k in acilan],
         "Plaka": [k.plaka for _, k in acilan]},
        hide_index=True, use_container_width=True)
    st.download_button("Kayıtları indir (Excel, CSV)", destek.kayitlar_csv(acilan), "destek_kayitlari.csv",
                       "text/csv", icon=":material/download:")
    st.caption("Kayıtlar şimdilik yalnızca bu ekranda tutulur, sayfa yenilenince silinir. "
               "Kurumun talep sistemine henüz gönderilmiyor.")
