import logging
import re
import tempfile
import time
from pathlib import Path

import streamlit as st
from faster_whisper import WhisperModel

from core import audio, export, rules, ticketing, transcription
from core.models import Result, Settings
from core.ticketing import Ticket
from core.transcription import Options, Segment

logger = logging.getLogger(__name__)

QUALITY = {
    "Hızlı": ("base", "Kısa ve temiz kayıtlar için. Hata payı en yüksek seçenek."),
    "Dengeli": ("small", "Çoğu kayıt için uygun."),
    "En doğru": ("large-v3-turbo", "Önerilen. İlk kullanımda yaklaşık 1,6 GB model indirir."),
}
LANGUAGES = {
    "Türkçe": "tr", "İngilizce": "en", "Almanca": "de", "Arapça": "ar", "Otomatik algıla": None,
}
VOCABULARY = "otopark, bariyer, plaka, abonelik, ödeme, arıza, şikâyet kaydı"
STYLE = Path(__file__).parent / "style.css"


@st.cache_resource(max_entries=1, show_spinner=False)
def load_model(name: str, compute_type: str) -> WhisperModel:
    return WhisperModel(name, device="cpu", compute_type=compute_type)


def draft_ticket(segments: list[Segment], swapped: bool = False) -> Ticket:
    speakers = transcription.speaker_names(segments, swapped)
    ticket = ticketing.build([(speakers.get(s.channel, ""), s.text) for s in segments])
    ticket.description = transcription.to_text(segments, speakers)
    return ticket


def open_ticket(ticket: Ticket) -> None:
    sequence = st.session_state.get("ticket_sequence", 0) + 1
    st.session_state["ticket_sequence"] = sequence
    ticket.number = f"K-{sequence:03d}"


def process(model, name: str, upload, settings: Settings, progress) -> Result:
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        suffix = Path(name).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
            suffix = ""
        source = Path(tmp) / f"source{suffix}"
        source.write_bytes(upload.getbuffer())
        progress.progress(0.0, text=f"{name}: ses hazırlanıyor")
        recording = audio.load(source, Path(tmp))

    segments: list[Segment] = []
    language = ""
    progress.progress(0.0, text=f"{name}: çözümleniyor")
    for index, samples in enumerate(recording.channels):
        channel = index if recording.is_split else None
        detected, stream = transcription.transcribe(model, samples, settings.options, channel)
        language = language or detected
        for segment in stream:
            segments.append(segment)
            ratio = (index + segment.end / recording.duration) / len(recording.channels)
            ratio = min(1.0, ratio)
            progress.progress(ratio, text=f"{name}: %{ratio * 100:.0f} çözümlendi")
    segments.sort(key=lambda s: s.start)

    return Result(
        settings=settings,
        segments=segments,
        preview=recording.preview,
        duration=recording.duration,
        elapsed=time.monotonic() - started,
        language=language,
        ticket=draft_ticket(segments),
    )


def render_sidebar() -> tuple[Settings, bool]:
    with st.sidebar:
        st.subheader("Ayarlar")
        quality = st.radio("Kalite", list(QUALITY), index=2)
        st.caption(QUALITY[quality][1])
        language = LANGUAGES[st.selectbox("Kayıttaki dil", list(LANGUAGES))]
        vocabulary = st.text_area(
            "Özel kelimeler (isteğe bağlı)", VOCABULARY, height=100,
            placeholder="Örn. bariyer, abonelik, Yamanevler",
        )
        st.caption("Kayıtta geçebilecek yer, kişi ve iş kelimelerini virgülle ekleyin.")
        with st.expander("Gelişmiş"):
            skip_silence = st.toggle(
                "Sessiz bölümleri atla", True,
                help="Metnin başında veya sonunda eksik varsa kapatıp yeniden deneyin.",
            )
            beam_size = st.slider(
                "Arama genişliği", 1, 10, 5,
                help="Yükseldikçe doğruluk biraz artabilir, işlem yavaşlar.",
            )
            compute_type = st.selectbox(
                "Hesaplama türü", ["int8", "float32"],
                help="int8 daha hızlıdır ve daha az bellek kullanır.",
            )
        auto_open = st.toggle(
            "Destek kaydını otomatik aç", True,
            help="Birimi belli olan arıza, şikâyet ve talepler için kayıt açılır.",
        )
    options = Options(language, vocabulary.strip(), skip_silence, beam_size)
    return Settings(quality, compute_type, options), auto_open


def render_inputs() -> list[tuple[str, str, object]]:
    upload_tab, microphone_tab = st.tabs(["Dosya yükle", "Mikrofonla kaydet"])
    with upload_tab:
        uploads = st.file_uploader(
            "Ses dosyaları", accept_multiple_files=True, label_visibility="collapsed"
        )
        st.caption(
            "MP3, WAV, M4A, OGG, OPUS, AMR, WMA, FLAC, AAC, 3GP ve diğer yaygın ses biçimleri; "
            "MP4 gibi videoların sesi. Birden fazla dosya seçebilirsiniz."
        )
    with microphone_tab:
        recording = st.audio_input("Kaydı başlatmak için mikrofona basın")

    files = [(upload.file_id, upload.name, upload) for upload in uploads]
    if recording:
        files.append((recording.file_id, "Mikrofon kaydı.wav", recording))
    return files


