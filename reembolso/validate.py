from __future__ import annotations

from reembolso.history import HistoryStore
from reembolso.models import ReimbursementDraft, ValidationIssue


def validate_draft(
    draft: ReimbursementDraft,
    history: HistoryStore,
    *,
    confirm_resubmit: bool = False,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if not draft.invoices:
        issues.append(
            ValidationIssue(
                code="missing_invoice",
                message="Nenhuma nota fiscal encontrada para os meses selecionados.",
            )
        )

    if not draft.pix_receipts:
        issues.append(
            ValidationIssue(
                code="missing_pix",
                message="Nenhum comprovante Pix encontrado para os meses selecionados.",
            )
        )

    if draft.referral is None:
        issues.append(
            ValidationIssue(
                code="missing_referral",
                message="Encaminhamento médico mais recente não encontrado.",
            )
        )

    if not draft.sessions:
        issues.append(
            ValidationIssue(
                code="missing_sessions",
                message="Nenhuma data de sessão extraída das notas fiscais.",
            )
        )

    invoice_total = sum(inv.total_cents for inv in draft.invoices)
    parsed_pix = [p for p in draft.pix_receipts if p.amount_cents >= 0]
    if parsed_pix:
        pix_total = sum(p.amount_cents for p in parsed_pix)
        if pix_total != invoice_total:
            issues.append(
                ValidationIssue(
                    code="amount_mismatch",
                    message=(
                        f"Soma das NFs (R$ {invoice_total/100:.2f}) difere da soma "
                        f"dos Pix parseados (R$ {pix_total/100:.2f})."
                    ),
                )
            )
    elif draft.pix_receipts:
        issues.append(
            ValidationIssue(
                code="pix_amount_unknown",
                message=(
                    "Comprovante Pix é imagem (sem OCR); valor não conferido "
                    "automaticamente — confira na prévia."
                ),
                blocking=False,
            )
        )

    known = [
        inv.number
        for inv in draft.invoices
        if history.has_invoice(inv.number, beneficiary_key=draft.beneficiary.key)
    ]
    if known and not confirm_resubmit:
        issues.append(
            ValidationIssue(
                code="already_submitted",
                message=(
                    "NF(s) já constam no histórico: "
                    + ", ".join(known)
                    + ". Marque “Confirmar reenvio” para continuar."
                ),
            )
        )
    elif known and confirm_resubmit:
        issues.append(
            ValidationIssue(
                code="resubmit_confirmed",
                message="Reenvio confirmado para NF(s): " + ", ".join(known),
                blocking=False,
            )
        )

    return issues


def blocking_issues(issues: list[ValidationIssue]) -> list[ValidationIssue]:
    return [i for i in issues if i.blocking]
