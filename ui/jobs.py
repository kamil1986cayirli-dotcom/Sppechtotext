import streamlit as st

from core import complaint, export, reply, rules, ticketing
from core.jobs import CALL, EDITABLE, MAIL, Job, JobError, JobStore, Status


def run(action, *args) -> None:
    try:
        action(*args)
    except (JobError, ValueError) as error:
        st.error(str(error))
    else:
        st.rerun()


def render_mail_form(store: JobStore) -> None:
    with st.form("mail", border=False):
        body = st.text_area(
            "E-posta metni", height=220,
            placeholder="BAŞVURU NO ile başlayan metnin tamamını yapıştırın",
        )
        st.caption("Ad, TCKN, doğum tarihi, iletişim bilgisi ve güvenlik no kaydedilmez.")
        submitted = st.form_submit_button("İş aç", type="primary")
    if not submitted:
        return
    try:
        job, created = store.create(complaint.parse(body))
    except complaint.ComplaintError as error:
        st.error(str(error))
        return
    st.session_state["job_id"] = job.id
    message = f"**{job.reference}** {'açıldı' if created else 'zaten kayıtlı'}"
    st.success(f"{message}: {job.unit or 'şeflik seçilmeli'}. Kayıt aşağıdaki iş listesinde.")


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
            placeholder="Ne yapıldı? 153 cevabı yalnızca bu nottaki bilgilerle hazırlanır.",
        )
        label = "Çözüldü, cevabı hazırla" if job.source == MAIL else "Çözüldü"
        submitted = st.form_submit_button(label, type="primary", disabled=not job.unit)
    if submitted:
        with st.spinner("Kaydediliyor"):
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


def render_details(store: JobStore, job: Job) -> None:
    with st.expander("Kayıt bilgilerini düzenle"), st.form(f"edit-{job.id}", border=False):
        title = st.text_input("Başlık", job.title)
        left, right = st.columns(2)
        topics = [*rules.TOPICS, rules.OTHER_TOPIC]
        topic = left.selectbox("Konu", topics, index=topics.index(job.topic))
        kind = right.selectbox("Tür", ticketing.TYPES, index=ticketing.TYPES.index(job.type))
        priority = left.selectbox(
            "Öncelik", ticketing.PRIORITIES, index=ticketing.PRIORITIES.index(job.priority)
        )
        car_park = right.text_input("Otopark", job.car_park)
        plate = left.text_input("Plaka", job.plate)
        summary = st.text_area("Özet", job.summary, height=100)
        if st.form_submit_button("Kaydet"):
            run(lambda: store.edit(
                job.id, title=title, topic=topic, type=kind, priority=priority,
                car_park=car_park, plate=plate, summary=summary,
            ))


def render_job(store: JobStore, job: Job) -> None:
    st.subheader(job.title)
    details = [f"{job.source} {job.reference}", job.status, job.unit or "Şeflik seçilmedi",
               f"{job.priority} öncelik", job.car_park or job.district, job.plate,
               job.due_at and f"Son tarih {export.day(job.due_at)}"]
    st.caption(" · ".join(filter(None, details)))
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("**Özet**")
        st.text(job.summary)
        if job.note:
            st.info(job.note)
        st.markdown("**Kayıt içeriği**")
        st.container(height=260).text(job.body)
        if job.status in EDITABLE:
            render_details(store, job)
    with right:
        if job.status in EDITABLE:
            render_work(store, job)
        elif job.status == Status.REVIEW:
            render_review(store, job)
        elif job.status == Status.CLOSED:
            st.markdown("**Çözüm notu**")
            st.text(job.resolution)
            if st.button("Yeniden aç"):
                run(store.reopen, job.id)
        else:
            render_outgoing(store, job)


def render(store: JobStore) -> None:
    jobs = store.all()
    if not jobs:
        return
    st.divider()
    st.header(f"İşler ({len(jobs)})")
    left, middle, right = st.columns([1, 2, 2])
    source = left.selectbox("Kaynak", ["Tümü", CALL, MAIL])
    unit = middle.selectbox("Şeflik", ["Tümü", *rules.UNITS, "Seçilmedi"])
    status = right.selectbox("Durum", ["Tümü", *(s.value for s in Status)])
    jobs = [
        job for job in jobs
        if source in ("Tümü", job.source)
        and unit in ("Tümü", job.unit or "Seçilmedi")
        and status in ("Tümü", job.status)
    ]
    if not jobs:
        st.info("Bu filtreye uyan iş yok.")
        return
    table = st.dataframe(
        [
            {"No": j.reference, "Kaynak": j.source, "Durum": j.status,
             "Şeflik": j.unit or "Seçilmedi", "Öncelik": j.priority,
             "Son tarih": export.day(j.due_at), "Konu": j.topic, "Özet": j.summary}
            for j in jobs
        ],
        hide_index=True, use_container_width=True, on_select="rerun",
        selection_mode="single-row", key=f"jobs-{source}-{unit}-{status}",
    )
    st.download_button(
        "İşleri indir (Excel, CSV)", export.jobs_to_csv(jobs), "isler.csv", "text/csv",
        icon=":material/download:",
    )
    rows = table.selection.rows
    if rows and rows != st.session_state.get("job_rows") and rows[0] < len(jobs):
        st.session_state["job_id"] = jobs[rows[0]].id
    st.session_state["job_rows"] = rows
    # durum değişince tablo seçimi düşüyor
    selected = next((j for j in jobs if j.id == st.session_state.get("job_id")), jobs[0])
    st.session_state["job_id"] = selected.id
    render_job(store, selected)
