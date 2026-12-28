import pytest
from fastapi.testclient import TestClient

import api
from core import complaint, config, export, reply, ticketing
from core.jobs import CALL, JobError, JobStore, Status
from core.rules import HARDWARE, INFORMATION_SYSTEMS

SENDER = "Çözüm Merkezi <cozummerkezi@ibb.gov.tr>"
SUBJECT = "1-10000000001 Nolu Çözüm Merkezi Başvurunuz Hakkında"
BODY = """BAŞVURU NO : 1-10000000001

GÜVENLİK NO:987654
DIŞ BİRİM NUMARASI :
BAŞVURU TARİHİ : 28.12.2026 09:15:00
ÇÖZÜM SÜRESİ : 7
AD : ÖRNEK
SOYAD : KİŞİ
TCKN  : 10000000146
DOĞUM TARİHİ: 01.01.1980
İLETİŞİM BİLGİSİ ( EV TEL- CEP TEL – MAİL ) : +905320000000 / ornek@example.com
AD :
SOYAD :
BİRİM : İSPARK A.Ş.
KONU : OTOPARK ARIZA
İLÇE : ÜMRANİYE
ADRES :
PLAKA : 34ABC123
BAŞVURU AÇIKLAMASI : ÇIKIŞTA  BARİYER AÇILMIYOR. YARIM SAAT BEKLEDİM
BU İKİNCİ KEZ OLUYOR ÇIKAMADIM
ÖZET :

Notlar :
"""
STATUS_BODY = """BAŞVURU NO : 1-10000000002
BAŞVURU TARİHİ : 28.12.2026 10:00:00
ÇÖZÜM SÜRESİ : 7
KONU : İNDİRİMLİ ÜCRETSİZ STATÜLER
İLÇE : KADIKÖY
PLAKA : 34 XYZ 45
BAŞVURU AÇIKLAMASI : ARACIMLA ÜCRETSİZ  YARARLANIYORDUM BUGÜN ÜCRET ALINDI 100TL ÖDEME İSTENDİ
"""
HEADERS = {"X-API-Key": "test-key"}


@pytest.fixture
def store(tmp_path):
    return JobStore(tmp_path / "jobs.db")


@pytest.fixture
def client(store, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "test-key")
    monkeypatch.setattr(config, "COMPLAINT_SENDER", "cozummerkezi@ibb.gov.tr")
    monkeypatch.setattr(config, "LLM_BASE_URL", "")
    monkeypatch.setattr(config, "AUTO_APPROVE", False)
    api.app.dependency_overrides[api.get_store] = lambda: store
    yield TestClient(api.app, headers=HEADERS)
    api.app.dependency_overrides.clear()


def send(client, **changes):
    payload = {"sender": SENDER, "subject": SUBJECT, "body": BODY}
    return client.post("/complaints", json={**payload, **changes})


def test_reads_form_fields():
    parsed = complaint.parse(BODY, SUBJECT)
    assert parsed.reference == "1-10000000001"
    assert (parsed.district, parsed.plate) == ("Ümraniye", "34 ABC 123")
    assert parsed.due_at == "2027-01-04"
    assert parsed.text == (
        "Çıkışta bariyer açılmıyor. Yarım saat bekledim bu ikinci kez oluyor çıkamadım"
    )


def test_personal_data_is_not_kept():
    body = complaint.parse(BODY).body
    for value in ("KİŞİ", "10000000146", "01.01.1980", "+90532", "example.com", "987654"):
        assert value not in body
    assert "PLAKA: 34ABC123" in body


def test_reads_html_body():
    html = "<html><style>p{}</style><body>" + BODY.replace("\n", "<br>") + "</body></html>"
    assert complaint.parse(html) == complaint.parse(BODY)


def test_subject_must_match_reference():
    with pytest.raises(complaint.ComplaintError):
        complaint.parse(BODY, SUBJECT.replace("1-1", "1-2"))


def test_category_decides_topic(store):
    job, _ = store.create(complaint.parse(STATUS_BODY))
    assert job.topic == "İndirimli ve ücretsiz statü"
    assert (job.unit, job.type) == (INFORMATION_SYSTEMS, "Şikâyet")
    assert job.title == "Kadıköy - İndirimli ve ücretsiz statü: şikâyet"
    assert "100TL" in job.summary


def test_mail_becomes_routed_job(client, store):
    response = send(client)
    assert response.status_code == 201
    assert response.json()["unit"] == HARDWARE
    job = store.get(response.json()["id"])
    assert (job.plate, job.priority, job.status) == ("34 ABC 123", "Yüksek", Status.OPEN)
    assert "bariyer açılmıyor" in job.summary
    assert job.title == "Ümraniye - Bariyer: arıza"


