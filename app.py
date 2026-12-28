import hmac
import tempfile
from pathlib import Path

import streamlit as st

from core import config
from core.jobs import JobStore
from ui import calls, jobs


@st.cache_resource
def shared_store() -> JobStore:
    return JobStore(config.DATABASE_PATH)


def session_store() -> JobStore:
    if "store" not in st.session_state:
        folder = tempfile.TemporaryDirectory()
        st.session_state["store_folder"] = folder
        st.session_state["store"] = JobStore(Path(folder.name) / "jobs.db")
    return st.session_state["store"]


def login() -> None:
    if st.session_state.get("authenticated"):
        return
    with st.form("login"):
        password = st.text_input("Parola", type="password")
        if st.form_submit_button("Giriş", type="primary"):
            if hmac.compare_digest(password.encode(), config.BOARD_PASSWORD.encode()):
                st.session_state["authenticated"] = True
                st.rerun()
            st.error("Parola hatalı.")
    st.stop()


st.set_page_config(
    page_title="Çağrı ve Başvuru Takibi", page_icon=":material/graphic_eq:", layout="wide"
)
st.html("<style>" + Path(__file__).with_name("style.css").read_text(encoding="utf-8") + "</style>")
st.title("Çağrı ve Başvuru Takibi")
st.markdown("Çağrı kayıtlarından ve 153 e-postalarından iş açın, ilgili şefliğe yönlendirin.")

# parola yoksa kayıtlar paylaşılmaz, herkes kendi oturumunu görür
if config.BOARD_PASSWORD:
    login()
    store = shared_store()
else:
    store = session_store()

settings, auto_open = calls.render_sidebar()
upload_tab, microphone_tab, mail_tab = st.tabs(
    ["Dosya yükle", "Mikrofonla kaydet", "153 e-postası"]
)
files = calls.render_inputs(upload_tab, microphone_tab)
with mail_tab:
    jobs.render_mail_form(store)
if not config.BOARD_PASSWORD:
    st.caption(
        "Deneme modu: işler yalnızca bu oturumda tutulur, 153'e cevap gönderilmez. "
        "Gerçek kişisel veri girmeyin."
    )
calls.render(store, files, settings, auto_open)
jobs.render(store)
