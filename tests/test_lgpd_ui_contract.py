"""Contrato textual (hermetico) da UI LGPD: consentimento no cadastro e Privacidade e dados."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHELL = (ROOT / "ui" / "ui_shell.html").read_text(encoding="utf-8")
# Texto visível: o rótulo do consentimento tem <a> dentro, então comparar sem tags.
SHELL_TEXT = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", SHELL))
AUTH_JS = (ROOT / "static" / "auth_ui.js").read_text(encoding="utf-8")
KOMYST_JS = (ROOT / "static" / "komyst_ui.js").read_text(encoding="utf-8")


def test_signup_consent_checkbox_labels_present():
    assert "Li e aceito os Termos de Uso e a Política de Privacidade" in SHELL_TEXT
    assert "Declaro ter 18 anos ou mais, ou ter autorização do meu responsável legal." in SHELL_TEXT
    assert "Para criar a conta, aceite os termos e confirme a idade." in AUTH_JS


def test_legal_links_point_to_static_legal_pages():
    assert "/static/legal/termos.html" in SHELL
    assert "/static/legal/privacidade.html" in SHELL


def test_signup_metadata_versions_sent():
    assert "accepted_terms_version" in AUTH_JS
    assert "accepted_privacy_version" in AUTH_JS
    assert "age_declaration: true" in AUTH_JS
    assert "LEGAL_DOCS_VERSION = '1.0'" in AUTH_JS


def test_privacy_section_labels_and_functions_present():
    assert "Privacidade e dados" in SHELL
    assert "Baixar meus dados" in SHELL
    assert "Excluir minha conta" in SHELL
    assert "data-export" in KOMYST_JS
    assert "account-delete" in KOMYST_JS
    assert "confirm_email" in KOMYST_JS


def test_no_window_prompt_introduced():
    for text in (SHELL, AUTH_JS, KOMYST_JS):
        assert "window.prompt(" not in text


def test_supabase_signup_forwards_consent_metadata():
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "static" / "supabase_auth.js").read_text(encoding="utf-8")
    assert "signUp(email, password, options = {})" in source
    assert "data: options.data || {}" in source
