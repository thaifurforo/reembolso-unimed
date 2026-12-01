from datetime import date

from reembolso.sheets import (
    MARK_OK,
    STATUS_AFTER_SUBMIT,
    ReembolsoSheet,
    plan_session_writes,
)


def test_tab_for_beneficiary():
    assert ReembolsoSheet.tab_for_beneficiary("beneficiario_a") == "BeneficiarioA"
    assert ReembolsoSheet.tab_for_beneficiary("beneficiario_b") == "BeneficiarioB"


def test_plan_updates_existing_and_creates_missing():
    rows = [
        ["Status", "Data", "NF", "Comprovante", "Sessões", "Saldo sessões", "Sessões disponíveis"],
        ["NF Pendente", "08/10/2025", "", "", "1", "5", ""],
        ["Reembolsado", "01/10/2025", "OK", "OK", "1", "6", ""],
    ]
    plan = plan_session_writes(
        sheet_title="BeneficiarioA",
        rows=rows,
        session_dates=[date(2025, 10, 8), date(2025, 10, 22)],
    )
    assert plan.updated_dates == ["08/10/2025"]
    assert plan.created_dates == ["22/10/2025"]
    assert plan.data_updates[0]["values"] == [
        [STATUS_AFTER_SUBMIT, "08/10/2025", MARK_OK, MARK_OK]
    ]
    assert plan.append_values[0][:5] == [
        STATUS_AFTER_SUBMIT,
        "22/10/2025",
        MARK_OK,
        MARK_OK,
        1,
    ]
    # Last saldo in sheet order is 6 → new row becomes 5
    assert plan.append_values[0][5] == 5


def test_status_constant_is_solicitado():
    assert STATUS_AFTER_SUBMIT == "Solicitado"
