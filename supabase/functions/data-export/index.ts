// LGPD art. 18 (acesso/portabilidade): the signed-in user downloads their own data.
// Every read runs with the caller's JWT, so RLS applies. Tables with no user-readable
// policy are read through SECURITY DEFINER helpers that filter by auth.uid(). Nothing
// from other users, tokens, keys or internal columns is selected.
import { json, preflight } from "../_shared/http.ts";
import { bearer, requireAuth } from "../_shared/auth.ts";

const CAP = 5000; // rows per list; one extra row is fetched only to detect truncation
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return preflight();
  if (req.method !== "POST") return json({ code: "method_not_allowed" }, 405);
  const denied = requireAuth(req);
  if (denied) return denied;

  const token = bearer(req)!;
  const url = Deno.env.get("SUPABASE_URL") || "";
  const anon = Deno.env.get("SUPABASE_ANON_KEY") || "";
  if (!url || !anon) return json({ code: "control_plane_not_configured" }, 503);
  const headers = { apikey: anon, Authorization: `Bearer ${token}`, "content-type": "application/json" };

  const readTable = async (path: string) => {
    const response = await fetch(`${url}/rest/v1/${path}`, { headers });
    if (!response.ok) throw new Error("read_failed");
    return (await response.json()) as any[];
  };
  const readRpc = async (name: string, args: Record<string, unknown>) => {
    const response = await fetch(`${url}/rest/v1/rpc/${name}`, { method: "POST", headers, body: JSON.stringify(args) });
    if (!response.ok) throw new Error("read_failed");
    return await response.json();
  };
  const capped = (rows: any[]) => ({ rows: rows.slice(0, CAP), truncated: rows.length > CAP });

  try {
    const who = await fetch(`${url}/auth/v1/user`, { headers: { apikey: anon, Authorization: `Bearer ${token}` } });
    if (!who.ok) return json({ code: "unauthenticated" }, 401);
    const account = await who.json();
    const uid = String(account?.id || "");
    if (!UUID.test(uid)) return json({ code: "unauthenticated" }, 401);
    const own = `user_id=eq.${uid}`;
    const lim = CAP + 1;

    const [profiles, consents, ledger, summary, translations, contacts, devices] = await Promise.all([
      readTable(`profiles?select=id,username,display_name,bio,avatar_path,banner_path,profile_video_path,theme_color,show_favorites,show_history,allow_profile_comments,created_at,updated_at&id=eq.${uid}&limit=1`),
      readTable(`user_consents?select=id,document,version,accepted_at,source&${own}&order=accepted_at.desc&limit=${lim}`),
      readTable(`yk_ledger?select=id,amount,bucket,event_type,reference_id,expires_at,created_at&${own}&order=created_at.desc&limit=${lim}`),
      readRpc("wallet_summary", {}),
      readRpc("export_my_translation_requests", { p_limit: lim }),
      readRpc("export_my_contact_requests", { p_limit: lim }),
      readTable(`license_devices?select=id,device_id,status,created_at,last_seen_at&${own}&order=created_at.desc&limit=${lim}`),
    ]);

    const c = capped(consents), l = capped(ledger), t = capped(translations as any[]), k = capped(contacts as any[]), d = capped(devices);
    const truncatedLists = Object.entries({ consents: c, wallet_ledger: l, translation_requests: t, contact_requests: k, devices: d })
      .filter(([, v]) => v.truncated).map(([name]) => name);

    return json({
      exported_at: new Date().toISOString(),
      account: { id: uid, email: String(account.email || ""), created_at: account.created_at ?? null },
      profile: profiles[0] ?? null,
      consents: c.rows,
      wallet: { summary, ledger: l.rows },
      translation_requests: t.rows,
      contact_requests: k.rows,
      devices: d.rows,
      truncated: truncatedLists.length > 0,
      truncated_lists: truncatedLists,
      rows_per_list_limit: CAP,
    }, 200);
  } catch {
    return json({ code: "export_failed" }, 503);
  }
});
