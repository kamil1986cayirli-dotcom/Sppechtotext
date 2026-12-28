from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core import config

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def protected(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BOARD_PASSWORD", "parola")
    monkeypatch.setattr(config, "DATABASE_PATH", tmp_path / "jobs.db")


def sign_in(password):
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.tabs
    app.text_input[0].set_value(password)
    return app.button[0].click().run()


def test_login(protected):
    app = sign_in("parola")
    assert not app.exception
    assert app.tabs


def test_wrong_password(protected):
    app = sign_in("yanlis")
    assert app.error[0].value == "Parola hatalı."
    assert not app.tabs


def test_trial_mode_opens_job(monkeypatch):
    monkeypatch.setattr(config, "BOARD_PASSWORD", "")
    app = AppTest.from_file(APP, default_timeout=30).run()
    app.text_input[0].set_value("1-10000000001 Nolu Çözüm Merkezi Başvurunuz Hakkında")
    next(t for t in app.text_area if t.label == "E-posta metni").set_value("Bariyer açılmıyor.")
    next(b for b in app.button if b.label == "İş aç").click().run()
    assert not app.exception
    assert app.header[0].value == "İşler (1)"
