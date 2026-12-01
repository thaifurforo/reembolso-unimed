from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pymupdf as fitz

from reembolso.models import InvoiceData, SessionLine

MONTHS_PT = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "março": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}

ATTENDANCE_DATE_RE = re.compile(
    r"(\d{1,2})\s+de\s+([A-Za-zçÇ]+)\s+de\s+(\d{4})",
    re.IGNORECASE,
)
# "Número" often comes out of PDFs mangled (Nmero / N�mero) when glyphs break.
NF_HEADER_RE = re.compile(r"N.{0,3}mero\s+da\s+Nota", re.IGNORECASE)
NF_NUMBER_ALT_RE = re.compile(r"\bNFS?-?e?\s*n[ºo°.]?\s*(\d+)", re.IGNORECASE)
NF_BARE_NUMBER_RE = re.compile(r"^\d{4,8}$")
TOTAL_RE = re.compile(
    r"VALOR TOTAL(?: DO SERVI[CÇ]O)?\s*=?\s*R\$\s*([\d.]+,\d{2})",
    re.IGNORECASE,
)
ISSUE_DATE_RE = re.compile(
    r"Data e Hora de Emiss[aã]o\s*\n?\s*(\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)
CNPJ_RE = re.compile(r"CPF/CNPJ:\s*([\d./-]+)")
PROVIDER_NAME_RE = re.compile(
    r"Nome/Raz[aã]o Social:\s*([^\n]+)",
    re.IGNORECASE,
)
PATIENT_RE = re.compile(
    r"presen[cç]a d[ao] paciente\s+([^(]+)\s*\(",
    re.IGNORECASE,
)
TOMADOR_NAME_RE = re.compile(
    r"TOMADOR DE SERVI[CÇ]OS[\s\S]*?Nome/Raz[aã]o Social:\s*([^\n]+?)(?:\s+CPF/CNPJ:)",
    re.IGNORECASE,
)


def _parse_money_brl(raw: str) -> int:
    cleaned = raw.replace(".", "").replace(",", ".")
    return int(round(float(cleaned) * 100))


def _parse_pt_date(day: str, month_name: str, year: str) -> date:
    key = month_name.lower().replace("ç", "c")
    # keep original for março lookup too
    month = MONTHS_PT.get(month_name.lower()) or MONTHS_PT.get(key)
    if not month:
        raise ValueError(f"Unknown month name: {month_name}")
    return date(int(year), month, int(day))


def _equal_split_sessions(
    dates: list[date], total_cents: int, invoice_number: str
) -> list[SessionLine]:
    if not dates:
        return []
    n = len(dates)
    base = total_cents // n
    remainder = total_cents % n
    sessions: list[SessionLine] = []
    for i, d in enumerate(sorted(dates)):
        cents = base + (1 if i < remainder else 0)
        sessions.append(
            SessionLine(date=d, value_cents=cents, source_invoice_number=invoice_number)
        )
    return sessions


def _extract_invoice_number(text: str) -> str:
    header = NF_HEADER_RE.search(text)
    if header:
        # São Paulo NFS-e often prints labels first, then values in a later block:
        # Número da Nota / Data / Código … then "00004108" on its own line.
        window = text[header.end() : header.end() + 500]
        for line in window.splitlines():
            candidate = line.strip()
            if NF_BARE_NUMBER_RE.fullmatch(candidate):
                return candidate.lstrip("0") or candidate
        loose = re.search(r"\b(\d{4,8})\b", window)
        if loose:
            return loose.group(1).lstrip("0") or loose.group(1)

    alt = NF_NUMBER_ALT_RE.search(text)
    if alt:
        return alt.group(1).lstrip("0") or alt.group(1)

    raise ValueError("Could not find invoice number")


def parse_invoice_text(text: str, source_path: Path | None = None) -> InvoiceData:
    number = _extract_invoice_number(text)

    total_match = TOTAL_RE.search(text)
    if not total_match:
        raise ValueError("Could not find invoice total")
    total_cents = _parse_money_brl(total_match.group(1))

    issue_date = None
    issue_match = ISSUE_DATE_RE.search(text)
    if issue_match:
        issue_date = datetime.strptime(issue_match.group(1), "%d/%m/%Y").date()

    attendance_dates = [
        _parse_pt_date(d, m, y) for d, m, y in ATTENDANCE_DATE_RE.findall(text)
    ]
    # Deduplicate while preserving order
    seen: set[date] = set()
    unique_dates: list[date] = []
    for d in attendance_dates:
        if d not in seen:
            seen.add(d)
            unique_dates.append(d)

    provider_cnpj = ""
    cnpj_match = CNPJ_RE.search(text)
    if cnpj_match:
        provider_cnpj = re.sub(r"\D", "", cnpj_match.group(1))

    provider_name = ""
    # Prefer prestador block (first Nome/Razão Social after PRESTADOR)
    prestador_block = re.search(
        r"PRESTADOR DE SERVI[CÇ]OS([\s\S]*?)TOMADOR DE SERVI[CÇ]OS",
        text,
        re.IGNORECASE,
    )
    if prestador_block:
        name_match = PROVIDER_NAME_RE.search(prestador_block.group(1))
        if name_match:
            provider_name = name_match.group(1).strip()

    patient_name = ""
    patient_match = PATIENT_RE.search(text) or TOMADOR_NAME_RE.search(text)
    if patient_match:
        patient_name = patient_match.group(1).strip()

    sessions = _equal_split_sessions(unique_dates, total_cents, number)

    return InvoiceData(
        number=number,
        issue_date=issue_date,
        total_cents=total_cents,
        patient_name=patient_name,
        provider_name=provider_name,
        provider_cnpj=provider_cnpj,
        attendance_dates=unique_dates,
        sessions=sessions,
        source_path=source_path,
    )


def parse_invoice_pdf(path: Path) -> InvoiceData:
    doc = fitz.open(path)
    try:
        text = "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()
    return parse_invoice_text(text, source_path=path)


def filter_invoice_to_month(invoice: InvoiceData, year: int, month: int) -> InvoiceData:
    """Keep only sessions in ``year/month``.

    Values stay based on the original equal split across *all* dates listed on the
    NF (so a R$600 NF with 4 dates stays R$150/session even if this month has 2).
    """
    sessions = [s for s in invoice.sessions if s.date.year == year and s.date.month == month]
    attendance = [d for d in invoice.attendance_dates if d.year == year and d.month == month]
    return InvoiceData(
        number=invoice.number,
        issue_date=invoice.issue_date,
        total_cents=sum(s.value_cents for s in sessions),
        patient_name=invoice.patient_name,
        provider_name=invoice.provider_name,
        provider_cnpj=invoice.provider_cnpj,
        attendance_dates=attendance,
        sessions=sessions,
        source_path=invoice.source_path,
    )
