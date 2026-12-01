# Unimed CNU Reembolso Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local Python app that discovers psychology reimbursement docs on disk, previews a CNU submission (multi-month), fills the portal with Playwright, and confirms only after a second user click.

**Architecture:** Package `reembolso` with config, document discovery/parsers, validation, SQLite history, Streamlit UI, and Playwright portal automation. Deterministic PDF text parsing (no AI). Human double-approval gate before final CNU confirm.

**Tech Stack:** Python 3.11+, Streamlit, Playwright, PyMuPDF (`fitz`), pytest, python-dotenv, SQLite

## Global Constraints

- Spec: `docs/superpowers/specs/2026-11-25-unimed-reembolso-design.md`
- Docs root configurable; default path pattern `{root}/{Pessoa}/{Ano}/{Mes}/`
- Session value = invoice total / attendance date count (per invoice)
- NF → Nota Fiscal and Recibo; Pix → Desembolso; referral → Pedido/Relatório Médico
- Invoice number field = most recent NF only
- Soft duplicate: require explicit resubmit confirmation
- Secrets only in `.env` (gitignored)
- Out of MVP: Drive API, OCR/AI, non-psychology procedures

## File structure

```text
reembolso/
  __init__.py
  config.py
  models.py
  docs/
    discover.py
    invoice_parser.py
    pix_parser.py
  validate.py
  history.py
  portal/
    cnu.py
  ui/
    app.py
tests/
  fixtures/   # copied or referenced sample texts
  test_invoice_parser.py
  test_validate.py
  test_discover.py
  test_history.py
.env.example
requirements.txt
README.md
pyproject.toml  # optional; requirements.txt is enough
```

---

### Task 1: Project scaffold + domain models

**Files:**
- Create: `requirements.txt`, `.env.example`, `.gitignore`, `README.md`
- Create: `reembolso/__init__.py`, `reembolso/models.py`, `reembolso/config.py`
- Test: `tests/test_models_config.py`

**Interfaces:**
- Produces: `Beneficiary`, `ProviderProfile`, `SessionLine`, `InvoiceData`, `PixData`, `ReferralDoc`, `MonthBundle`, `ReimbursementDraft`, `AppConfig.load()`

- [ ] **Step 1: Write failing config/model tests**

```python
from pathlib import Path
from reembolso.config import AppConfig
from reembolso.models import SessionLine

def test_session_line_value():
    s = SessionLine(date="2025-10-08", value_cents=15000)
    assert s.value_cents == 15000

def test_load_config_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCS_ROOT", str(tmp_path))
    monkeypatch.setenv("CNU_USER", "user")
    monkeypatch.setenv("CNU_PASSWORD", "pass")
    cfg = AppConfig.load()
    assert cfg.docs_root == tmp_path
```

- [ ] **Step 2: Implement models + config + scaffold files**
- [ ] **Step 3: Run pytest for this task — expect PASS**
- [ ] **Step 4: Commit** `chore: scaffold project models and config`

---

### Task 2: Invoice + Pix parsers

**Files:**
- Create: `reembolso/docs/invoice_parser.py`, `reembolso/docs/pix_parser.py`
- Create: `tests/fixtures/sample_invoice.txt` (text extracted from Oct 2025 NF)
- Test: `tests/test_invoice_parser.py`, `tests/test_pix_parser.py`

**Interfaces:**
- Produces: `parse_invoice_text(text) -> InvoiceData`, `parse_invoice_pdf(path) -> InvoiceData`, `parse_pix_text(text) -> PixData`, `parse_pix_file(path) -> PixData`
- `InvoiceData.sessions: list[SessionLine]` with equal split of total

- [ ] **Step 1: Write failing parser tests** using fixture text with dates 08/22 Oct 2025, total R$ 300,00, NF 00004108
- [ ] **Step 2: Implement parsers with PyMuPDF for PDF; regex for Portuguese date lines and totals**
- [ ] **Step 3: pytest PASS**
- [ ] **Step 4: Commit** `feat: parse NFS-e and Pix receipt text`

