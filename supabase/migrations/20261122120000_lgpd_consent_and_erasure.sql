-- Applied to production on 2026-11-22 with owner approval.
--
-- LGPD backend: consent records, personal-data erasure and self-service export helpers.
-- Idempotent: create table/policy/trigger guards, create or replace function.
-- Every SECURITY DEFINER function pins `set search_path = ''` and schema-qualifies names.
--
-- Erasure (public.erase_user_personal_data, service_role only) deliberately:
--   * CLEARS translation_requests.result (the translated text). The request row stays with
--     its status, character_count and timestamps: operational/billing metadata, no content.
--   * DELETES contact_requests rows of the user. Their CHECK constraints require a url or a
--     message, so the content cannot be blanked and the row is removed instead.
--   * DELETES the profiles row. Works, chapters, comments and related community rows cascade
--     through their existing ON DELETE CASCADE foreign keys to profiles(id).
--   * KEEPS yk_ledger and yk_reservations (credit/financial history, no free text), and
--     admin_audit_log (actor is set to NULL when the auth user is removed; audit trail).
--   * Does not delete the auth user. The account-delete Edge Function does that afterwards
--     through the Admin API, which cascades to license_devices, user_consents and ledger rows.
--   * Does NOT remove files in Supabase Storage (avatars, banners, chapter assets). Storage
--     objects are not rows; they need a separate Storage API cleanup. Known gap.

begin;

-- ===========================================================================
-- 1. Consent records (user_consents)
-- ===========================================================================
create table if not exists public.user_consents (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    document text not null,
    version text not null,
    accepted_at timestamptz not null default now(),
    source text not null default 'app',
    constraint user_consents_document_check check (document in ('terms', 'privacy')),
    constraint user_consents_version_check check (char_length(version) between 1 and 32),
    constraint user_consents_source_check check (char_length(source) between 1 and 32)
);

create index if not exists user_consents_user_accepted_idx
    on public.user_consents (user_id, accepted_at desc);

alter table public.user_consents enable row level security;

drop policy if exists user_consents_select_own on public.user_consents;
create policy user_consents_select_own on public.user_consents
    for select to authenticated
    using (user_id = (select auth.uid()));

-- Rows are written only by record_consent() and by the signup trigger below.
revoke all on public.user_consents from anon, authenticated;
grant select on public.user_consents to authenticated;

-- ===========================================================================
-- 2. record_consent — the caller records their own acceptance (server timestamp)
-- ===========================================================================
create or replace function public.record_consent(p_document text, p_version text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_user uuid := auth.uid();
    v_id uuid;
    v_at timestamptz;
begin
    if v_user is null then raise exception 'unauthorized'; end if;
    if p_document is null or p_document not in ('terms', 'privacy') then
        raise exception 'invalid_document';
    end if;
    if p_version is null or p_version !~ '^[0-9A-Za-z._-]{1,32}$' then
        raise exception 'invalid_version';
    end if;

    insert into public.user_consents (user_id, document, version, source)
    values (v_user, p_document, p_version, 'app')
    returning id, accepted_at into v_id, v_at;

    return jsonb_build_object('id', v_id, 'document', p_document, 'version', p_version, 'accepted_at', v_at);
end;
$$;

revoke all on function public.record_consent(text, text) from public, anon;
grant execute on function public.record_consent(text, text) to authenticated;

-- ===========================================================================
-- 3. Signup consents — copies accepted_*_version from raw_user_meta_data
--    Separate trigger name; the existing on_auth_user_created (handle_new_user) is untouched.
--    Only well-formed versions are copied, so a bad metadata value never blocks signup.
-- ===========================================================================
create or replace function public.record_signup_consents()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_meta jsonb := coalesce(new.raw_user_meta_data, '{}'::jsonb);
    v_terms text := nullif(trim(v_meta ->> 'accepted_terms_version'), '');
    v_privacy text := nullif(trim(v_meta ->> 'accepted_privacy_version'), '');
begin
    if v_terms is not null and v_terms ~ '^[0-9A-Za-z._-]{1,32}$' then
        insert into public.user_consents (user_id, document, version, source)
        values (new.id, 'terms', v_terms, 'signup');
    end if;
    if v_privacy is not null and v_privacy ~ '^[0-9A-Za-z._-]{1,32}$' then
        insert into public.user_consents (user_id, document, version, source)
        values (new.id, 'privacy', v_privacy, 'signup');
    end if;
    return new;
exception when others then
    -- A consent-row failure must never block account creation; the acceptance also
    -- lives in raw_user_meta_data, so it can be backfilled.
    raise warning 'record_signup_consents failed: %', sqlerrm;
    return new;
end;
$$;

revoke all on function public.record_signup_consents() from public, anon, authenticated;

drop trigger if exists on_auth_user_consents_recorded on auth.users;
create trigger on_auth_user_consents_recorded
    after insert on auth.users
    for each row execute function public.record_signup_consents();

-- ===========================================================================
-- 4. erase_user_personal_data — service_role only (see header for what is kept)
-- ===========================================================================
create or replace function public.erase_user_personal_data(p_user_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_results integer := 0;
    v_contacts integer := 0;
    v_profiles integer := 0;
begin
    if p_user_id is null then raise exception 'invalid_user'; end if;

    update public.translation_requests
       set result = null
     where user_id = p_user_id and result is not null;
    get diagnostics v_results = row_count;

    delete from public.contact_requests where user_id = p_user_id;
    get diagnostics v_contacts = row_count;

    delete from public.profiles where id = p_user_id;
    get diagnostics v_profiles = row_count;

    return jsonb_build_object(
        'translation_results_cleared', v_results,
        'contact_requests_deleted', v_contacts,
        'profile_deleted', v_profiles > 0
    );
end;
$$;

revoke all on function public.erase_user_personal_data(uuid) from public, anon, authenticated;
grant execute on function public.erase_user_personal_data(uuid) to service_role;

-- ===========================================================================
-- 5. Export helpers — tables with no user-readable policy, read by the caller's own id.
--    Capped: at most 5001 rows are returned; data-export flags truncation above 5000.
-- ===========================================================================
create or replace function public.export_my_translation_requests(p_limit integer default 5001)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
    select coalesce(jsonb_agg(to_jsonb(r) order by r.created_at desc), '[]'::jsonb)
    from (
        select tr.request_id, tr.status, tr.provider, tr.character_count,
               tr.created_at, tr.started_at, tr.completed_at, tr.failed_at,
               tr.error_code, tr.result
          from public.translation_requests tr
         where tr.user_id = auth.uid()
         order by tr.created_at desc
         limit least(greatest(coalesce(p_limit, 5001), 1), 5001)
    ) r;
$$;

revoke all on function public.export_my_translation_requests(integer) from public, anon;
grant execute on function public.export_my_translation_requests(integer) to authenticated;

create or replace function public.export_my_contact_requests(p_limit integer default 5001)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
    select coalesce(jsonb_agg(to_jsonb(c) order by c.created_at desc), '[]'::jsonb)
    from (
        select cr.id, cr.kind, cr.url, cr.message, cr.created_at
          from public.contact_requests cr
         where cr.user_id = auth.uid()
         order by cr.created_at desc
         limit least(greatest(coalesce(p_limit, 5001), 1), 5001)
    ) c;
$$;

revoke all on function public.export_my_contact_requests(integer) from public, anon;
grant execute on function public.export_my_contact_requests(integer) to authenticated;

commit;
