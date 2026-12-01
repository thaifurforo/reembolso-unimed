from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class ProviderProfile:
    """Fixed council/provider data for a psychologist."""

    legal_name: str
    cnpj: str
    professional_name: str
    conselho: str  # e.g. CRP
    conselho_numero: str
    conselho_uf: str
    cep: str = ""
    endereco: str = ""
    numero: str = ""
    complemento: str = ""
    bairro: str = ""
    municipio: str = ""
    uf: str = ""


@dataclass(frozen=True)
class Beneficiary:
    key: str
    display_name: str
    folder_name: str
    portal_label: str
    provider: ProviderProfile
    sheet_tab: str = ""

    def __post_init__(self) -> None:
        if not self.sheet_tab:
            object.__setattr__(self, "sheet_tab", self.folder_name)


@dataclass(frozen=True)
class SessionLine:
    date: date
    value_cents: int
    source_invoice_number: str

    @property
    def value_brl(self) -> float:
        return self.value_cents / 100.0


@dataclass
class InvoiceData:
    number: str
    issue_date: date | None
    total_cents: int
    patient_name: str
    provider_name: str
    provider_cnpj: str
    attendance_dates: list[date]
    sessions: list[SessionLine]
    source_path: Path | None = None

    @property
    def total_brl(self) -> float:
        return self.total_cents / 100.0


@dataclass
class PixData:
    amount_cents: int
    transferred_at: date | None
    destination_name: str
    source_path: Path | None = None

    @property
    def amount_brl(self) -> float:
        return self.amount_cents / 100.0


@dataclass
class ReferralDoc:
    path: Path
    patient_name: str = ""


@dataclass
class MonthBundle:
    person_key: str
    year: int
    month: int
    invoices: list[InvoiceData] = field(default_factory=list)
    pix_receipts: list[PixData] = field(default_factory=list)
    folder: Path | None = None


@dataclass
class ReimbursementDraft:
    beneficiary: Beneficiary
    months: list[tuple[int, int]]
    invoices: list[InvoiceData]
    pix_receipts: list[PixData]
    referral: ReferralDoc | None
    sessions: list[SessionLine]

    @property
    def latest_invoice(self) -> InvoiceData | None:
        if not self.invoices:
            return None
        return max(
            self.invoices,
            key=lambda inv: (
                inv.issue_date or date.min,
                inv.number,
            ),
        )

    @property
    def invoice_number_for_form(self) -> str:
        latest = self.latest_invoice
        return latest.number if latest else ""

    @property
    def total_cents(self) -> int:
        return sum(inv.total_cents for inv in self.invoices)

    @property
    def invoice_paths(self) -> list[Path]:
        return [p.source_path for p in self.invoices if p.source_path]

    @property
    def pix_paths(self) -> list[Path]:
        return [p.source_path for p in self.pix_receipts if p.source_path]


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    blocking: bool = True
