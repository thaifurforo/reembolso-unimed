from __future__ import annotations

import pytest

from reembolso.config import (
    Beneficiary,
    PLACEHOLDER_PROVIDER_A,
    PLACEHOLDER_PROVIDER_B,
)

# Rebuild each test so a prior AppConfig.load cannot leak local PII into globals.
_PLACEHOLDERS = {
    "beneficiario_a": Beneficiary(
        key="beneficiario_a",
        display_name="Beneficiario A",
        folder_name="BeneficiarioA",
        portal_label="BENEFICIARIO A",
        provider=PLACEHOLDER_PROVIDER_A,
        sheet_tab="BeneficiarioA",
    ),
    "beneficiario_b": Beneficiary(
        key="beneficiario_b",
        display_name="Beneficiario B",
        folder_name="BeneficiarioB",
        portal_label="BENEFICIARIO B",
        provider=PLACEHOLDER_PROVIDER_B,
        sheet_tab="BeneficiarioB",
    ),
}


@pytest.fixture(autouse=True)
def _force_placeholder_beneficiaries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests on public placeholders; never load providers.local.json."""
    monkeypatch.setenv("PROVIDERS_FILE", "")
    monkeypatch.setattr(
        "reembolso.config.DEFAULT_BENEFICIARIES",
        dict(_PLACEHOLDERS),
        raising=False,
    )
