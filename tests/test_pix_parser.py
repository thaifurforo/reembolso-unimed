from datetime import date
from pathlib import Path

from reembolso.docs.pix_parser import parse_pix_file, parse_pix_text

FIXTURE = Path(__file__).parent / "fixtures" / "sample_pix.txt"


def test_parse_pix_text():
    text = FIXTURE.read_text(encoding="utf-8")
    pix = parse_pix_text(text)
    assert pix.amount_cents == 30000
    assert pix.transferred_at == date(2025, 11, 4)
    assert "Clinica Exemplo" in pix.destination_name


def test_image_pix_has_unknown_amount(tmp_path):
    image = tmp_path / "comprovante.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    pix = parse_pix_file(image)
    assert pix.amount_cents == -1
    assert pix.source_path == image
