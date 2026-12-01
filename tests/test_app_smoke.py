"""Headless smoke test: both dashboard pages render without exceptions."""
from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = Path(__file__).resolve().parent.parent / "app" / "main.py"


@pytest.mark.parametrize("page", ["ops", "csrd"])
def test_dashboard_page_renders(page, monkeypatch):
    monkeypatch.setenv("EIA_API_KEY", "")   # force the offline/static data path
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.session_state.page = page
    at.run()
    assert not at.exception, [e.value for e in at.exception]