def run_pending(files, results: dict[str, Result], settings: Settings, auto_open: bool) -> None:
    pending = [f for f in files if f[0] not in results or results[f[0]].settings != settings]
    if not pending:
        label = "Tümü hazır"
    elif any(file_id in results for file_id, _, _ in pending):
        label = "Yeni ayarlarla çözümle"
    elif len(pending) == 1:
        label = "Metne çevir"
    else:
        label = f"{len(pending)} dosyayı metne çevir"
    if not st.button(label, type="primary", disabled=not pending):
        return

    with st.spinner("Model hazırlanıyor. İlk kullanımda birkaç dakika sürebilir."):
        try:
            model = load_model(QUALITY[settings.quality][0], settings.compute_type)
        except Exception:
            logger.exception("Model yüklenemedi: %s", settings.quality)
            st.error("Model yüklenemedi. Bağlantıyı kontrol edin veya daha hafif bir kalite seçin.")
            return

    for file_id, name, upload in pending:
        progress = st.progress(0.0)
        previous = results.get(file_id)
        try:
            result = process(model, name, upload, settings, progress)
        except audio.AudioError as error:
            result = Result(settings, error=str(error))
        except Exception:
            logger.exception("Çözümleme başarısız")
            result = Result(None, error="Çözümleme tamamlanamadı. Kaliteyi düşürüp deneyin.")
        else:
            if previous and previous.ticket and previous.ticket.is_open:
                result.ticket.number = previous.ticket.number
            elif auto_open and result.ticket.can_auto_open:
                open_ticket(result.ticket)
            st.session_state.pop(f"swap-{file_id}", None)
        results[file_id] = result
        progress.empty()
    st.rerun()


def render_ticket(ticket: Ticket, version: str) -> None:
    if ticket.is_open:
        st.success(f"**{ticket.number}** açıldı: {ticket.unit}", icon=":material/check_circle:")
    else:
        st.warning(
            f"Kayıt açılmadı. {ticket.hold_reason or 'Otomatik açma kapalı.'} "
            "Gerekiyorsa birimi seçip kaydı açın.",
            icon=":material/pending:",
        )

    def bind(widget, label: str, attribute: str, **kwargs) -> None:
        key = f"{attribute}-{version}"
        if key not in st.session_state:
            empty = None if "options" in kwargs else ""
            st.session_state[key] = getattr(ticket, attribute) or empty
        setattr(ticket, attribute, widget(label, key=key, **kwargs) or "")

    bind(st.text_input, "Başlık", "title")
    left, middle, right = st.columns(3)
    bind(left.selectbox, "Birim", "unit", options=rules.UNITS, placeholder="Birim seçin")
    bind(middle.selectbox, "Konu", "topic", options=[*rules.TOPICS, rules.OTHER_TOPIC])
    bind(right.selectbox, "Tür", "type", options=ticketing.TYPES)
    bind(left.selectbox, "Öncelik", "priority", options=ticketing.PRIORITIES)
    bind(middle.text_input, "Otopark", "car_park")
    bind(right.text_input, "Plaka", "plate")
    if ticket.note:
        st.caption(ticket.note)
    bind(st.text_area, "Kayıt içeriği", "description", height=340)

    if not ticket.is_open and st.button("Kaydı aç", type="primary", disabled=not ticket.unit):
        open_ticket(ticket)
        st.rerun()


def render_text(segments: list[Segment], speakers: dict[int, str], stem: str, version: str) -> None:
    text = st.text_area(
        "Metin", transcription.to_text(segments, speakers), height=360,
        key=f"text-{version}", label_visibility="collapsed",
    )
    st.caption("Metni burada düzeltebilirsiniz. Düzeltmeler TXT dosyasına yansır.")
    st.download_button(
        "Metni indir (TXT)", text.encode("utf-8-sig"), f"{stem}.txt", "text/plain",
        icon=":material/download:",
    )


def render_segments(
    segments: list[Segment], speakers: dict[int, str], stem: str, version: str
) -> int | None:
    st.caption(
        "Bir satırın solundaki kutuyu işaretleyin, kayıt o andan çalsın. "
        "“Kontrol edin” yazan bölümlerde modelin güveni düşük."
    )
    columns = {"Zaman": [export.clock(s.start) for s in segments]}
    if speakers:
        columns["Konuşan"] = [speakers[s.channel] for s in segments]
    columns["Metin"] = [s.text for s in segments]
    columns["Durum"] = ["Kontrol edin" if s.needs_review else "" for s in segments]
    table = st.dataframe(
        columns,
        column_config={
            name: st.column_config.TextColumn(width="large" if name == "Metin" else "small")
            for name in columns
        },
        hide_index=True, use_container_width=True,
        on_select="rerun", selection_mode="single-row", key=f"segments-{version}",
    )
    left, right, _ = st.columns([1, 1, 2])
    left.download_button(
        "Excel (CSV)", export.segments_to_csv(segments, speakers), f"{stem}.csv", "text/csv",
        icon=":material/download:", use_container_width=True,
    )
    right.download_button(
        "Altyazı (SRT)", export.segments_to_srt(segments, speakers), f"{stem}.srt", "text/plain",
        icon=":material/download:", use_container_width=True,
    )
    return next(iter(table.selection.rows), None)


