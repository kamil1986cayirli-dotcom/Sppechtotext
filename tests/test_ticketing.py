import pytest

from core.rules import HARDWARE, INFORMATION_SYSTEMS, IT_OPERATIONS
from core.ticketing import build

GREETING = ("Operatör", "İyi günler, bariyer arıza hattı.")


@pytest.mark.parametrize(("sentence", "unit"), [
    ("Bariyer açılmıyor.", HARDWARE),
    ("Kioskta ödeme cihazı kartımı okumuyor.", HARDWARE),
    ("Kamera görüntüsü gelmiyor.", HARDWARE),
    ("Ofisteki yazıcı bozuldu.", HARDWARE),
    ("İnternet bağlantımız sürekli kopuyor.", IT_OPERATIONS),
    ("Sunucu odasındaki sunucu kapandı.", IT_OPERATIONS),
    ("Yapay zekâ modeli için yeni sunucu talep ediyoruz.", IT_OPERATIONS),
    ("Şifremi unuttum, oturum açamıyorum. Yardım istiyorum.", IT_OPERATIONS),
    ("Aboneliğim sistemde görünmüyor.", INFORMATION_SYSTEMS),
    ("Mobil uygulama açılmıyor.", INFORMATION_SYSTEMS),
    ("İnternet sitesi açılmıyor.", INFORMATION_SYSTEMS),
    ("Karttan iki kez ödeme alındı.", INFORMATION_SYSTEMS),
    ("Plakamı yanlış okumuş sistem.", INFORMATION_SYSTEMS),
    ("Muhasebe programı ile entegrasyon hata veriyor.", INFORMATION_SYSTEMS),
])
def test_routes_to_responsible_unit(sentence, unit):
    ticket = build([GREETING, ("Arayan", sentence)])
    assert ticket.unit == unit
    assert ticket.can_auto_open


@pytest.mark.parametrize("sentence", [
    "Benden fazla ücret alındı.",
    "Görevli bana kaba davrandı, şikayetçiyim.",
    "Arabam otoparkta çizilmiş.",
])
def test_non_technical_complaints_wait_for_manual_routing(sentence):
    ticket = build([GREETING, ("Arayan", sentence)])
    assert ticket.type == "Şikâyet"
    assert not ticket.can_auto_open
    assert ticket.hold_reason


@pytest.mark.parametrize("sentence", ["Otopark saat kaçta açılıyor?", "Abonelik ücreti ne kadar?"])
def test_information_calls_do_not_open_tickets(sentence):
    assert not build([GREETING, ("Arayan", sentence)]).can_auto_open


def test_extracts_details_from_dialogue():
    ticket = build([
        ("Operatör", "İyi günler, size nasıl yardımcı olabilirim?"),
        ("Arayan", "Yamanevler'deki otoparktan çıkamıyorum. Bariyer açılmıyor."),
        ("Operatör", "Plakanızı alabilir miyim?"),
        ("Arayan", "34-ABC-123. Ekranda ödeme alınamadı yazıyor. Bu ikinci kez oluyor."),
        ("Operatör", "Anlıyorum. Bariyeri uzaktan açıyorum."),
    ])
    assert (ticket.topic, ticket.unit, ticket.priority) == ("Bariyer", HARDWARE, "Yüksek")
    assert (ticket.car_park, ticket.plate) == ("Yamanevler", "34 ABC 123")
    assert ticket.related_topics == ["Ödeme sistemi"]
    assert ticket.note.startswith("Tekrar eden sorun")
