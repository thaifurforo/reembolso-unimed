# Reembolso Unimed CNU — Design Spec

**Date:** 2026-11-25  
**Status:** Approved

## Goal

Local app that prepares and submits psychology reimbursement requests on the Central Nacional Unimed (CNU) beneficiary portal for two configurable beneficiaries, with human review before fill and before final confirm.

Portal URL: https://beneficiario.unimedcnu.coop.br/group/guest/servicos/minhas-financas/solicitacao-de-reembolso

## Decisions

| Topic | Choice |
| --- | --- |
| Stack | Python + Streamlit + Playwright + PyMuPDF + SQLite |
| Document source | Local filesystem (Google Drive out of MVP) |
| Folder layout | `{root}/{Pessoa}/{Ano}/{Mes}/` for NF + Pix; referral = newest PDF under `{root}/{Pessoa}/{Ano}/` |
| Session value | Invoice total ÷ number of attendance dates on that invoice |
| Attachments | NF → Nota Fiscal **and** Recibo; Pix → Desembolso; referral → Pedido/Relatório Médico |
| Invoice number field | Only the **most recent** NF number; older NFs attached only |
| Login | Credentials in `.env`; pause for manual intervention on 2FA/captcha |
| Council data | Per-psychologist data in gitignored `providers.local.json` |
| Bank account | Select already-saved Nubank account on the portal |
| Approvals | (1) Approve preview → fill/attach; (2) Send in app → confirm on CNU |
| History duplicates | Warn + require explicit “Confirm resubmit”; soft gate, not hard block |
| Multi-month | One request can aggregate sessions and files from multiple months for the same beneficiary |

## Architecture

```text
Local FS → Discover → Parse NF/Pix → Validate → Streamlit preview
    → Playwright fill/attach → Wait for 2nd Send → Confirm CNU → SQLite history
```

### Modules

- `config/` — docs root, beneficiaries from local providers file, env loading
- `docs/` — file discovery + PDF parsers
- `validate/` — totals, Pix match, resubmit awareness
- `ui/` — Streamlit (beneficiary, multi-month, preview, two action buttons)
- `portal/` — Playwright automation for CNU form
- `history/` — SQLite records (invoice numbers, dates, amounts, protocol, resubmits)

## Data flow

1. User selects beneficiary + one or more months.
2. App finds NF(s) and Pix file(s) per month and the newest referral for that person.
3. Parsers extract (no AI): dates, total, NF number, provider CNPJ/name, patient; session value = total / date count.
4. Preview lists aggregated sessions, files, validation flags; if any NF is already in history, show **Confirm resubmit**.
5. **Approve preview** logs in, selects beneficiary, fills Avaliação/Terapias · Psicólogo, adds all sessions, multi-file uploads, provider + latest NF number, selects saved bank account — does **not** confirm.
6. **Send** accepts terms / confirms on CNU, captures protocol, writes history.

## Form mapping (CNU)

- Procedure type: Avaliação/Terapias
- Specialty: Psicólogo
- Quantity / session date / session value: one row per attendance date
- Número da Nota Fiscal: most recent NF among selected months
- Files as above (multi-file when multiple months)

## Error handling

- Login / 2FA / captcha → pause for user
- Missing docs, failed parse, amount mismatches → block Approve preview
- Historical NF without Confirm resubmit → block Approve preview
- Broken portal selectors → fail with screenshot + clear message

## Out of MVP

Google Drive API, OCR/AI parsing, mobile app, procedure types other than Avaliação/Terapias · Psicologia.

## Example fixtures (reference)

- Invoice with 2 sessions / R$ 300,00 (placeholder clinic / Beneficiario A, Oct 2025)
- Medical referral PDF for Beneficiario A (24 sessions, 2025-04-22)
- Pix receipt fixture and CNU form screenshots under workspace `assets/` (local only)
