import hmac

import streamlit as st

from core import complaint, config, reply, rules
from core.jobs import Job, JobError, JobStore, Status


@st.cache_resource
def get_store() -> JobStore:
    return JobStore(config.DATABASE_PATH)


def require_login() -> None:
    if st.session_state.get("board_login"):
        return
    with st.form("login"):
        password = st.text_input("Parola", type="password")
        if st.form_submit_button("Giriş", type="primary"):
            if hmac.compare_digest(password.encode(), config.BOARD_PASSWORD.encode()):
                st.session_state["board_login"] = True
                st.rerun()
            st.error("Parola hatalı.")
    st.stop()


def run(action, *args) -> None:
    try:
        action(*args)
    except (JobError, ValueError) as error:
        st.error(str(error))
    else:
        st.rerun()


def render_manual_entry(store: JobStore) -> None:
    with (
        st.expander("E-postayı elle ekle"),
        st.form("manual", clear_on_submit=True, border=False),
    ):
        subject = st.text_input(
            "Konu", placeholder="1-00000000000 Nolu Çözüm Merkezi Başvurunuz Hakkında"
        )
        body = st.text_area("E-posta metni", height=180)
        if st.form_submit_button("İş aç"):
            try:
                job, created = store.create(complaint.parse(subject, body))
            except complaint.ComplaintError as error:
                st.error(str(error))
            else:
                state = "açıldı" if created else "zaten kayıtlı"
                st.success(f"{job.reference} {state}: {job.unit or 'şeflik seçilmeli'}")


def render_work(store: JobStore, job: Job) -> None:
    index = rules.UNITS.index(job.unit) if job.unit in rules.UNITS else None
    unit = st.selectbox(
        "Şeflik", rules.UNITS, index=index, placeholder="Şeflik seçin", key=f"unit-{job.id}"
    )
    if job.status == Status.OPEN or unit != job.unit:
        label = "İşleme al" if job.status == Status.OPEN else "Şefliği değiştir"
        if st.button(label, disabled=not unit):
            run(store.assign, job.id, unit)
    with st.form(f"resolve-{job.id}", border=False):
        resolution = st.text_area(
            "Çözüm notu", job.resolution, height=120,
            placeholder="Ne yapıldı? Cevap yalnızca bu nottaki bilgilerle hazırlanır.",
        )
        submitted = st.form_submit_button(
            "Çözüldü, cevabı hazırla", type="primary", disabled=not job.unit
        )
    if submitted:
        with st.spinner("Cevap hazırlanıyor"):
            run(reply.resolve, store, job.id, resolution)


def render_review(store: JobStore, job: Job) -> None:
    st.caption(f"Çözüm notu: {job.resolution}")
    if job.reply_source == reply.TEMPLATE:
        st.warning("Cevap modeli kullanılamadı, metin şablondan oluşturuldu.")
    with st.form(f"review-{job.id}-{job.updated_at}", border=False):
        text = st.text_area("Vatandaşa gidecek cevap", job.reply, height=260)
        approved = st.form_submit_button("Onayla ve gönder", type="primary")
    if approved:
        run(store.approve, job.id, text)
    if st.button("İşe geri dön"):
        run(store.reopen, job.id)


def render_outgoing(store: JobStore, job: Job) -> None:
    st.text_area("Cevap", job.reply, height=260, disabled=True, key=f"final-{job.id}")
    if job.status == Status.APPROVED and st.button("Gönderimi geri al"):
        run(store.reopen, job.id)
    if job.status == Status.SENDING:
        st.warning(
            "Gönderim tamamlanmadı olarak görünüyor. Yeniden göndermeden önce gönderilmiş "
            "postalar klasörünü kontrol edin."
        )
        sent, again, _ = st.columns([1, 1, 2])
        if sent.button("Gönderildi say", use_container_width=True):
            run(store.mark_sent, job.id)
        if again.button("Yeniden gönder", use_container_width=True):
            run(store.requeue, job.id)


def render_job(store: JobStore, job: Job) -> None:
    st.subheader(job.title)
    details = [f"Başvuru {job.reference}", job.status, job.unit or "Şeflik seçilmedi",
               f"{job.priority} öncelik", job.car_park, job.plate]
    st.caption(" · ".join(filter(None, details)))
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("**Özet**")
        st.text(job.summary)
        if job.note:
            st.info(job.note)
        with st.expander("E-postanın tamamı"):
            st.text(job.body)
    with right:
        if job.status in (Status.OPEN, Status.IN_PROGRESS):
            render_work(store, job)
        elif job.status == Status.REVIEW:
            render_review(store, job)
        else:
            render_outgoing(store, job)


def main() -> None:
    st.title("153 Başvuruları")
    require_login()
    store = get_store()
    render_manual_entry(store)

    jobs = store.all()
    if not jobs:
        st.info("Henüz başvuru yok.")
        return
    status = st.segmented_control("Durum", [s.value for s in Status], key="status")
    unit = st.selectbox("Şeflik", ["Tümü", *rules.UNITS, "Seçilmedi"])
    jobs = [
        job for job in jobs
        if (not status or job.status == status)
        and (unit == "Tümü" or (job.unit or "Seçilmedi") == unit)
    ]
    if not jobs:
        st.info("Bu filtreye uyan başvuru yok.")
        return
    table = st.dataframe(
        [
            {"Başvuru no": j.reference, "Durum": j.status, "Şeflik": j.unit or "Seçilmedi",
             "Öncelik": j.priority, "Konu": j.topic, "Özet": j.summary}
            for j in jobs
        ],
        hide_index=True, use_container_width=True, on_select="rerun",
        selection_mode="single-row", key=f"jobs-{status}-{unit}",
    )
    rows = table.selection.rows
    if rows and rows[0] < len(jobs):
        st.session_state["job_id"] = jobs[rows[0]].id
    # Tablo verisi değişince satır seçimi sıfırlanır; açık olan iş ekranda kalmalı.
    selected = next((j for j in jobs if j.id == st.session_state.get("job_id")), jobs[0])
    st.session_state["job_id"] = selected.id
    st.divider()
    render_job(store, selected)


main()
