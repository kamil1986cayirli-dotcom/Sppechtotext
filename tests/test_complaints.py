import pytest
from fastapi.testclient import TestClient

import api
from core import complaint, config, export, reply, ticketing
from core.jobs import CALL, JobError, JobStore, Status
from core.rules import HARDWARE

SENDER = "Çözüm Merkezi <cozummerkezi@ibb.gov.tr>"
SUBJECT = "1-10000000001 Nolu Çözüm Merkezi Başvurunuz Hakkında"
BODY = """Sayın Yetkili,

Başvuru No: 1-10000000001
Başvuru Tarihi: 28.12.2026
Başvuru Detayı: Yamanevler Otoparkı'nda bariyer açılmıyor. Yarım saat bekledim.
Bu ikinci kez oluyor, 34 ABC 123 plakalı aracımla çıkamadım.
Telefon: 0532 000 00 00

Saygılarımızla,
Çözüm Merkezi"""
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


def test_extracts_complaint_text():
    parsed = complaint.parse(SUBJECT, BODY)
    assert parsed.reference == "1-10000000001"
    assert parsed.text.startswith("Yamanevler Otoparkı'nda")
    assert parsed.text.endswith("çıkamadım.")


def test_reads_html_body():
    html = "<html><style>p{}</style><body><p>Merhaba</p><p>Bariyer a&ccedil;ılmıyor.</p></body>"
    assert complaint.parse(SUBJECT, html).text == "Bariyer açılmıyor."


def test_mail_becomes_routed_job(client, store):
    response = send(client)
    assert response.status_code == 201
    assert response.json()["unit"] == HARDWARE
    job = store.get(response.json()["id"])
    assert (job.plate, job.priority, job.status) == ("34 ABC 123", "Yüksek", Status.OPEN)
    assert "bariyer açılmıyor" in job.summary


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
    job_id = send(client, body="Bariyer bozuk. Tel 0532 123 45 67, TC 12345678901").json()["id"]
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
    store.create(complaint.parse(SUBJECT, BODY))
    store.create_from_call("cagri.wav", ticketing.build([("Arayan", "Bariyer açılmıyor.")]))
    content = export.jobs_to_csv(store.all()).decode("utf-8-sig")
    assert "1-10000000001;153" in content
    assert "K-002;Çağrı" in content
