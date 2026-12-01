from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

# Spreadsheet columns (1-based):
# A Status | B Data | C NF | D Comprovante | E Sessões | F Saldo sessões | G Sessões disponíveis
COL_STATUS = 1
COL_DATA = 2
COL_NF = 3
COL_COMPROVANTE = 4
COL_SESSOES = 5
COL_SALDO = 6

STATUS_AFTER_SUBMIT = "Solicitado"
MARK_OK = "OK"


@dataclass(frozen=True)
class SheetSyncResult:
    updated: list[str]
    created: list[str]
    sheet_title: str


@dataclass(frozen=True)
class PlannedSheetWrite:
    updated_dates: list[str]
    created_dates: list[str]
    data_updates: list[dict]
    append_values: list[list[str | int]]


def plan_session_writes(
    *,
    sheet_title: str,
    rows: list[list[str]],
    session_dates: list[date],
) -> PlannedSheetWrite:
    """Decide updates/appends without calling Google APIs."""
    date_to_row: dict[str, int] = {}
    for idx, row in enumerate(rows[1:], start=2):
        if len(row) < COL_DATA:
            continue
        key = (row[COL_DATA - 1] or "").strip()
        if key:
            date_to_row[key] = idx

    updated: list[str] = []
    created: list[str] = []
    data_updates: list[dict] = []
    append_values: list[list[str | int]] = []

    saldo: int | None = None
    for row in rows[1:]:
        if len(row) < COL_SALDO:
            continue
        raw = (row[COL_SALDO - 1] or "").strip().replace(",", ".")
        if not raw:
            continue
        try:
            saldo = int(float(raw))
        except ValueError:
            continue

    for session_date in sorted(session_dates):
        date_str = session_date.strftime("%d/%m/%Y")
        if date_str in date_to_row:
            row_num = date_to_row[date_str]
            data_updates.append(
                {
                    "range": f"'{sheet_title}'!A{row_num}:D{row_num}",
                    "values": [[STATUS_AFTER_SUBMIT, date_str, MARK_OK, MARK_OK]],
                }
            )
            data_updates.append(
                {
                    "range": f"'{sheet_title}'!E{row_num}",
                    "values": [[1]],
                }
            )
            updated.append(date_str)
        else:
            if saldo is not None:
                saldo = saldo - 1
                new_saldo: str | int = saldo
            else:
                new_saldo = ""
            append_values.append(
                [STATUS_AFTER_SUBMIT, date_str, MARK_OK, MARK_OK, 1, new_saldo, ""]
            )
            created.append(date_str)

    return PlannedSheetWrite(
        updated_dates=updated,
        created_dates=created,
        data_updates=data_updates,
        append_values=append_values,
    )


class ReembolsoSheet:
    """Sync submitted sessions into Controle reembolsos (per-beneficiary tabs)."""

    def __init__(
        self,
        *,
        spreadsheet_id: str,
        credentials_path: Path,
        token_path: Path,
    ) -> None:
        self.spreadsheet_id = spreadsheet_id
        self.credentials_path = credentials_path
        self.token_path = token_path
        self._service = None

    def _credentials(self) -> Credentials:
        creds: Credentials | None = None
        if self.token_path.exists():
            creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not self.credentials_path.exists():
                    raise FileNotFoundError(
                        f"Credencial Google não encontrada: {self.credentials_path}. "
                        "Baixe o OAuth client JSON e configure GOOGLE_CREDENTIALS no .env."
                    )
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.credentials_path), SCOPES
                )
                creds = flow.run_local_server(port=0)
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            self.token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds

    def _sheets(self):
        if self._service is None:
            self._service = build(
                "sheets", "v4", credentials=self._credentials(), cache_discovery=False
            )
        return self._service.spreadsheets()

    @staticmethod
    def tab_for_beneficiary(beneficiary_key: str) -> str:
        from reembolso.config import load_beneficiaries

        beneficiaries = load_beneficiaries()
        try:
            return beneficiaries[beneficiary_key].sheet_tab
        except KeyError as exc:
            raise ValueError(
                f"Beneficiário sem aba na planilha: {beneficiary_key}"
            ) from exc

    def _read_rows(self, sheet_title: str) -> list[list[str]]:
        result = (
            self._sheets()
            .values()
            .get(
                spreadsheetId=self.spreadsheet_id,
                range=f"'{sheet_title}'!A:G",
            )
            .execute()
        )
        return result.get("values", [])

    def mark_sessions_solicitado(
        self,
        *,
        beneficiary_key: str,
        session_dates: list[date],
    ) -> SheetSyncResult:
        sheet_title = self.tab_for_beneficiary(beneficiary_key)
        rows = self._read_rows(sheet_title)
        if not rows:
            raise RuntimeError(f"Aba '{sheet_title}' vazia ou inacessível.")

        plan = plan_session_writes(
            sheet_title=sheet_title,
            rows=rows,
            session_dates=session_dates,
        )

        if plan.data_updates:
            self._sheets().values().batchUpdate(
                spreadsheetId=self.spreadsheet_id,
                body={"valueInputOption": "USER_ENTERED", "data": plan.data_updates},
            ).execute()

        if plan.append_values:
            self._sheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range=f"'{sheet_title}'!A:G",
                valueInputOption="USER_ENTERED",
                insertDataOption="INSERT_ROWS",
                body={"values": plan.append_values},
            ).execute()

        return SheetSyncResult(
            updated=plan.updated_dates,
            created=plan.created_dates,
            sheet_title=sheet_title,
        )
