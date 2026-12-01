from __future__ import annotations

from datetime import date

import streamlit as st

from reembolso.config import AppConfig
from reembolso.docs.discover import build_draft
from reembolso.history import HistoryStore
from reembolso.portal.cnu import CnuPortal, PortalError
from reembolso.sheets import ReembolsoSheet
from reembolso.validate import blocking_issues, validate_draft


def _month_options(years_back: int = 3) -> list[tuple[str, int, int]]:
    today = date.today()
    options: list[tuple[str, int, int]] = []
    year, month = today.year, today.month
    for _ in range(years_back * 12):
        label = f"{year}-{month:02d}"
        options.append((label, year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return options


def main() -> None:
    st.set_page_config(page_title="Reembolso Unimed CNU", layout="wide")
    st.title("Reembolso Unimed CNU")
    st.caption("Prévia local → preenchimento Playwright → confirmação manual na app")

    cfg = AppConfig.load()
    history = HistoryStore(cfg.history_db)

    if "portal" not in st.session_state:
        st.session_state.portal = None
    if "phase" not in st.session_state:
        st.session_state.phase = "idle"  # idle | filled | submitted
    if "last_protocol" not in st.session_state:
        st.session_state.last_protocol = ""

    beneficiaries = list(cfg.beneficiaries.values())
    ben_label = st.selectbox(
        "Beneficiário",
        options=beneficiaries,
        format_func=lambda b: b.display_name,
    )

    month_opts = _month_options()
    selected_labels = st.multiselect(
        "Meses",
        options=[label for label, _, _ in month_opts],
        default=[month_opts[0][0]],
    )
    months = [(y, m) for label, y, m in month_opts if label in selected_labels]
    months.sort()

    confirm_resubmit = st.checkbox(
        "Confirmar reenvio (NF já presente no histórico)",
        value=False,
        help="Use se a solicitação anterior falhou e você precisa reenviar.",
    )

    if not months:
        st.warning("Selecione ao menos um mês.")
        return

    draft = build_draft(cfg.docs_root, ben_label, months)
    issues = validate_draft(draft, history, confirm_resubmit=confirm_resubmit)
    blockers = blocking_issues(issues)

    st.subheader("Prévia da solicitação")
    col1, col2, col3 = st.columns(3)
    col1.metric("Sessões", len(draft.sessions))
    col2.metric("Total NFs", f"R$ {draft.total_cents/100:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    col3.metric("Nº NF (formulário)", draft.invoice_number_for_form or "—")

    st.markdown("#### Sessões")
    if draft.sessions:
        st.dataframe(
            [
                {
                    "Data": s.date.strftime("%d/%m/%Y"),
                    "Valor": f"R$ {s.value_brl:.2f}".replace(".", ","),
                    "NF origem": s.source_invoice_number,
                }
                for s in draft.sessions
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Nenhuma sessão encontrada.")

    st.markdown("#### Documentos")
    st.write("**Notas fiscais (Nota Fiscal + Recibo):**")
    for p in draft.invoice_paths:
        st.code(str(p))
    st.write("**Comprovantes Pix (Desembolso):**")
    for p in draft.pix_paths:
        st.code(str(p))
    st.write("**Encaminhamento (Pedido/Relatório Médico):**")
    if draft.referral:
        st.code(str(draft.referral.path))
    else:
        st.code("— não encontrado —")

    st.markdown("#### Prestador (config)")
    prov = ben_label.provider
    st.write(
        f"{prov.legal_name} · CNPJ {prov.cnpj} · {prov.conselho} "
        f"{prov.conselho_numero}/{prov.conselho_uf}"
    )

    st.markdown("#### Validações")
    if not issues:
        st.success("Nenhum problema encontrado.")
    for issue in issues:
        if issue.blocking:
            st.error(f"[{issue.code}] {issue.message}")
        else:
            st.warning(f"[{issue.code}] {issue.message}")

    st.markdown("---")
    st.write(f"**Fase:** `{st.session_state.phase}`")
    if st.session_state.last_protocol:
        st.success(f"Último protocolo: {st.session_state.last_protocol}")

    c1, c2, c3 = st.columns(3)
    approve = c1.button(
        "1) Aprovar prévia (preencher portal)",
        type="primary",
        disabled=bool(blockers) or st.session_state.phase == "submitted",
    )
    send = c2.button(
        "2) Enviar (confirmar no CNU)",
        disabled=st.session_state.phase != "filled",
    )
    reset = c3.button("Resetar sessão")

    if reset:
        portal: CnuPortal | None = st.session_state.portal
        if portal is not None:
            try:
                portal.close()
            except Exception:
                pass
        st.session_state.portal = None
        st.session_state.phase = "idle"
        st.session_state.last_protocol = ""
        st.rerun()

    if approve:
        try:
            portal = CnuPortal(cfg)
            portal.login(beneficiary_label=ben_label.portal_label)
            portal.fill_draft(draft)
            st.session_state.portal = portal
            st.session_state.phase = "filled"
            st.success(
                "Formulário preenchido e anexos enviados. "
                "Revise no navegador e clique em Enviar na app para confirmar."
            )
            st.rerun()
        except PortalError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Erro inesperado: {exc}")

    if send:
        portal = st.session_state.portal
        if portal is None:
            st.error("Nenhuma sessão de portal ativa. Aprove a prévia primeiro.")
            return
        try:
            protocol = portal.confirm_submission()
            history.record_submission(
                beneficiary_key=ben_label.key,
                invoice_numbers=[inv.number for inv in draft.invoices],
                session_dates=[s.date.isoformat() for s in draft.sessions],
                total_cents=draft.total_cents,
                protocol=protocol,
                resubmit=confirm_resubmit,
            )
            sheet_msg = ""
            if cfg.sheets_enabled:
                try:
                    sheet = ReembolsoSheet(
                        spreadsheet_id=cfg.spreadsheet_id,
                        credentials_path=cfg.google_credentials,
                        token_path=cfg.google_token,
                    )
                    sync = sheet.mark_sessions_solicitado(
                        beneficiary_key=ben_label.key,
                        session_dates=[s.date for s in draft.sessions],
                    )
                    sheet_msg = (
                        f" Planilha '{sync.sheet_title}': "
                        f"{len(sync.updated)} atualizada(s), "
                        f"{len(sync.created)} criada(s) "
                        f"(Status=Solicitado, NF/Comprovante=OK)."
                    )
                except Exception as sheet_exc:
                    sheet_msg = (
                        f" Envio ok, mas falhou ao atualizar a planilha: {sheet_exc}"
                    )
            st.session_state.last_protocol = protocol
            st.session_state.phase = "submitted"
            try:
                portal.close()
            except Exception:
                pass
            st.session_state.portal = None
            st.success(f"Enviado. Protocolo: {protocol}.{sheet_msg}")
            st.rerun()
        except PortalError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Erro inesperado: {exc}")

    with st.expander("Histórico recente"):
        rows = history.list_recent()
        if not rows:
            st.write("Vazio.")
        else:
            st.dataframe(
                [
                    {
                        "Quando": r.created_at,
                        "Beneficiário": r.beneficiary_key,
                        "NFs": ", ".join(r.invoice_numbers),
                        "Total": f"R$ {r.total_cents/100:.2f}",
                        "Protocolo": r.protocol,
                        "Reenvio": r.resubmit,
                    }
                    for r in rows
                ],
                use_container_width=True,
                hide_index=True,
            )


if __name__ == "__main__":
    main()
