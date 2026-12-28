import re

HARDWARE = "Donanım Şefliği"
IT_OPERATIONS = "Bilgi İşlem Şefliği"
INFORMATION_SYSTEMS = "Bilgi Sistemleri Şefliği"
UNITS = [HARDWARE, IT_OPERATIONS, INFORMATION_SYSTEMS]

# konu: (birim, regex) - birimi None olanlar elle atanır
TOPICS: dict[str, tuple[str | None, str]] = {
    "Bariyer": (HARDWARE, r"bariyer|kollu geçiş|turnike"),
    "Kamera": (HARDWARE, r"kamera"),
    "Ödeme cihazı": (
        HARDWARE,
        r"pos cihaz|kiosk|ödeme cihaz|ödeme makine|otomat|bilet makine|fiş yazıcı",
    ),
    "Bilgisayar ve çevre birimi": (
        HARDWARE, r"bilgisayar|yazıcı|klavye|el terminal|monitör|telsiz",
    ),
    "Ağ ve internet": (
        IT_OPERATIONS, r"internet(?! site)|ağ bağlantı|vpn|wi-?fi|kablosuz|modem",
    ),
    "Sunucu ve altyapı": (IT_OPERATIONS, r"sunucu|server|yedekleme|veri merkezi|altyapı"),
    "Yapay zekâ altyapısı": (IT_OPERATIONS, r"yapay zeka"),
    "Hesap ve erişim": (
        IT_OPERATIONS, r"şifre|parola|oturum aç|kullanıcı hesab|e-?posta|yetki",
    ),
    "Ödeme sistemi": (
        INFORMATION_SYSTEMS,
        r"ödeme(?! cihaz| makine)|ödedi|tahsilat|provizyon|karttan",
    ),
    "Abonelik": (INFORMATION_SYSTEMS, r"abone"),
    "Mobil uygulama ve web": (INFORMATION_SYSTEMS, r"uygulama|web site|internet site"),
    "Plaka okuma": (
        INFORMATION_SYSTEMS,
        r"plakam[ıi]? (?:oku|tan|yanlış)|plakayı (?:oku|tan|yanlış)|plaka (?:oku|tanı)",
    ),
    "Yazılım ve entegrasyon": (
        INFORMATION_SYSTEMS, r"yazılım|entegrasyon|program|servis bağlantı|rapor ekran",
    ),
    "İndirimli ve ücretsiz statü": (
        INFORMATION_SYSTEMS, r"indirim|ücretsiz (?:yararlan|statü|park|geçiş|otopark)",
    ),
    "Ücret itirazı": (None, r"fazla ücret|fazla para|yanlış ücret|ücret itiraz|iade"),
    "Personel": (None, r"personel|görevli|kaba davran"),
    "Araç hasarı": (None, r"çizil|çarp|hasar|göçük"),
}
OTHER_TOPIC = "Diğer"
NOT_FAULTS = {"İndirimli ve ücretsiz statü"}

PROBLEM = (
    r"açılm[aıiu]|çalışm[aıiu]|bozu[kl]|arıza|hata|alınamad|alınmad|görünm[eiüu]|"
    r"okum[aıu]|okuyam|okunm|tanım[aıi]|gelm[ei]|gitm[ei]|yapam|yapılam|giremi|girilem|"
    r"bağlanm|bağlanam|kopuyor|koptu|kesil|kesik|dondu|donuyor|kapan|çekm[ei]|yanlış|"
    r"iki kez|iki kere|yüklenm|yazdırm|basm[ıi]yor|çökt|çöküyor|sorun|kaba|çizil|çarp|"
    r"hasar|fazla|ücret alındı|ücret isten|ödeme isten|yararlanam"
)
URGENT = (
    r"çıkam[ıi]yor|çıkamad|mahsur|arkamda|kuyruk|acil|kaza|yaralı|yangın|"
    r"tüm(?:ü)? .*çalışm|kimse gir"
)
RECURRING = (
    r"(?:ikinci|üçüncü|dördüncü|kaçıncı) (?:kez|kere|defa)|yine|sürekli|her seferinde|"
    r"daha önce de|hep aynı"
)
REQUEST = r"istiyorum|istiyoruz|talep|rica|gerekiyor|ihtiyac|tanımlan"
COMPLAINT = r"şikayet"

PLATE = re.compile(r"\b(0[1-9]|[1-7]\d|8[01])[\s.\-]*([A-PR-VYZ]{1,3})[\s.\-]*(\d{2,5})\b")

_PROPER_NAME = r"((?:[A-ZÇĞİÖŞÜ]\w+\s)*[A-ZÇĞİÖŞÜ]\w+)"
CAR_PARK = (
    re.compile(_PROPER_NAME + r"['’](?:deki|daki|teki|taki|de|da|te|ta)\s+(?:\w+\s)?otopar"),
    re.compile(_PROPER_NAME + r"\s[Oo]topark(?:ı|ın)"),
)
