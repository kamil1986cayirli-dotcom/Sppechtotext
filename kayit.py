"""Çağrı metninden destek kaydı üretir: konu, birim, öncelik ve kayıt içeriği.

Yapay zekâ servisi kullanmaz. Kuralları değiştirmek için KONULAR listesini düzenlemek yeterlidir.
"""
import csv
import io
import re
from dataclasses import dataclass, field

DONANIM = "Donanım Şefliği"
BILGI_ISLEM = "Bilgi İşlem Şefliği"
BILGI_SISTEMLERI = "Bilgi Sistemleri Şefliği"
BIRIMLER = [DONANIM, BILGI_ISLEM, BILGI_SISTEMLERI]

# Konu: (sorumlu birim, konuyu ele veren kelime kökleri). Birimi None olanlar elle yönlendirilir.
KONULAR = {
    "Bariyer": (DONANIM, r"bariyer|kollu geçiş|turnike"),
    "Kamera": (DONANIM, r"kamera"),
    "Ödeme cihazı": (DONANIM, r"pos cihaz|kiosk|ödeme cihaz|ödeme makine|otomat|bilet makine|fiş yazıcı"),
    "Bilgisayar ve çevre birimi": (DONANIM, r"bilgisayar|yazıcı|klavye|el terminal|monitör|telsiz"),
    "Ağ ve internet": (BILGI_ISLEM, r"internet|ağ bağlantı|vpn|wi-?fi|kablosuz|modem"),
    "Sunucu ve altyapı": (BILGI_ISLEM, r"sunucu|server|yedekleme|veri merkezi|altyapı"),
    "Yapay zekâ altyapısı": (BILGI_ISLEM, r"yapay zeka"),
    "Hesap ve erişim": (BILGI_ISLEM, r"şifre|parola|oturum aç|kullanıcı hesab|e-?posta|yetki"),
    "Ödeme sistemi": (BILGI_SISTEMLERI, r"ödeme|ödedi|tahsilat|provizyon|karttan"),
    "Abonelik": (BILGI_SISTEMLERI, r"abone"),
    "Mobil uygulama ve web": (BILGI_SISTEMLERI, r"uygulama|web site|internet site"),
    "Plaka okuma": (BILGI_SISTEMLERI, r"plakam[ıi]? (?:oku|tan|yanlış)|plakayı (?:oku|tan|yanlış)|plaka (?:oku|tanı)"),
    "Yazılım ve entegrasyon": (BILGI_SISTEMLERI, r"yazılım|entegrasyon|program|servis bağlantı|rapor ekran"),
    "Ücret itirazı": (None, r"fazla ücret|fazla para|yanlış ücret|ücret itiraz|iade"),
    "Personel": (None, r"personel|görevli|kaba davran"),
    "Araç hasarı": (None, r"çizil|çarp|hasar|göçük"),
}
TURLER = ["Arıza", "Şikâyet", "Arıza ve şikâyet", "Talep", "Bilgi"]
ONCELIKLER = ["Yüksek", "Normal"]

SORUN = (r"açılm[aıiu]|çalışm[aıiu]|bozu[kl]|arıza|hata|alınamad|alınmad|görünm[eiüu]|okum[aıu]|okuyam|okunm|"
         r"tanım[aıi]|gelm[ei]|gitm[ei]|yapam|yapılam|giremi|girilem|bağlanm|bağlanam|kopuyor|koptu|kesil|kesik|"
         r"dondu|donuyor|kapan|çekm[ei]|yanlış|iki kez|iki kere|yüklenm|yazdırm|basm[ıi]yor|çökt|çöküyor|sorun|kaba|"
         r"çizil|çarp|hasar|fazla")
