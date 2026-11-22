"""Hermetic text-level contract tests for the LGPD backend pieces (no network, no DB)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FN_DELETE = ROOT / "supabase" / "functions" / "account-delete" / "index.ts"
FN_EXPORT = ROOT / "supabase" / "functions" / "data-export" / "index.ts"
MIGRATIONS = ROOT / "supabase" / "migrations"
MIGRATION = MIGRATIONS / "20261122120000_lgpd_consent_and_erasure.sql"
PRIVACY_HTML = ROOT / "static" / "legal" / "privacidade.html"
TERMS_HTML = ROOT / "static" / "legal" / "termos.html"
PRIVACY_MD = ROOT / "docs" / "legal" / "POLITICA_DE_PRIVACIDADE.md"
TERMS_MD = ROOT / "docs" / "legal" / "TERMOS_DE_USO.md"

KEY_PATTERNS = [r"eyJ", r"""["']service_role["']""", r"sk_live", r"sk_test", r"\bre_[A-Za-z0-9]{16,}"]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_function_files_exist():
    assert FN_DELETE.is_file()
    assert FN_EXPORT.is_file()


def test_functions_are_post_only():
    for path in (FN_DELETE, FN_EXPORT):
        text = _read(path)
        assert 'req.method !== "POST"' in text, path.name
        assert "method_not_allowed" in text, path.name


def test_functions_require_jwt():
    for path in (FN_DELETE, FN_EXPORT):
        assert "requireAuth(req)" in _read(path), path.name


def test_account_delete_target_never_comes_from_body():
    text = _read(FN_DELETE)
    # The body may only carry the e-mail confirmation.
    assert re.search(r"body\??\.\s*(user_id|userId|id|sub|target|uid)\b", text) is None
    assert "body?.confirm_email" in text
    # The erasure and the deletion both use the id resolved from the JWT.
    assert "p_user_id: caller.id" in text
    assert "encodeURIComponent(caller.id)" in text


def test_account_delete_uses_erasure_rpc_and_admin_delete():
    text = _read(FN_DELETE)
    assert "rpc/erase_user_personal_data" in text
    assert "/auth/v1/admin/users/" in text
    assert 'status: "deleted"' in text
    assert "confirmation_mismatch" in text


def test_data_export_never_uses_service_role_key():
    text = _read(FN_EXPORT)
    assert "SUPABASE_SERVICE_ROLE_KEY" not in text
    assert "SUPABASE_SECRET_KEY" not in text
    assert '"export_my_translation_requests"' in text
    assert '"export_my_contact_requests"' in text
    assert '"wallet_summary"' in text


def test_functions_contain_no_hardcoded_keys():
    for path in (FN_DELETE, FN_EXPORT):
        text = _read(path)
        for pattern in KEY_PATTERNS:
            assert re.search(pattern, text) is None, f"{path.name} matches {pattern}"


def test_signup_consent_trigger_never_blocks_account_creation():
    assert "exception when others then" in _read(MIGRATION)


def test_migration_sorts_after_every_existing_migration():
    existing = sorted(p.name for p in MIGRATIONS.glob("*.sql") if p != MIGRATION)
    assert MIGRATION.name > existing[-1]


def test_user_consents_has_rls_and_no_direct_writes():
    text = _read(MIGRATION)
    assert re.search(r"alter table public\.user_consents enable row level security", text)
    assert re.search(r"revoke all on public\.user_consents from anon, authenticated", text)
    assert "for select to authenticated" in text
    # No INSERT policy: consent rows are written only by definer functions.
    assert re.search(r"create policy\s+\w+\s+on public\.user_consents\s+for insert", text) is None


def test_every_security_definer_function_pins_search_path():
    text = _read(MIGRATION)
    chunks = re.split(r"(?=create or replace function)", text)
    definers = [c for c in chunks if "security definer" in c]
    assert len(definers) >= 5
    for chunk in definers:
        name = re.search(r"function (public\.\w+)", chunk).group(1)
        assert "set search_path = ''" in chunk, name


def test_erase_is_revoked_from_public_anon_and_authenticated():
    text = _read(MIGRATION)
    assert re.search(
        r"revoke all on function public\.erase_user_personal_data\(uuid\) from public, anon, authenticated;",
        text,
    )
    assert re.search(
        r"grant execute on function public\.erase_user_personal_data\(uuid\) to service_role;", text
    )


def test_migration_is_additive_and_drops_no_data():
    text = _read(MIGRATION).lower()
    for forbidden in ("drop table", "truncate", "delete from auth.", "drop schema"):
        assert forbidden not in text, forbidden


def test_legal_drafts_carry_review_note_and_version():
    for path in (PRIVACY_MD, TERMS_MD):
        text = _read(path)
        assert "RASCUNHO — precisa de revisão jurídica antes de publicar" in text, path.name
        assert "Versão 1.0 — 22 de novembro de 2026" in text, path.name


def test_legal_pages_exist_and_are_self_contained():
    for path in (PRIVACY_HTML, TERMS_HTML):
        text = _read(path)
        assert text.lstrip().lower().startswith("<!doctype html>"), path.name
        assert 'charset="utf-8"' in text, path.name
        assert 'name="viewport"' in text, path.name
        assert re.search(r"<script|<link|\bsrc=", text, re.I) is None, path.name
        assert re.search(r"https?://", text) is None, path.name


def test_privacy_page_covers_processors_and_in_app_actions():
    text = _read(PRIVACY_HTML)
    for term in ("DeepL", "Supabase", "Resend", "GitHub", "Excluir minha conta", "Baixar meus dados"):
        assert term in text, term


def test_terms_page_mentions_deepl_and_account_deletion():
    text = _read(TERMS_HTML)
    assert "DeepL" in text
    assert "Política de Privacidade" in text
    assert "excluir sua conta" in text.lower()
