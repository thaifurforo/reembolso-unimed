from pathlib import Path

from reembolso.history import HistoryStore


def test_record_and_lookup(tmp_path: Path):
    store = HistoryStore(tmp_path / "h.db")
    assert not store.has_invoice("4108", "beneficiario_a")

    sid = store.record_submission(
        beneficiary_key="beneficiario_a",
        invoice_numbers=["4108", "4109"],
        session_dates=["2025-10-08", "2025-10-22"],
        total_cents=30000,
        protocol="ABC123",
        resubmit=False,
    )
    assert sid == 1
    assert store.has_invoice("4108", "beneficiario_a")
    assert store.has_invoice("4109", "beneficiario_a")
    assert not store.has_invoice("4108", "beneficiario_b")

    recent = store.list_recent()
    assert recent[0].protocol == "ABC123"
    assert recent[0].invoice_numbers == ["4108", "4109"]
