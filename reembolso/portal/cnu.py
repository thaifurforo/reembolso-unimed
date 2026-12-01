from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Browser, Page, Playwright, sync_playwright

from reembolso.config import AppConfig
from reembolso.models import ReimbursementDraft


class PortalError(Exception):
    """Raised when CNU portal automation fails."""

    def __init__(self, message: str, screenshot: Path | None = None) -> None:
        super().__init__(message)
        self.screenshot = screenshot


class CnuPortal:
    """Playwright automation for CNU reimbursement form.

    fill_draft() stops before final confirmation.
    confirm_submission() performs the final accept/confirm click.
    """

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None

    @property
    def page(self) -> Page:
        if self._page is None:
            raise PortalError("Browser not started. Call start()/login() first.")
        return self._page

    def start(self) -> None:
        self.config.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.config.cnu_headless
        )
        context = self._browser.new_context(locale="pt-BR")
        self._page = context.new_page()

    def close(self) -> None:
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
        self._browser = None
        self._playwright = None
        self._page = None

    def _shot(self, label: str) -> Path:
        path = (
            self.config.screenshots_dir
            / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{label}.png"
        )
        try:
            self.page.screenshot(path=str(path), full_page=True)
        except Exception:
            pass
        return path

    def _fail(self, message: str) -> None:
        shot = self._shot("error")
        raise PortalError(f"{message} (screenshot: {shot})", screenshot=shot)

    def login(
        self,
        beneficiary_label: str | None = None,
        timeout_manual_seconds: int = 180,
    ) -> None:
        """CIAM login: CPF → Prosseguir → senha → Entrar → beneficiário → termos.

        Do not deep-link a fixed Keycloak URL: OAuth state/code_challenge expire.
        We open /home and click ACESSAR O PORTAL to get a fresh challenge.
        """
        if self._page is None:
            self.start()

        user = re.sub(r"\D", "", self.config.cnu_user or "")
        password = self.config.cnu_password or ""

        try:
            self._open_ciam_login()
        except Exception as exc:
            self._fail(f"Não abriu a tela CIAM de login: {exc}")

        if self._looks_logged_in() and not self._is_session_expired():
            if beneficiary_label:
                self.select_beneficiary(beneficiary_label)
            self._goto_reimbursement()
            return

        if not user or not password:
            self._shot("awaiting-manual-login")
            self._wait_manual_login(timeout_manual_seconds, beneficiary_label)
            self._goto_reimbursement()
            return

        try:
            self._ciam_enter_cpf(user)
            self._ciam_enter_password(password)
            self._wait_for_beneficiary_screen(timeout_seconds=60)
            if beneficiary_label:
                self.select_beneficiary(beneficiary_label)
            else:
                self._click_button(r"^Prosseguir$")
            self._wait_until_logged_in(timeout_manual_seconds)
        except PortalError:
            raise
        except Exception as exc:
            self._shot("login-flow-failed")
            try:
                self._wait_manual_login(timeout_manual_seconds, beneficiary_label)
            except PortalError:
                self._fail(f"Falha no login CIAM: {exc}")

        self._goto_reimbursement()

    def _open_ciam_login(self) -> None:
        page = self.page
        page.goto(self.config.home_url, wait_until="domcontentloaded")
        page.wait_for_timeout(1000)

        # Prefer the branded entry that issues a fresh OAuth challenge.
        access = page.get_by_role("link", name=re.compile(r"ACESSAR O PORTAL", re.I))
        if access.count() == 0:
            access = page.get_by_text(re.compile(r"ACESSAR O PORTAL", re.I))
        if access.count():
            with page.expect_navigation(timeout=30000):
                access.first.click()
        else:
            # Fallback: classic Liferay login entry (may still redirect to CIAM).
            page.goto(
                "https://beneficiario.unimedcnu.coop.br/c/portal/login",
                wait_until="domcontentloaded",
            )

        page.wait_for_timeout(1500)
        # CPF step should be visible on CIAM
        try:
            page.get_by_text(re.compile(r"digite o seu CPF|Portal do Benefici", re.I)).first.wait_for(
                timeout=20000
            )
        except Exception:
            if not self._on_external_idp() and not page.get_by_label(re.compile(r"CPF", re.I)).count():
                self._shot("ciam-not-loaded")
                raise PortalError("Tela de CPF do CIAM não apareceu.")

    def _ciam_enter_cpf(self, cpf_digits: str) -> None:
        page = self.page
        cpf_box = page.get_by_label(re.compile(r"^CPF$", re.I))
        if cpf_box.count() == 0:
            cpf_box = page.get_by_placeholder(re.compile(r"Apenas n[uú]meros", re.I))
        if cpf_box.count() == 0:
            cpf_box = page.locator('input[type="text"], input[type="tel"]').first
        else:
            cpf_box = cpf_box.first

        cpf_box.wait_for(state="visible", timeout=20000)
        cpf_box.click()
        cpf_box.fill("")
        cpf_box.fill(cpf_digits)
        page.wait_for_timeout(300)
        self._click_button(r"^Prosseguir$")
        page.wait_for_timeout(1500)
        self._shot("after-cpf-prosseguir")

    def _ciam_enter_password(self, password: str) -> None:
        page = self.page
        pass_box = page.get_by_label(re.compile(r"^Senha$", re.I))
        if pass_box.count() == 0:
            pass_box = page.locator('input[type="password"]').first
        else:
            pass_box = pass_box.first
        pass_box.wait_for(state="visible", timeout=20000)
        pass_box.fill(password)
        page.wait_for_timeout(300)
        self._click_button(r"^Entrar$")
        page.wait_for_timeout(2000)
        self._shot("after-entrar")

    def _wait_for_beneficiary_screen(self, timeout_seconds: int = 60) -> None:
        page = self.page
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            if page.get_by_text(
                re.compile(r"Selecione abaixo qual benefici", re.I)
            ).count():
                return
            if self._looks_logged_in():
                return
            time.sleep(0.5)
        self._shot("beneficiary-screen-timeout")
        # Not fatal if portal skipped selection (single beneficiary accounts)
        return

    def _click_button(self, name_regex: str) -> None:
        page = self.page
        btn = page.get_by_role("button", name=re.compile(name_regex, re.I))
        if btn.count() == 0:
            btn = page.get_by_text(re.compile(name_regex, re.I))
        if btn.count() == 0:
            raise PortalError(f"Botão não encontrado: {name_regex}")
        btn.first.click(timeout=10000)

    def _accept_responsibility_term(self) -> None:
        page = self.page
        term = page.get_by_text(re.compile(r"Termo de Responsabilidade", re.I))
        try:
            if term.count() and term.first.is_visible(timeout=3000):
                self._click_button(r"^Continuar$")
                page.wait_for_timeout(1000)
                self._shot("after-termo")
        except Exception:
            # Already dismissed or not shown
            pass

    def _goto_reimbursement(self) -> None:
        page = self.page
        page.goto(self.config.portal_url, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        if self._is_session_expired():
            self._fail(
                "Sessão ainda inválida após login. "
                "Confirme CPF/senha no .env."
            )
        self._accept_responsibility_term()

    def _is_session_expired(self) -> bool:
        page = self.page
        patterns = [
            r"sess[aã]o\s+(expirou|expirada|inv[aá]lida)",
            r"sua sess[aã]o",
            r"fa[cç]a\s+login\s+novamente",
            r"n[aã]o\s+autenticado",
        ]
        body = ""
        try:
            body = page.inner_text("body")
        except Exception:
            return False
        return any(re.search(p, body, re.IGNORECASE) for p in patterns)

    def _on_external_idp(self) -> bool:
        url = self.page.url.lower()
        host = self.config.ciam_host.lower()
        return host in url or "openid" in url or "realms/ciam" in url

    def _looks_logged_in(self) -> bool:
        page = self.page
        if self._is_session_expired():
            return False
        markers = [
            page.get_by_text(re.compile(r"Ol[aá],", re.I)),
            page.get_by_text("Trocar o Plano", exact=False),
            page.get_by_text("Trocar o Beneficiário", exact=False),
            page.get_by_text("Solicitação de Reembolso", exact=False),
            page.get_by_text("Dados do procedimento", exact=False),
            page.get_by_text("Minhas Finanças", exact=False),
            page.get_by_text("Sair", exact=True),
        ]
        for marker in markers:
            try:
                if marker.first.is_visible(timeout=400):
                    return True
            except Exception:
                continue
        return False

    def _wait_until_logged_in(self, timeout_seconds: int) -> None:
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            if self._looks_logged_in() and not self._is_session_expired():
                return
            time.sleep(0.5)
        self._fail("Timeout aguardando entrada no portal após seleção do beneficiário.")

    def _wait_manual_login(
        self, timeout_seconds: int, beneficiary_label: str | None = None
    ) -> None:
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            if self._beneficiary_screen_visible() and beneficiary_label:
                try:
                    self.select_beneficiary(beneficiary_label)
                except Exception:
                    pass
            if self._looks_logged_in() and not self._is_session_expired():
                return
            time.sleep(1)
        self._fail("Timeout aguardando login manual no portal CNU.")

    def _beneficiary_screen_visible(self) -> bool:
        page = self.page
        try:
            return bool(
                page.get_by_text(
                    re.compile(r"Selecione abaixo qual benefici", re.I)
                ).count()
            )
        except Exception:
            return False

    def select_beneficiary(self, portal_label: str) -> None:
        """Select beneficiary card on CIAM family screen, then Prosseguir."""
        page = self.page
        if not self._beneficiary_screen_visible():
            # In-portal switch (already logged)
            switch = page.get_by_text(re.compile(r"Trocar o Benefici", re.I))
            if switch.count():
                try:
                    switch.first.click(timeout=2000)
                    page.wait_for_timeout(1000)
                except Exception:
                    pass

        label_re = re.compile(re.escape(portal_label), re.I)
        # Prefer the card text (name as shown on screenshot)
        name_loc = page.get_by_text(label_re)
        clicked = False
        if name_loc.count():
            try:
                name_loc.first.click(timeout=5000)
                clicked = True
            except Exception:
                pass

        if not clicked:
            # Loose match on first/last tokens
            tokens = [t for t in portal_label.split() if len(t) > 2]
            for token in reversed(tokens):
                loc = page.get_by_text(re.compile(re.escape(token), re.I))
                if loc.count():
                    try:
                        loc.first.click(timeout=3000)
                        clicked = True
                        break
                    except Exception:
                        continue

        if not clicked:
            self._shot("beneficiary-not-found")
            raise PortalError(f"Beneficiário não encontrado na seleção: {portal_label}")

        page.wait_for_timeout(500)
        # Confirm selection
        if page.get_by_role("button", name=re.compile(r"^Prosseguir$", re.I)).count():
            self._click_button(r"^Prosseguir$")
            page.wait_for_timeout(1500)
        self._shot("after-beneficiary")

    def open_reimbursement_form(self) -> None:
        page = self.page
        if "solicitacao-de-reembolso" not in page.url:
            page.goto(self.config.portal_url, wait_until="domcontentloaded")
        page.wait_for_timeout(1000)
        self._accept_responsibility_term()
        try:
            page.get_by_text("Dados do procedimento", exact=False).first.wait_for(
                timeout=30000
            )
        except Exception:
            self._fail("Formulário de reembolso não carregou.")

    def fill_draft(self, draft: ReimbursementDraft) -> None:
        """Fill step 1 (sessions/provider/bank), go to step 2, attach docs.

        Does not final-confirm — that is confirm_submission().
        """
        self.open_reimbursement_form()
        page = self.page

        try:
            self._fill_step1_procedure_and_provider(draft)
            self._go_to_documents_step()
            self._fill_step2_documents(draft)
            self._shot("filled-draft")
        except PortalError:
            raise
        except Exception as exc:
            self._fail(f"Falha ao preencher formulário: {exc}")

    def _fill_step1_procedure_and_provider(self, draft: ReimbursementDraft) -> None:
        page = self.page
        self._select_searchable(
            label_regex=r"Tipo de procedimento",
            option="Avaliação/Terapias",
        )

        for session in draft.sessions:
            self._select_searchable(
                label_regex=r"Especialidade",
                option="Psicólogo",
            )
            self._set_quantity(1)
            self._fill_session(session.date.strftime("%d/%m/%Y"), session.value_brl)
            add_btn = page.get_by_role(
                "button", name=re.compile(r"\+?\s*Adicionar", re.I)
            )
            if add_btn.count() == 0:
                self._fail("Botão + Adicionar não encontrado.")
            add_btn.first.click()
            page.wait_for_timeout(700)

        provider = draft.beneficiary.provider
        self._fill_by_label(r"CPF ou CNPJ", provider.cnpj)
        page.wait_for_timeout(800)
        name_box = page.get_by_label(re.compile(r"Nome do prestador", re.I))
        if name_box.count() and not name_box.first.input_value():
            name_box.first.fill(provider.legal_name)

        self._select_searchable(r"Conselho", provider.conselho)
        self._fill_by_label(r"Número do Conselho", provider.conselho_numero)
        self._select_searchable(r"UF Conselho", provider.conselho_uf)

        if provider.cep:
            self._fill_by_label(r"^CEP", provider.cep)
            page.wait_for_timeout(1200)

        # CEP lookup often leaves Número empty even when street includes "705".
        self._fill_address_number_fields(provider)

        self._select_saved_bank_account()
        self._shot("filled-step1")

    def _collect_portal_validation_hints(self) -> list[str]:
        """Read toast / field-level required messages shown by the CNU form."""
        page = self.page
        hints: list[str] = []
        patterns = [
            r"campos obrigat",
            r"documentos obrigat",
            r"Obrigat[oó]rio",
            r"obrigat[oó]ri[oa]",
            r"revise o formul",
        ]
        try:
            body = page.inner_text("body")
        except Exception:
            body = ""
        for pat in patterns:
            m = re.search(pat + r".{0,120}", body, re.IGNORECASE | re.DOTALL)
            if m:
                hints.append(" ".join(m.group(0).split()))

        # Red-ish validation nodes commonly used by the portal
        for sel in (
            ".text-danger",
            ".invalid-feedback",
            "[class*='error']",
            "[class*='Error']",
            "[role='alert']",
        ):
            try:
                nodes = page.locator(sel)
                n = min(nodes.count(), 12)
                for i in range(n):
                    txt = (nodes.nth(i).inner_text() or "").strip()
                    if txt and len(txt) < 200:
                        hints.append(txt)
            except Exception:
                continue

        # Deduplicate preserving order
        seen: set[str] = set()
        uniq: list[str] = []
        for h in hints:
            key = h.lower()
            if key in seen:
                continue
            seen.add(key)
            uniq.append(h)
        return uniq

    def _go_to_documents_step(self) -> None:
        """Click Prosseguir on Etapa 1 de 2 to reach document uploads."""
        page = self.page
        btn = page.get_by_role("button", name=re.compile(r"^Prosseguir$", re.I))
        if btn.count() == 0:
            self._fail("Botão Prosseguir (etapa 1 → 2) não encontrado.")
        btn.first.click()
        page.wait_for_timeout(1500)

        # Documents step should expose file inputs and/or Nota Fiscal label.
        deadline = time.time() + 20
        while time.time() < deadline:
            has_files = page.locator('input[type="file"]').count() > 0
            has_label = page.get_by_text(
                re.compile(r"Nota Fiscal|Envio de documentos", re.I)
            ).count() > 0
            if has_files or has_label:
                self._shot("documents-step")
                return

            hints = self._collect_portal_validation_hints()
            still_step1 = page.get_by_text(
                re.compile(r"Etapa\s*1\s*de\s*2|Dados do prestador|Dados banc", re.I)
            ).count() > 0
            if still_step1 and hints:
                detail = " | ".join(hints[:6])
                self._fail(
                    "O portal bloqueou o Prosseguir na etapa 1 "
                    "(ainda não chegou na tela de anexos). "
                    f"Mensagens do site: {detail}"
                )
            page.wait_for_timeout(500)

        hints = self._collect_portal_validation_hints()
        extra = f" Mensagens do site: {' | '.join(hints[:6])}" if hints else ""
        self._fail(
            "Etapa de documentos não apareceu após Prosseguir "
            "(inputs de Nota Fiscal/Recibo ausentes)."
            + extra
        )

    def _fill_step2_documents(self, draft: ReimbursementDraft) -> None:
        invoice_paths = [str(p) for p in draft.invoice_paths]
        pix_paths = [str(p) for p in draft.pix_paths]
        if invoice_paths:
            self._upload("Nota Fiscal", invoice_paths)
            self._upload("Recibo", invoice_paths)
        if draft.referral:
            self._upload("Pedido/Relatório Médico", [str(draft.referral.path)])
        if pix_paths:
            self._upload("Desembolso", pix_paths)

        if draft.invoice_number_for_form:
            self._fill_by_label(
                r"Número da Nota Fiscal", draft.invoice_number_for_form
            )

    def confirm_submission(self) -> str:
        """Confirm on documents/review step and return protocol number."""
        page = self.page
        try:
            # From documents step, proceed / confirm final submission
            for name in (r"Prosseguir", r"Continuar", r"Revisar", r"Confirmar"):
                btn = page.get_by_role("button", name=re.compile(rf"^{name}$", re.I))
                if btn.count() and btn.first.is_visible():
                    btn.first.click()
                    page.wait_for_timeout(1200)

            checkbox = page.locator('input[type="checkbox"]').last
            if checkbox.count():
                try:
                    checkbox.check(timeout=2000)
                except Exception:
                    pass

            for name in (r"Confirmar", r"Enviar", r"Finalizar"):
                btn = page.get_by_role("button", name=re.compile(rf"^{name}$", re.I))
                if btn.count() and btn.first.is_visible():
                    btn.first.click()
                    page.wait_for_timeout(1500)
                    break

            protocol = self._extract_protocol()
            self._shot("confirmed")
            return protocol
        except PortalError:
            raise
        except Exception as exc:
            self._fail(f"Falha ao confirmar envio: {exc}")
            raise

    def _extract_protocol(self) -> str:
        page = self.page
        body = page.inner_text("body")
        patterns = [
            r"protocolo\s*(?:n[ºo°.]?)?\s*[:\-]?\s*([A-Z0-9\-/]+)",
            r"n[úu]mero\s+do\s+protocolo\s*[:\-]?\s*([A-Z0-9\-/]+)",
            r"\b(\d{6,})\b",
        ]
        for pattern in patterns:
            m = re.search(pattern, body, re.IGNORECASE)
            if m:
                return m.group(1)
        return "PROTOCOL-UNKNOWN"

    def _select_searchable(self, label_regex: str, option: str) -> None:
        page = self.page
        field = None

        labeled = page.get_by_label(re.compile(label_regex, re.I))
        if labeled.count():
            field = labeled.first
        else:
            plain = re.sub(r"[\\^$.*+?()[\]{}|]", "", label_regex)
            near = page.locator(
                "xpath=("
                f"//*[contains(normalize-space(.), '{plain}')]"
                "/following::input[not(@type='hidden')][1])[1]"
            )
            if near.count():
                field = near.first

        if field is None:
            self._fail(f"Campo '{label_regex}' não encontrado para selecionar '{option}'.")

        try:
            field.click(timeout=5000)
            field.fill("")
            field.fill(option)
            page.wait_for_timeout(400)
            # Exact string match only — never pass option text as a RegExp to
            # get_by_role/get_by_text. Playwright serializes Pattern as /.../i,
            # which breaks when the label contains "/" (e.g. Avaliação/Terapias).
            option_loc = page.get_by_role("option", name=option, exact=True)
            if option_loc.count() == 0:
                option_loc = page.locator(
                    "li, div[role='option'], .dropdown-item, mat-option"
                ).filter(has_text=option)
            if option_loc.count() == 0:
                option_loc = page.get_by_text(option, exact=True)
            option_loc.first.click(timeout=5000)
            page.wait_for_timeout(300)
        except Exception as exc:
            self._fail(f"Não foi possível selecionar '{option}' em '{label_regex}': {exc}")

    def _set_quantity(self, qty: int) -> None:
        page = self.page
        box = page.get_by_label(re.compile(r"Quantidade", re.I))
        if box.count():
            field = box.first
            field.click()
            field.fill("")
            field.fill(str(qty))
            field.press("Tab")
            page.wait_for_timeout(200)
            return
        # Fallback: nudge with +/- until value matches (best-effort)
        for _ in range(15):
            minus = page.get_by_role("button", name="-")
            if minus.count():
                minus.first.click()
                page.wait_for_timeout(80)
        for _ in range(max(0, qty - 1)):
            plus = page.get_by_role("button", name="+")
            if plus.count():
                plus.first.click()
                page.wait_for_timeout(80)

    def _fill_session(self, date_str: str, value: float) -> None:
        page = self.page
        date_input = page.get_by_label(re.compile(r"Data da sess", re.I))
        if date_input.count():
            date_input.first.fill(date_str)
        else:
            page.locator('input[placeholder*="DD"]').first.fill(date_str)

        value_input = page.get_by_label(re.compile(r"Valor da sess", re.I))
        value_str = f"{value:.2f}".replace(".", ",")
        if value_input.count():
            value_input.first.fill(value_str)
        else:
            page.locator('input[value*="0,00"], input[placeholder*="R$"]').first.fill(
                value_str
            )

    def _fill_by_label(self, label_regex: str, value: str) -> None:
        page = self.page
        box = page.get_by_label(re.compile(label_regex, re.I))
        if box.count():
            box.first.fill(value)
            return
        # Fallback: text near label
        loc = page.locator(
            f"xpath=//*[contains(text(), '{label_regex.split('^')[-1][:10]}')]/following::input[1]"
        )
        if loc.count():
            loc.first.fill(value)

    def _select_saved_bank_account(self) -> None:
        """Select the saved NU PAGAMENTOS (Nubank) account card under Dados bancários."""
        page = self.page

        # Bring banking section into view
        section = page.get_by_text(re.compile(r"Dados banc[aá]rios", re.I))
        if section.count():
            try:
                section.first.scroll_into_view_if_needed()
            except Exception:
                pass
        page.wait_for_timeout(400)

        nu = page.get_by_text(re.compile(r"NU\s*PAGAMENTOS", re.I))
        if nu.count() == 0:
            nu = page.get_by_text(re.compile(r"Nubank", re.I))
        if nu.count() == 0:
            self._shot("bank-account-missing")
            raise PortalError(
                "Conta salva NU PAGAMENTOS não encontrada em Dados bancários."
            )

        target = nu.first
        try:
            target.scroll_into_view_if_needed()
        except Exception:
            pass

        # Click radio/checkbox inside the same card, if present
        card = target.locator(
            "xpath=ancestor::*[contains(@class,'card') or self::div or self::label][1]"
        )
        clicked = False
        for sel in (
            'input[type="radio"]',
            'input[type="checkbox"]',
            '[role="radio"]',
            '[role="option"]',
        ):
            try:
                control = card.locator(sel)
                if control.count():
                    control.first.click(timeout=2000, force=True)
                    clicked = True
                    break
            except Exception:
                continue

        if not clicked:
            try:
                # Some UIs make the whole card/label clickable
                card.click(timeout=2000)
                clicked = True
            except Exception:
                try:
                    target.click(timeout=2000, force=True)
                    clicked = True
                except Exception as exc:
                    self._shot("bank-account-click-failed")
                    raise PortalError(
                        f"Não foi possível selecionar NU PAGAMENTOS: {exc}"
                    ) from exc

        page.wait_for_timeout(500)
        self._shot("bank-account-selected")
        if not clicked:
            raise PortalError("Falha ao selecionar a conta NU PAGAMENTOS.")

    def _fill_address_number_fields(self, provider) -> None:
        """Fill Número/Complemento after CEP autofill (required by the portal)."""
        page = self.page
        if provider.numero:
            filled = False
            # Prefer the address "Número" next to Endereço — not "Número do Conselho".
            candidates = [
                page.get_by_label(re.compile(r"^N[uú]mero$", re.I)),
                page.locator(
                    "xpath=//label[normalize-space()='Número' or normalize-space()='Numero']"
                    "/following::input[1]"
                ),
                page.get_by_text(re.compile(r"N[uú]mero do Endere[cç]o|Endere[cç]o.*N[uú]mero", re.I)),
            ]
            for loc in candidates:
                try:
                    if not loc.count():
                        continue
                    target = loc.first
                    # If locator was text, move to nearby input
                    tag = ""
                    try:
                        tag = target.evaluate("el => el.tagName")
                    except Exception:
                        tag = ""
                    if tag and tag.lower() != "input":
                        nearby = target.locator("xpath=following::input[1]")
                        if nearby.count():
                            target = nearby.first
                        else:
                            continue
                    target.fill(provider.numero)
                    filled = True
                    break
                except Exception:
                    continue
            if not filled:
                self._fill_by_label(r"^N[uú]mero$", provider.numero)

        if provider.complemento:
            self._fill_by_label(r"Complemento", provider.complemento)

        if provider.bairro:
            bairro = page.get_by_label(re.compile(r"^Bairro$", re.I))
            if bairro.count():
                try:
                    if not (bairro.first.input_value() or "").strip():
                        bairro.first.fill(provider.bairro)
                except Exception:
                    pass

    def _upload(self, field_label: str, files: list[str]) -> None:
        page = self.page
        page.wait_for_timeout(300)

        # 1) input associated to accessible name / label
        labeled = page.get_by_label(re.compile(field_label, re.I))
        if labeled.count():
            try:
                labeled.first.set_input_files(files)
                return
            except Exception:
                pass

        # 2) file input near the visible field title
        title = page.get_by_text(re.compile(rf"^{re.escape(field_label)}$", re.I))
        if title.count() == 0:
            title = page.get_by_text(re.compile(field_label, re.I))
        if title.count():
            for xpath in (
                "xpath=ancestor::*[self::div or self::section or self::label][1]//input[@type='file']",
                "xpath=following::input[@type='file'][1]",
                "xpath=../following::input[@type='file'][1]",
            ):
                try:
                    nearby = title.first.locator(xpath)
                    if nearby.count():
                        nearby.first.set_input_files(files)
                        return
                except Exception:
                    continue

            # 3) click a "Selecionar"/browse control near the label, then set files
            try:
                with page.expect_file_chooser(timeout=3000) as fc_info:
                    row = title.first.locator(
                        "xpath=ancestor::*[self::div or self::section][1]"
                    )
                    trigger = row.get_by_role(
                        "button", name=re.compile(r"Selecionar|Anexar|Escolher|Upload", re.I)
                    )
                    if trigger.count():
                        trigger.first.click()
                    else:
                        title.first.click()
                chooser = fc_info.value
                chooser.set_files(files)
                return
            except Exception:
                pass

        # 4) positional fallback among visible file inputs
        inputs = page.locator('input[type="file"]')
        order = {
            "Nota Fiscal": 0,
            "Recibo": 1,
            "Pedido/Relatório Médico": 2,
            "Desembolso": -1,
        }
        idx = order.get(field_label, 0)
        count = inputs.count()
        if count == 0:
            self._fail(f"Input de arquivo não encontrado para {field_label}")
        target = inputs.nth(count - 1) if idx < 0 else inputs.nth(min(idx, count - 1))
        target.set_input_files(files)
