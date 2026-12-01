from datetime import date
from pathlib import Path

from reembolso.docs.invoice_parser import filter_invoice_to_month, parse_invoice_text

FIXTURE = Path(__file__).parent / "fixtures" / "sample_invoice.txt"


def test_parse_sample_invoice_splits_sessions_equally():
    text = FIXTURE.read_text(encoding="utf-8")
    inv = parse_invoice_text(text)

    assert inv.number == "4108"
    assert inv.total_cents == 30000
    assert inv.provider_cnpj == "00000000000100"
    assert "CLINICA EXEMPLO" in inv.provider_name.upper()
    assert inv.attendance_dates == [date(2025, 10, 8), date(2025, 10, 22)]
    assert len(inv.sessions) == 2
    assert inv.sessions[0].value_cents == 15000
    assert inv.sessions[1].value_cents == 15000
    assert inv.issue_date == date(2025, 11, 19)


def test_extract_invoice_number_when_pdf_layout_splits_labels_and_values():
    text = (
        "NOTA FISCAL ELETRÔNICA DE SERVIÇOS - NFS-e\n"
        "Nmero da Nota\n"
        "Data e Hora de Emissão\n"
        "Código de Verificação\n"
        "20251201u00000000000100\n"
        "RPS Nº 10257 Série 11, emitido em 19/11/2025\n"
        "00004108\n"
        "19/11/2025 18:09:17\n"
        "DEF4-FEBU\n"
        "PRESTADOR DE SERVIÇOS\n"
        "CPF/CNPJ: 00.000.000/0001-00\n"
        "Nome/Razão Social: CLINICA EXEMPLO LTDA\n"
        "TOMADOR DE SERVIÇOS\n"
        "Datas dos atendimentos:\n"
        "08 de Outubro de 2025\n"
        "22 de Outubro de 2025\n"
        "VALOR TOTAL DO SERVIÇO = R$ 300,00\n"
    )
    inv = parse_invoice_text(text)
    assert inv.number == "4108"
    assert inv.attendance_dates == [date(2025, 10, 8), date(2025, 10, 22)]
    assert inv.total_cents == 30000


def test_filter_invoice_to_month_keeps_pro_rata_value():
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
    inv = parse_invoice_text(text)
    assert len(inv.sessions) == 4
    march = filter_invoice_to_month(inv, 2026, 3)
    assert [s.date for s in march.sessions] == [date(2026, 3, 11), date(2026, 3, 25)]
    assert all(s.value_cents == 15000 for s in march.sessions)
    assert march.total_cents == 30000
