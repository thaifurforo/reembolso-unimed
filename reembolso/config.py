from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from reembolso.models import Beneficiary, ProviderProfile

# Public placeholders only — real data lives in providers.local.json (gitignored).
PLACEHOLDER_PROVIDER_A = ProviderProfile(
    legal_name="CLINICA EXEMPLO LTDA",
    cnpj="00000000000000",
    professional_name="Profissional Exemplo",
    conselho="CRP",
    conselho_numero="00/000000",
    conselho_uf="SP",
    cep="00000000",
    endereco="RUA EXEMPLO",
    numero="0",
    complemento="",
    bairro="CENTRO",
    municipio="Sao Paulo",
    uf="SP",
)

PLACEHOLDER_PROVIDER_B = ProviderProfile(
    legal_name="CLINICA EXEMPLO 2 LTDA",
    cnpj="11111111000111",
    professional_name="Profissional Exemplo 2",
    conselho="CRP",
    conselho_numero="00/111111",
    conselho_uf="SP",
    cep="11111111",
    endereco="AV EXEMPLO",
    numero="1",
    complemento="SALA 1",
    bairro="BAIRRO",
    municipio="Sao Paulo",
    uf="SP",
)

DEFAULT_BENEFICIARIES: dict[str, Beneficiary] = {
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


def _digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def _provider_from_dict(data: dict) -> ProviderProfile:
    return ProviderProfile(
        legal_name=data["legal_name"],
        cnpj=_digits(data["cnpj"]) or data["cnpj"],
        professional_name=data["professional_name"],
        conselho=data["conselho"],
        conselho_numero=data["conselho_numero"],
        conselho_uf=data["conselho_uf"],
        cep=_digits(data.get("cep", "")),
        endereco=data.get("endereco", ""),
        numero=data.get("numero", ""),
        complemento=data.get("complemento", ""),
        bairro=data.get("bairro", ""),
        municipio=data.get("municipio", ""),
        uf=data.get("uf", ""),
    )


def _beneficiary_from_dict(key: str, data: dict) -> Beneficiary:
    folder = data["folder_name"]
    return Beneficiary(
        key=data.get("key", key),
        display_name=data["display_name"],
        folder_name=folder,
        portal_label=data["portal_label"],
        provider=_provider_from_dict(data["provider"]),
        sheet_tab=data.get("sheet_tab", folder),
    )


def load_beneficiaries(path: Path | None = None) -> dict[str, Beneficiary]:
    """Load beneficiaries from a JSON file when present.

    Resolution order:
    1. Explicit ``path`` argument
    2. ``PROVIDERS_FILE`` env (empty string forces placeholders; no fallback)
    3. ``providers.local.json`` in the working directory
    4. Built-in public placeholders
    """
    if path is not None:
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            return {
                key: _beneficiary_from_dict(key, value) for key, value in raw.items()
            }
        return dict(DEFAULT_BENEFICIARIES)

    if "PROVIDERS_FILE" in os.environ:
        env_path = os.environ["PROVIDERS_FILE"].strip()
        if not env_path:
            return dict(DEFAULT_BENEFICIARIES)
        candidate = Path(env_path)
        if candidate.is_file():
            raw = json.loads(candidate.read_text(encoding="utf-8"))
            return {
                key: _beneficiary_from_dict(key, value) for key, value in raw.items()
            }
        return dict(DEFAULT_BENEFICIARIES)

    local = Path("providers.local.json")
    if local.is_file():
        raw = json.loads(local.read_text(encoding="utf-8"))
        return {key: _beneficiary_from_dict(key, value) for key, value in raw.items()}
    return dict(DEFAULT_BENEFICIARIES)


def refresh_default_beneficiaries() -> dict[str, Beneficiary]:
    global DEFAULT_BENEFICIARIES
    DEFAULT_BENEFICIARIES = load_beneficiaries()
    return DEFAULT_BENEFICIARIES


@dataclass(frozen=True)
class AppConfig:
    docs_root: Path
    cnu_user: str
    cnu_password: str
    cnu_headless: bool
    history_db: Path
    screenshots_dir: Path
    beneficiaries: dict[str, Beneficiary]
    spreadsheet_id: str
    google_credentials: Path
    google_token: Path
    sheets_enabled: bool
    portal_url: str = (
        "https://beneficiario.unimedcnu.coop.br/group/guest/servicos/"
        "minhas-financas/solicitacao-de-reembolso"
    )
    login_url: str = "https://beneficiario.unimedcnu.coop.br/home"
    home_url: str = "https://beneficiario.unimedcnu.coop.br/home"
    ciam_host: str = "login.unimedcnu.coop.br"

    @classmethod
    def load(cls, env_file: str | None = ".env") -> AppConfig:
        if env_file:
            load_dotenv(env_file)

        docs_root = Path(os.environ.get("DOCS_ROOT", "sample-docs"))
        history_db = Path(os.environ.get("HISTORY_DB", "data/history.db"))
        screenshots_dir = Path(os.environ.get("SCREENSHOTS_DIR", "data/screenshots"))
        headless = os.environ.get("CNU_HEADLESS", "false").lower() in {
            "1",
            "true",
            "yes",
        }
        sheets_enabled = os.environ.get("SHEETS_ENABLED", "true").lower() in {
            "1",
            "true",
            "yes",
        }

        beneficiaries = load_beneficiaries()
        refresh_default_beneficiaries()

        return cls(
            docs_root=docs_root,
            cnu_user=os.environ.get("CNU_USER", ""),
            cnu_password=os.environ.get("CNU_PASSWORD", ""),
            cnu_headless=headless,
            history_db=history_db,
            screenshots_dir=screenshots_dir,
            beneficiaries=beneficiaries,
            spreadsheet_id=os.environ.get("SPREADSHEET_ID", ""),
            google_credentials=Path(
                os.environ.get("GOOGLE_CREDENTIALS", "credentials.json")
            ),
            google_token=Path(os.environ.get("GOOGLE_TOKEN", "data/google_token.json")),
            sheets_enabled=sheets_enabled,
        )
