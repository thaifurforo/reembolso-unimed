from datetime import date
from pathlib import Path

from reembolso.config import AppConfig
from reembolso.models import SessionLine


def test_session_line_value():
    s = SessionLine(date=date(2025, 10, 8), value_cents=15000, source_invoice_number="4108")
    assert s.value_brl == 150.0


def test_load_config_from_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DOCS_ROOT", str(tmp_path))
    monkeypatch.setenv("CNU_USER", "user")
    monkeypatch.setenv("CNU_PASSWORD", "pass")
    monkeypatch.setenv("HISTORY_DB", str(tmp_path / "hist.db"))
    monkeypatch.setenv("SPREADSHEET_ID", "sheet-id-xyz")
    monkeypatch.setenv("SHEETS_ENABLED", "true")
    cfg = AppConfig.load(env_file=None)
    assert cfg.docs_root == tmp_path
    assert cfg.cnu_user == "user"
    assert "beneficiario_a" in cfg.beneficiaries
    assert cfg.spreadsheet_id == "sheet-id-xyz"
    assert cfg.sheets_enabled is True
