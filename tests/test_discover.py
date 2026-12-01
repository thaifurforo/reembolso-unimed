from pathlib import Path

import pymupdf as fitz

from reembolso.config import DEFAULT_BENEFICIARIES
from reembolso.docs.discover import build_draft, discover_month
from reembolso.docs.invoice_parser import parse_invoice_text


def _write_invoice_pdf(path: Path, text: str) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), text)
    doc.save(path)
    doc.close()


def test_discover_month_and_build_draft(tmp_path: Path):
    fixture = Path(__file__).parent / "fixtures" / "sample_invoice.txt"
    text = fixture.read_text(encoding="utf-8")

    month_dir = tmp_path / "BeneficiarioA" / "2025" / "10"
    month_dir.mkdir(parents=True)
    invoice_pdf = month_dir / "BeneficiarioA 2025-10.pdf"
    _write_invoice_pdf(invoice_pdf, text)

    pix = month_dir / "comprovante.png"
    pix.write_bytes(b"\x89PNG\r\n\x1a\n")

    year_dir = tmp_path / "BeneficiarioA" / "2025"
    referral = year_dir / "Encaminhamento BeneficiarioA 24 sessoes.pdf"
    ref_doc = fitz.open()
    page = ref_doc.new_page()
    page.insert_text((50, 50), "Encaminhamento\nPaciente:\nBENEFICIARIO A")
    ref_doc.save(referral)
    ref_doc.close()

    bundle = discover_month(tmp_path, "beneficiario_a", 2025, 10)
    assert len(bundle.invoices) == 1
    assert bundle.invoices[0].number == "4108"
    assert len(bundle.pix_receipts) == 1

    beneficiary = DEFAULT_BENEFICIARIES["beneficiario_a"]
    draft = build_draft(tmp_path, beneficiary, [(2025, 10)])
    assert draft.invoice_number_for_form == "4108"
    assert len(draft.sessions) == 2
    assert draft.referral is not None
    assert "Encaminhamento" in draft.referral.path.name

    assert parse_invoice_text(text).total_cents == 30000


def test_build_draft_dedupes_overlapping_invoice_dates(tmp_path: Path):
    text = (
        "Número da Nota\n00000001\n"
        "Data e Hora de Emissão\n01/04/2026 10:00:00\n"
        "PRESTADOR DE SERVIÇOS\nCPF/CNPJ: 00.000.000/0001-00\n"
        "Nome/Razão Social: CLINICA EXEMPLO LTDA\n"
        "TOMADOR DE SERVIÇOS\n"
        "Datas dos atendimentos:\n"
        "11 de Março de 2026 25 de Março de 2026 "
        "08 de Abril de 2026 22 de Abril de 2026\n"
        "VALOR TOTAL DO SERVIÇO = R$ 600,00\n"
    )
    for month in (3, 4):
        month_dir = tmp_path / "BeneficiarioA" / "2026" / f"{month:02d}"
        month_dir.mkdir(parents=True)
        _write_invoice_pdf(month_dir / f"BeneficiarioA 2026-{month:02d}.pdf", text)
        (month_dir / "comprovante.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    year_dir = tmp_path / "BeneficiarioA" / "2026"
    referral = year_dir / "Encaminhamento.pdf"
    ref_doc = fitz.open()
    page = ref_doc.new_page()
    page.insert_text((50, 50), "Encaminhamento")
    ref_doc.save(referral)
    ref_doc.close()

    beneficiary = DEFAULT_BENEFICIARIES["beneficiario_a"]
    draft = build_draft(tmp_path, beneficiary, [(2026, 3), (2026, 4)])
    dates = [s.date.isoformat() for s in draft.sessions]
    assert dates == [
        "2026-03-11",
        "2026-03-25",
        "2026-04-08",
        "2026-04-22",
    ]
    assert all(s.value_cents == 15000 for s in draft.sessions)