def test_same_reference_opens_single_job(client, store):
    first, second = send(client), send(client)
    assert (second.status_code, second.json()["created"]) == (200, False)
    assert first.json()["id"] == second.json()["id"]
    assert len(store.all()) == 1


@pytest.mark.parametrize("changes", [
    {"sender": "cozummerkezi@ibb.gov.tr <saldirgan@example.com>"},
    {"subject": "Kampanya"},
    {"body": " "},
])
def test_rejects_unrelated_mail(client, store, changes):
    assert send(client, **changes).status_code == 422
    assert store.all() == []


def test_requires_api_key(client, monkeypatch):
    wrong_key = {"X-API-Key": "yanlış".encode()}
    assert client.post("/replies/claim", headers=wrong_key).status_code == 401
    monkeypatch.setattr(config, "API_KEY", "")
    assert client.post("/replies/claim").status_code == 503


def test_reply_is_sent_once_after_approval(client, store):
    job_id = send(client).json()["id"]
    client.post(f"/jobs/{job_id}/resolve", json={"resolution": "Bariyer motoru değiştirildi"})
    assert client.post("/replies/claim").json() == []

    store.approve(job_id, store.get(job_id).reply)
    [outgoing] = client.post("/replies/claim").json()
    assert outgoing["to"] == "cozummerkezi@ibb.gov.tr"
    assert outgoing["subject"] == f"RE: {SUBJECT}"
    assert "Bariyer motoru değiştirildi." in outgoing["body"]
    assert client.post("/replies/claim").json() == []

    assert client.post(f"/jobs/{job_id}/sent").status_code == 204
    assert store.get(job_id).status == Status.SENT
    assert client.post(f"/jobs/{job_id}/sent").status_code == 409


def test_model_drafts_reply_without_personal_data(client, store, monkeypatch):
    requests = []

    def fake_post(url, json, **kwargs):
        requests.append(json["messages"][1]["content"])
        body = {"choices": [{"message": {"content": "<think>x</think>Sayın İlgili, giderildi."}}]}
        return reply.httpx.Response(200, json=body, request=reply.httpx.Request("POST", url))

    monkeypatch.setattr(config, "LLM_BASE_URL", "http://llm/v1")
    monkeypatch.setattr(config, "LLM_MODEL", "test")
    monkeypatch.setattr(reply.httpx, "post", fake_post)
    job_id = send(client, body=(
        "BAŞVURU NO : 1-10000000001\n"
        "BAŞVURU AÇIKLAMASI : BARİYER BOZUK TEL 0532 123 45 67 TC 12345678901"
    )).json()["id"]
    reply.resolve(store, job_id, "Onarıldı.")
    job = store.get(job_id)
    assert (job.reply, job.reply_source) == ("Sayın İlgili, giderildi.", reply.MODEL)
    assert "123 45 67" not in requests[0] and "12345678901" not in requests[0]


def test_template_reply_is_never_auto_approved(client, store, monkeypatch):
    monkeypatch.setattr(config, "AUTO_APPROVE", True)
    monkeypatch.setattr(config, "LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(config, "LLM_MODEL", "test")
    job_id = send(client).json()["id"]
    reply.resolve(store, job_id, "Onarıldı.")
    assert store.get(job_id).status == Status.REVIEW


def test_approved_reply_cannot_be_resolved_again(client, store):
    job_id = send(client).json()["id"]
    reply.resolve(store, job_id, "Onarıldı.")
    store.approve(job_id, "Cevap")
    with pytest.raises(JobError):
        reply.resolve(store, job_id, "Başka")


def test_call_job_closes_without_reply(client, store):
    ticket = ticketing.build([("Arayan", "Bariyer açılmıyor.")])
    job = store.create_from_call("cagri.wav", ticket)
    assert (job.reference, job.source, job.unit) == ("K-001", CALL, HARDWARE)

    reply.resolve(store, job.id, "Motor değişti.")
    assert store.get(job.id).status == Status.CLOSED
    assert client.post("/replies/claim").json() == []

    store.reopen(job.id)
    assert store.get(job.id).status == Status.IN_PROGRESS


def test_jobs_are_exported_together(store):
    store.create(complaint.parse(BODY))
    store.create_from_call("cagri.wav", ticketing.build([("Arayan", "Bariyer açılmıyor.")]))
    content = export.jobs_to_csv(store.all()).decode("utf-8-sig")
    assert "1-10000000001;153" in content
    assert "K-002;Çağrı" in content
