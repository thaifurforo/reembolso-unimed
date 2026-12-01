from __future__ import annotations

import re
from pathlib import Path

import pymupdf as fitz

from reembolso.config import load_beneficiaries
from reembolso.docs.invoice_parser import filter_invoice_to_month, parse_invoice_pdf
from reembolso.docs.pix_parser import parse_pix_file
from reembolso.models import (
    Beneficiary,
    MonthBundle,
    ReferralDoc,
    ReimbursementDraft,
    SessionLine,
)

DOC_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}

INVOICE_NAME_HINTS = ("nota", "nf", "nfs-e", "nfse")
PIX_NAME_HINTS = ("comprovante", "pix", "transferencia", "transferência")
REFERRAL_NAME_HINTS = ("encaminhamento", "pedido", "relatorio", "relatório")


def _month_folder(docs_root: Path, folder_name: str, year: int, month: int) -> Path:
    # Support both zero-padded and bare month folders: 10 or 10
    candidates = [
        docs_root / folder_name / str(year) / f"{month:02d}",
        docs_root / folder_name / str(year) / str(month),
    ]
    for path in candidates:
        if path.is_dir():
            return path
    return candidates[0]


def _sniff_text(path: Path, limit: int = 2000) -> str:
    if path.suffix.lower() != ".pdf":
        return ""
    try:
        doc = fitz.open(path)
        try:
            return "\n".join(page.get_text() for page in doc)[:limit]
        finally:
            doc.close()
    except Exception:
        return ""


def _classify(path: Path) -> str:
    name = path.name.lower()
    text = _sniff_text(path).lower()

    if any(h in name for h in REFERRAL_NAME_HINTS) or "encaminhamento" in text:
        return "referral"
    if any(h in name for h in PIX_NAME_HINTS) or "comprovante de transfer" in text:
        return "pix"
    if "nota fiscal" in text or "nfs-e" in text or "valor total do servi" in text:
        return "invoice"
    if any(h in name for h in INVOICE_NAME_HINTS) and path.suffix.lower() == ".pdf":
        # Person-named PDFs in month folders are usually invoices
        if not any(h in name for h in PIX_NAME_HINTS + REFERRAL_NAME_HINTS):
            return "invoice"
    if path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
        return "pix"
    return "unknown"


def discover_month(
    docs_root: Path, person_key: str, year: int, month: int
) -> MonthBundle:
    beneficiary = load_beneficiaries()[person_key]
    folder = _month_folder(docs_root, beneficiary.folder_name, year, month)
    bundle = MonthBundle(
        person_key=person_key,
        year=year,
        month=month,
        folder=folder if folder.is_dir() else None,
    )
    if not folder.is_dir():
        return bundle

    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix.lower() not in DOC_EXTENSIONS:
            continue
        kind = _classify(path)
        if kind == "invoice":
            try:
                invoice = filter_invoice_to_month(
                    parse_invoice_pdf(path), year, month
                )
                if invoice.sessions:
                    bundle.invoices.append(invoice)
            except Exception:
                continue
        elif kind == "pix":
            bundle.pix_receipts.append(parse_pix_file(path))

    return bundle


def discover_referral(
    docs_root: Path, person_key: str, year: int | None = None
) -> ReferralDoc | None:
    beneficiary = load_beneficiaries()[person_key]
    search_roots: list[Path] = []
    person_root = docs_root / beneficiary.folder_name
    if year is not None:
        search_roots.append(person_root / str(year))
    search_roots.append(person_root)

    candidates: list[Path] = []
    for root in search_roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() != ".pdf":
                continue
            # Prefer files in year folder, not deep inside month subfolders for name match
            if _classify(path) == "referral" or any(
                h in path.name.lower() for h in REFERRAL_NAME_HINTS
            ):
                candidates.append(path)

    if not candidates:
        return None

    newest = max(candidates, key=lambda p: p.stat().st_mtime)
    patient = ""
    text = _sniff_text(newest)
    m = re.search(r"Paciente:\s*\n?\s*([^\n]+)", text, re.IGNORECASE)
    if m:
        patient = m.group(1).strip()
    return ReferralDoc(path=newest, patient_name=patient)


def build_draft(
    docs_root: Path,
    beneficiary: Beneficiary,
    months: list[tuple[int, int]],
) -> ReimbursementDraft:
    invoices = []
    pix_receipts = []
    for year, month in months:
        bundle = discover_month(docs_root, beneficiary.key, year, month)
        invoices.extend(bundle.invoices)
        pix_receipts.extend(bundle.pix_receipts)

    years = sorted({y for y, _ in months})
    referral = None
    for year in reversed(years):
        referral = discover_referral(docs_root, beneficiary.key, year)
        if referral:
            break
    if referral is None:
        referral = discover_referral(docs_root, beneficiary.key, None)

    # Deduplicate identical NFs that appear in more than one month folder.
    unique_invoices = []
    seen_invoice_keys: set[tuple] = set()
    for inv in invoices:
        content_key = (
            inv.number,
            tuple(sorted(d.isoformat() for d in inv.attendance_dates)),
            tuple(sorted((s.date.isoformat(), s.value_cents) for s in inv.sessions)),
        )
        if content_key in seen_invoice_keys:
            continue
        seen_invoice_keys.add(content_key)
        unique_invoices.append(inv)

    sessions_by_date: dict = {}
    for inv in unique_invoices:
        for session in inv.sessions:
            # One portal row per calendar day; keep first value if duplicated.
            sessions_by_date.setdefault(session.date, session)

    sessions: list[SessionLine] = sorted(
        sessions_by_date.values(), key=lambda s: s.date
    )

    return ReimbursementDraft(
        beneficiary=beneficiary,
        months=list(months),
        invoices=unique_invoices,
        pix_receipts=pix_receipts,
        referral=referral,
        sessions=sessions,
    )
