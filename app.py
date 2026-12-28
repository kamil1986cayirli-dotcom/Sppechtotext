import streamlit as st

from core import config

st.set_page_config(page_title="Ses Çözümleme", page_icon=":material/graphic_eq:", layout="wide")

pages = [st.Page("views/calls.py", title="Çağrılar", icon=":material/call:", default=True)]
if config.BOARD_PASSWORD:
    pages.append(
        st.Page("views/complaints.py", title="153 Başvuruları", icon=":material/inbox:",
                url_path="basvurular")
    )
st.navigation(pages).run()
