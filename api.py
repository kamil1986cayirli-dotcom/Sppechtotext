import secrets
from email.utils import parseaddr
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from core import complaint, config, reply
from core.jobs import Job, JobError, JobStore


@lru_cache
def get_store() -> JobStore:
    return JobStore(config.DATABASE_PATH)


def require_key(x_api_key: Annotated[str, Header()] = "") -> None:
    if not config.API_KEY:
        raise HTTPException(503, "API_KEY tanımlı değil.")
    if not secrets.compare_digest(x_api_key.encode(), config.API_KEY.encode()):
        raise HTTPException(401, "Geçersiz anahtar.")


Store = Annotated[JobStore, Depends(get_store)]
app = FastAPI(title="153 Başvuru Servisi", dependencies=[Depends(require_key)])


class IncomingMail(BaseModel):
    sender: str
    subject: str
    body: str = Field(max_length=200_000)


class Resolution(BaseModel):
    resolution: str = Field(min_length=1, max_length=10_000)


class JobView(BaseModel):
    id: int
    reference: str
    status: str
    unit: str
    topic: str
    priority: str
    summary: str
    created: bool = False


class OutgoingReply(BaseModel):
    id: int
    reference: str
    to: str
    subject: str
    body: str


def view(job: Job, created: bool = False) -> JobView:
    names = JobView.model_fields.keys() - {"created"}
    return JobView(**{name: getattr(job, name) for name in names}, created=created)


@app.exception_handler(JobError)
async def handle_job_error(_, error: JobError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.post("/complaints", status_code=201)
def receive(mail: IncomingMail, store: Store, response: Response) -> JobView:
    if parseaddr(mail.sender)[1].lower() != config.COMPLAINT_SENDER:
        raise HTTPException(422, "Gönderen adres tanımlı Çözüm Merkezi adresi değil.")
    try:
        parsed = complaint.parse(mail.subject, mail.body)
    except complaint.ComplaintError as error:
        raise HTTPException(422, str(error)) from error
    job, created = store.create(parsed)
    if not created:
        response.status_code = 200
    return view(job, created)


@app.post("/jobs/{job_id}/resolve")
def resolve(job_id: int, payload: Resolution, store: Store) -> JobView:
    try:
        reply.resolve(store, job_id, payload.resolution)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return view(store.get(job_id))


@app.post("/replies/claim")
def claim(store: Store) -> list[OutgoingReply]:
    return [
        OutgoingReply(
            id=job.id, reference=job.reference, to=config.COMPLAINT_SENDER,
            subject=f"RE: {job.subject}", body=job.reply,
        )
        for job in store.claim_approved()
    ]


@app.post("/jobs/{job_id}/sent", status_code=204)
def sent(job_id: int, store: Store) -> None:
    store.mark_sent(job_id)