---

### Task 3: Document discovery

**Files:**
- Create: `reembolso/docs/discover.py`, `reembolso/docs/__init__.py`
- Test: `tests/test_discover.py`

**Interfaces:**
- Produces: `discover_month(docs_root, person, year, month) -> MonthBundle`, `discover_referral(docs_root, person, year) -> ReferralDoc`, `build_draft(docs_root, person, months) -> ReimbursementDraft`

- [ ] **Step 1: Failing tests with temp directory tree BeneficiarioA/2025/10/**
- [ ] **Step 2: Implement classification by filename keywords + content sniff**
- [ ] **Step 3: pytest PASS; commit** `feat: discover local month documents and referral`

---

### Task 4: Validation + SQLite history

**Files:**
- Create: `reembolso/validate.py`, `reembolso/history.py`
- Test: `tests/test_validate.py`, `tests/test_history.py`

**Interfaces:**
- Produces: `validate_draft(draft, history, *, confirm_resubmit: bool) -> list[ValidationIssue]`
- Produces: `HistoryStore` with `has_invoice(number)`, `record_submission(...)`, `list_recent()`

- [ ] **Step 1: Tests for amount mismatch, missing docs, soft duplicate requiring confirm_resubmit**
- [ ] **Step 2: Implement validate + HistoryStore (SQLite file under `data/history.db`)**
- [ ] **Step 3: pytest PASS; commit** `feat: validate drafts and persist submission history`

---

### Task 5: Streamlit preview UI

**Files:**
- Create: `reembolso/ui/app.py`
- Modify: `README.md` with `streamlit run reembolso/ui/app.py`

**Interfaces:**
- Consumes: `AppConfig`, `build_draft`, `validate_draft`, `HistoryStore`
- UI: beneficiary select, multi-month multiselect, preview table, confirm-resubmit checkbox, buttons **Aprovar prévia** and **Enviar**

- [ ] **Step 1: Implement Streamlit pages wiring draft build + validation display**
- [ ] **Step 2: Wire button state machine: idle → filled (after approve) → submitted (after send)**
- [ ] **Step 3: Manual smoke: run app against fixture tree; commit** `feat: streamlit preview with double approval gates`

---

### Task 6: Playwright CNU portal automation

**Files:**
- Create: `reembolso/portal/__init__.py`, `reembolso/portal/cnu.py`
- Modify: `reembolso/ui/app.py` to call portal on approve/send

**Interfaces:**
- Produces: `CnuPortal` with `login()`, `select_beneficiary(name)`, `fill_draft(draft)`, `confirm_submission() -> str` (protocol)
- On selector failure: save screenshot under `data/screenshots/` and raise `PortalError`

- [ ] **Step 1: Implement login + navigate to solicitação-de-reembolso**
- [ ] **Step 2: Implement fill Avaliação/Terapias, sessions, uploads, provider, saved bank account**
- [ ] **Step 3: Split fill vs confirm to match double approval**
- [ ] **Step 4: Wire UI; document manual portal smoke in README; commit** `feat: automate CNU reimbursement form with Playwright`

---

### Task 7: End-to-end polish

**Files:**
- Modify: README, `.env.example`, `providers.example.json` placeholders
- Ensure `data/` and `providers.local.json` gitignored

- [ ] **Step 1: Ship public placeholders + example providers file**
- [ ] **Step 2: Full pytest suite green**
- [ ] **Step 3: Commit** `chore: finalize README and provider config defaults`

## Spec coverage checklist

- Local FS multi-person/month discovery — Tasks 3
- Equal session split — Task 2
- Attachment mapping + latest NF number — Tasks 2–6
- Soft resubmit — Task 4–5
- Double approval — Tasks 5–6
- SQLite history — Task 4
- `.env` login + 2FA pause — Task 6
- Out of MVP exclusions respected — no Drive/OCR tasks
