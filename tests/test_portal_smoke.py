from reembolso.config import AppConfig
from reembolso.portal.cnu import CnuPortal


def test_portal_constructs(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCS_ROOT", str(tmp_path))
    monkeypatch.setenv("CNU_USER", "u")
    monkeypatch.setenv("CNU_PASSWORD", "p")
    monkeypatch.setenv("HISTORY_DB", str(tmp_path / "h.db"))
    cfg = AppConfig.load(env_file=None)
    portal = CnuPortal(cfg)
    assert portal._page is None