ACIL = r"çıkam[ıi]yor|çıkamad|mahsur|arkamda|kuyruk|acil|kaza|yaralı|yangın|tüm(?:ü)? .*çalışm|kimse gir"
TEKRAR = r"(?:ikinci|üçüncü|dördüncü|kaçıncı) (?:kez|kere|defa)|yine|sürekli|her seferinde|daha önce de|hep aynı"
TALEP = r"istiyorum|istiyoruz|talep|rica|gerekiyor|ihtiyac|tanımlan"
YAPILAN = r"(?:acağ|eceğ|acak|ecek|[ıiuü]yorum|[ıiuü]yoruz|[dt][ıiuü]m|[dt][ıiuü]k)\w*[.!]?$"
YAPILAN_DEGIL = r"^(?:anlıyorum|teşekkür|rica|geçmiş)"

PLAKA = re.compile(r"\b(0[1-9]|[1-7]\d|8[01])[\s.\-]*([A-PR-VYZ]{1,3})[\s.\-]*(\d{2,5})\b")
_AD = r"((?:[A-ZÇĞİÖŞÜ][\wçğıöşü]+\s)*[A-ZÇĞİÖŞÜ][\wçğıöşü]+)"
OTOPARK = [re.compile(_AD + r"['’](?:deki|daki|teki|taki|de|da|te|ta)\s+(?:\w+\s)?otopar", re.U),
           re.compile(_AD + r"\s(?:Katlı\s|Açık\s|Kapalı\s)?[Oo]topark(?:ı|ın)", re.U)]


@dataclass
class Kayit:
    no: str = ""  # boşsa henüz açılmadı
    birim: str = ""
    tur: str = "Bilgi"
    konu: str = "Diğer"
    diger_konular: list[str] = field(default_factory=list)
    oncelik: str = "Normal"
    otopark: str = ""
    plaka: str = ""
    baslik: str = ""
    aciklama: str = ""
    gerekce: str = ""

    @property
    def otomatik_acilabilir(self) -> bool:
        return bool(self.birim) and self.tur != "Bilgi"


def kucult(metin: str) -> str:
    """Türkçe küçük harf; Whisper'ın değişken yazdığı şapkalı harfleri de eşitler."""
    metin = metin.replace("İ", "i").replace("I", "ı").lower()
    return metin.translate(str.maketrans("âîû", "aiu"))


def _var(kalip: str, metin: str) -> bool:
    return re.search(rf"(?<!\w)(?:{kalip})", metin) is not None


def _cumleler(satirlar):
    for konusan, metin in satirlar:
        for cumle in re.split(r"(?<=[.!?])\s+", metin.strip()):
            if cumle:
                yield konusan, cumle


