from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pymupdf as fitz

from reembolso.models import PixData

AMOUNT_RE = re.compile(r"R\$\s*([\d.]+,\d{2})")
DATE_RE = re.compile(
    r"(\d{2})\s+([A-Z]{3})\s+(\d{4})",
    re.IGNORECASE,
)
DATE_SLASH_RE = re.compile(r"(\d{2}/\d{2}/\d{4})")
DEST_RE = re.compile(
    r"Destino[\s\S]{0,80}?Nome\s*\n?\s*([^\n]+)",
    re.IGNORECASE,
)

MONTH_ABBR = {
    "jan": 1,
    "fev": 2,
    "mar": 3,
    "abr": 4,
    "mai": 5,
    "jun": 6,
    "jul": 7,
    "ago": 8,
    "set": 9,
    "out": 10,
    "nov": 11,
    "dez": 12,
}

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}


def _parse_money_brl(raw: str) -> int:
    cleaned = raw.replace(".", "").replace(",", ".")
    return int(round(float(cleaned) * 100))


def parse_pix_text(text: str, source_path: Path | None = None) -> PixData:
    amount_match = AMOUNT_RE.search(text)
    if not amount_match:
        raise ValueError("Could not find Pix amount")
    amount_cents = _parse_money_brl(amount_match.group(1))

    transferred_at: date | None = None
    abbr = DATE_RE.search(text)
    if abbr:
        day, mon, year = abbr.groups()
        month = MONTH_ABBR.get(mon.lower()[:3])
        if month:
            transferred_at = date(int(year), month, int(day))
    else:
        slash = DATE_SLASH_RE.search(text)
        if slash:
            transferred_at = datetime.strptime(slash.group(1), "%d/%m/%Y").date()

    destination_name = ""
    dest = DEST_RE.search(text)
    if dest:
        destination_name = dest.group(1).strip()

    return PixData(
        amount_cents=amount_cents,
        transferred_at=transferred_at,
        destination_name=destination_name,
        source_path=source_path,
    )


def parse_pix_file(path: Path) -> PixData:
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        # OCR is out of MVP — keep file for upload; amount unknown (-1).
        return PixData(
            amount_cents=-1,
            transferred_at=None,
            destination_name="",
            source_path=path,
        )

    doc = fitz.open(path)
    try:
        text = "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()

    if not text.strip():
        return PixData(
            amount_cents=-1,
            transferred_at=None,
            destination_name="",
            source_path=path,
        )
    return parse_pix_text(text, source_path=path)
