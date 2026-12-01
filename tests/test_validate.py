from datetime import date
from pathlib import Path

from reembolso.config import DEFAULT_BENEFICIARIES
from reembolso.history import HistoryStore
from reembolso.models import (
    InvoiceData,
    PixData,
    ReferralDoc,
    ReimbursementDraft,
    SessionLine,
)
from reembolso.validate import blocking_issues, validate_draft


def _draft(*, invoice_number: str = "4108") -> ReimbursementDraft:
    sessions = [
        SessionLine(
            date=date(2025, 10, 8),
            value_cents=15000,
            source_invoice_number=invoice_number,
        ),
        SessionLine(
            date=date(2025, 10, 22),
            value_cents=15000,
            source_invoice_number=invoice_number,
        ),
    ]
    invoice = InvoiceData(
        number=invoice_number,
        issue_date=date(2025, 11, 19),
        total_cents=30000,
        patient_name="Beneficiario A",
        provider_name="CLINICA EXEMPLO LTDA",
        provider_cnpj="00000000000100",
        attendance_dates=[date(2025, 10, 8), date(2025, 10, 22)],
        sessions=sessions,
    )
    return ReimbursementDraft(
        beneficiary=DEFAULT_BENEFICIARIES["beneficiario_a"],
        months=[(2025, 10)],
        invoices=[invoice],
        pix_receipts=[
            PixData(
                amount_cents=30000,
                transferred_at=date(2025, 11, 4),
                destination_name="Clinica Exemplo",
                source_path=Path("pix.pdf"),
            )
        ],
        referral=ReferralDoc(path=Path("enc.pdf")),
        sessions=sessions,
    )


def test_validate_ok(tmp_path: Path):
    history = HistoryStore(tmp_path / "history.db")
    issues = validate_draft(_draft(), history)
    assert blocking_issues(issues) == []


def test_amount_mismatch(tmp_path: Path):
    history = HistoryStore(tmp_path / "history.db")
    draft = _draft()
    draft.pix_receipts[0].amount_cents = 20000
    codes = {i.code for i in validate_draft(draft, history)}
    assert "amount_mismatch" in codes


def test_soft_duplicate_requires_confirm(tmp_path: Path):
    history = HistoryStore(tmp_path / "history.db")
    history.record_submission(
        beneficiary_key="beneficiario_a",
        invoice_numbers=["4108"],
        session_dates=["2025-10-08"],
        total_cents=30000,
        protocol="PROTO-1",
    )
    blocked = validate_draft(_draft(), history, confirm_resubmit=False)
    assert any(i.code == "already_submitted" for i in blocked)
    assert blocking_issues(blocked)

    ok = validate_draft(_draft(), history, confirm_resubmit=True)
    assert not any(i.code == "already_submitted" for i in ok)
    assert not blocking_issues(ok)