def olustur(satirlar: list[tuple[str, str]]) -> Kayit:
    """satirlar: (konuşan, metin) listesi. Konuşan bilinmiyorsa boş metin verilir."""
    # Kısa bölümler cümleyi yarıda kesebilir; aynı kişinin art arda sözleri birleştirilir.
    birlesik: list[list[str]] = []
    for konusan, metin in satirlar:
        if birlesik and birlesik[-1][0] == konusan:
            birlesik[-1][1] += " " + metin
        else:
            birlesik.append([konusan, metin])
    cumleler = list(_cumleler(birlesik))
    # Sorunu arayan anlatır. Operatörün sözleri konuyu ve türü belirlemez.
    arayan = [c for k, c in cumleler if k != "Operatör"]
    arayan_metni = kucult(" ".join(arayan))
    tum_metin = " ".join(c for _, c in cumleler)

    puanlar: dict[str, int] = {}
    ilgili: list[str] = []
    sorun_var = False
    for cumle in arayan:
        k = kucult(cumle)
        sorunlu = _var(SORUN, k)
        bulunan = [ad for ad, (_, kalip) in KONULAR.items() if _var(kalip, k)]
        if "Ödeme cihazı" in bulunan and "Ödeme sistemi" in bulunan:
            bulunan.remove("Ödeme sistemi")
        if "Mobil uygulama ve web" in bulunan and "Ağ ve internet" in bulunan and _var("internet site", k):
            bulunan.remove("Ağ ve internet")
        for ad in bulunan:
            puanlar[ad] = max(puanlar.get(ad, 0), 2 if sorunlu else 1)
            sorun_var |= sorunlu
        if bulunan or sorunlu or _var(ACIL, k) or _var(TEKRAR, k):
            ilgili.append(cumle)

    kayit = Kayit()
    # Sorun bildirilen konu öne geçer, eşitlikte arayanın ilk söylediği seçilir.
    sirali = sorted(puanlar, key=lambda ad: -puanlar[ad])
    if sirali:
        kayit.konu, kayit.diger_konular = sirali[0], [a for a in sirali[1:] if puanlar[a] == 2]
        kayit.birim = KONULAR[kayit.konu][0] or ""

    sikayet = _var("şikayet", arayan_metni)
    kayit.tur = ("Arıza ve şikâyet" if sorun_var and sikayet else "Şikâyet" if sikayet else
                 "Arıza" if sorun_var else "Talep" if _var(TALEP, arayan_metni) else "Bilgi")
    if sirali and not kayit.birim and sorun_var:
        kayit.tur = "Şikâyet"  # personel, ücret ve hasar konuları teknik arıza değildir
    kayit.oncelik = "Yüksek" if _var(ACIL, arayan_metni) else "Normal"

    if p := PLAKA.search(tum_metin):
        kayit.plaka = " ".join(p.groups())
    for kalip in OTOPARK:
        if o := kalip.search(tum_metin):
            kayit.otopark = o.group(1)
            break

    tekrar = _var(TEKRAR, arayan_metni)
    kayit.baslik = " - ".join(x for x in (kayit.otopark, f"{kayit.konu}: {kayit.tur.lower()}") if x)
    yapilan = [c for k, c in cumleler if k == "Operatör" and "?" not in c
               and re.search(YAPILAN, kucult(c)) and not re.search(YAPILAN_DEGIL, kucult(c))]
    bolumler = ["Bildirilen sorun:\n" + "\n".join(f"- {c}" for c in ilgili or arayan[:3])]
    if yapilan:
        bolumler.append("Operatörün yaptığı ve söz verdiği:\n" + "\n".join(f"- {c}" for c in yapilan))
    if tekrar:
        bolumler.append("Tekrar eden sorun: Evet")
    if kayit.diger_konular:
        bolumler.append("İlgili diğer konular: " + ", ".join(
            f"{a} ({KONULAR[a][0] or 'birim belirlenmeli'})" for a in kayit.diger_konular))
    kayit.aciklama = "\n\n".join(bolumler)

    if not sirali:
        kayit.gerekce = "Metinde bilinen bir konu bulunamadı."
    elif not kayit.birim:
        kayit.gerekce = f"“{kayit.konu}” konusu üç şeflikten birine tanımlı değil."
    elif kayit.tur == "Bilgi":
        kayit.gerekce = "Arıza, şikâyet veya talep ifadesi bulunamadı."
    return kayit


def kayitlar_csv(kayitlar: list[tuple[str, Kayit]]) -> bytes:
    """(dosya adı, kayıt) listesini Türkçe Excel'de doğru açılan CSV'ye yazar."""
    cikti = io.StringIO()
    yazici = csv.writer(cikti, delimiter=";")
    yazici.writerow(["Kayıt no", "Birim", "Öncelik", "Tür", "Konu", "Otopark", "Plaka",
                     "Başlık", "Açıklama", "Ses dosyası"])
    for dosya, k in kayitlar:
        satir = [k.no, k.birim, k.oncelik, k.tur, k.konu, k.otopark, k.plaka, k.baslik, k.aciklama, dosya]
        yazici.writerow(["'" + h if h[:1] in tuple("=+-@") else h for h in satir])
    return cikti.getvalue().encode("utf-8-sig")