def render_result(file_id: str, name: str, result: Result) -> None:
    st.subheader(name)
    segments = result.segments
    if not segments:
        st.audio(result.preview, format="audio/mpeg")
        st.warning(
            "Bu kayıtta konuşma bulunamadı. Ses kısıksa Gelişmiş ayarlardan "
            "“Sessiz bölümleri atla” seçeneğini kapatıp yeniden deneyin."
        )
        return

    summary = [
        f"Süre {export.clock(result.duration)}",
        f"{sum(len(s.text.split()) for s in segments)} kelime",
        f"{export.clock(max(1, result.elapsed))} içinde çözümlendi",
    ]
    if result.settings.options.language is None:
        summary.append(f"Algılanan dil: {result.language}")
    st.caption(" · ".join(summary))

    player = st.empty()
    swapped = False
    if segments[0].channel is not None:
        swapped = st.toggle(
            "Operatör ve arayanı yer değiştir", key=f"swap-{file_id}",
            help="Çağrıda ilk konuşan operatör sayılır. Yanlışsa açın. "
                 "Elle yaptığınız düzeltmeler sıfırlanır.",
        )
    if swapped != result.swapped:
        number = result.ticket.number
        result.ticket = draft_ticket(segments, swapped)
        result.ticket.number = number
        result.swapped = swapped

    speakers = transcription.speaker_names(segments, swapped)
    version = f"{file_id}-{hash(result.settings)}-{swapped}"
    stem = Path(name).stem
    review_count = sum(s.needs_review for s in segments)
    segments_label = f"Bölümler ({review_count} kontrol edilecek)" if review_count else "Bölümler"
    ticket_tab, text_tab, segments_tab = st.tabs(["Destek kaydı", "Metin", segments_label])
    with ticket_tab:
        render_ticket(result.ticket, version)
    with text_tab:
        render_text(segments, speakers, stem, version)
    with segments_tab:
        selected = render_segments(segments, speakers, stem, version)

    start = 0 if selected is None else int(segments[selected].start)
    player.audio(
        result.preview, format="audio/mpeg", start_time=start, autoplay=selected is not None
    )


def render_open_tickets(tickets: list[tuple[str, Ticket]]) -> None:
    tickets = sorted(tickets, key=lambda item: item[1].number)
    st.divider()
    st.subheader(f"Açılan kayıtlar ({len(tickets)})")
    st.dataframe(
        [
            {"No": t.number, "Birim": t.unit, "Öncelik": t.priority, "Başlık": t.title,
             "Plaka": t.plate}
            for _, t in tickets
        ],
        hide_index=True, use_container_width=True,
    )
    st.download_button(
        "Kayıtları indir (Excel, CSV)", export.tickets_to_csv(tickets), "destek_kayitlari.csv",
        "text/csv", icon=":material/download:",
    )
    st.caption(
        "Kayıtlar yalnızca bu oturumda tutulur, sayfa yenilenince silinir. "
        "Kurumun talep sistemine gönderilmez."
    )


def main() -> None:
    st.set_page_config(
        page_title="Ses Çözümleme", page_icon=":material/graphic_eq:", layout="wide"
    )
    st.html(f"<style>{STYLE.read_text(encoding='utf-8')}</style>")
    settings, auto_open = render_sidebar()

    st.title("Ses Çözümleme")
    st.markdown("Çağrıları metne çevirin, destek kaydını ilgili şefliğe otomatik açın.")
    files = render_inputs()

    results: dict[str, Result] = st.session_state.setdefault("results", {})
    for file_id in results.keys() - {file_id for file_id, _, _ in files}:
        del results[file_id]
    if not files:
        st.info(
            "Kayıtlar uygulamanın çalıştığı sunucuda çözümlenir, harici bir servise gönderilmez.",
            icon=":material/lock:",
        )
        return

    run_pending(files, results, settings, auto_open)

    ready = {}
    for file_id, name, _ in files:
        result = results.get(file_id)
        if result and result.error:
            st.error(f"**{name}**: {result.error}")
        elif result:
            ready[file_id] = name
    if not ready:
        return

    st.divider()
    selected = next(iter(ready))
    if len(ready) > 1:
        selected = st.selectbox("Gösterilen kayıt", list(ready), format_func=ready.get)
    render_result(selected, ready[selected], results[selected])

    opened = [(name, results[i].ticket) for i, name in ready.items() if results[i].ticket.is_open]
    if opened:
        render_open_tickets(opened)


main()
