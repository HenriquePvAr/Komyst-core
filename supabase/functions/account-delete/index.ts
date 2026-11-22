// LGPD art. 18 (eliminação): the signed-in user deletes their own account.
// Order: 1) resolve the caller from the JWT, 2) confirm the e-mail, 3) erase personal
// content with the service role (erase_user_personal_data), 4) delete the auth user through
// the Admin API. The target id always comes from the JWT, never from the body. Step 3 is
// idempotent, so a retry after a failure in step 4 is safe.
import { json, preflight } from "../_shared/http.ts";
import { bearer, requireAuth } from "../_shared/auth.ts";

type Caller = { id: string; email: string };

// Supabase Auth validates the JWT itself (GET /auth/v1/user); no claims are decoded here.
async function resolveCaller(token: string): Promise<Caller | null> {
  const url = Deno.env.get("SUPABASE_URL") || "";
  const anon = Deno.env.get("SUPABASE_ANON_KEY") || "";
  if (!url || !anon) return null;
  const response = await fetch(`${url}/auth/v1/user`, { headers: { apikey: anon, Authorization: `Bearer ${token}` } });
  if (!response.ok) return null;
  const user = await response.json().catch(() => null);
  if (!user?.id) return null;
  return { id: String(user.id), email: String(user.email || "") };
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return preflight();
  if (req.method !== "POST") return json({ code: "method_not_allowed" }, 405);
  const denied = requireAuth(req);
  if (denied) return denied;

  let body: any;
  try { body = await req.json(); } catch { return json({ code: "invalid_json" }, 400); }
  const typed = typeof body?.confirm_email === "string" ? body.confirm_email.trim().toLowerCase() : "";

  try {
    const caller = await resolveCaller(bearer(req)!);
    if (!caller) return json({ code: "unauthenticated" }, 401);
    if (!caller.email || typed !== caller.email.trim().toLowerCase()) return json({ code: "confirmation_mismatch" }, 400);

    const url = Deno.env.get("SUPABASE_URL") || "";
    const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || Deno.env.get("SUPABASE_SECRET_KEY") || "";
    if (!url || !key) return json({ code: "control_plane_not_configured" }, 503);
    const service = { apikey: key, Authorization: `Bearer ${key}` };

    const erased = await fetch(`${url}/rest/v1/rpc/erase_user_personal_data`, {
      method: "POST",
      headers: { ...service, "content-type": "application/json" },
      body: JSON.stringify({ p_user_id: caller.id }),
    });
    if (!erased.ok) return json({ code: "erasure_failed" }, 503);

    // Admin API equivalent of auth.admin.deleteUser(id). Cascades to license_devices,
    // user_consents, yk_ledger and other rows owned by the user.
    const removed = await fetch(`${url}/auth/v1/admin/users/${encodeURIComponent(caller.id)}`, {
      method: "DELETE",
      headers: service,
    });
    if (!removed.ok) return json({ code: "account_delete_failed" }, 503);

    return json({ status: "deleted" }, 200);
  } catch {
    return json({ code: "account_delete_failed" }, 500);
  }
});
