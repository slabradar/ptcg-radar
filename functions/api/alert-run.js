// POST /api/alert-run — auto-match db_auto subscriptions, send alert emails.
// Auth: Bearer env.ALERT_RUN_TOKEN (scanner workflow) or env.ADMIN_TOKEN (manual run from review UI).
// Body optional: { deals: [...] } from scanner; otherwise fetches live deals_data.json.
// ?dry=1 previews matches without sending or marking notified.
// wishlist_freetext is never touched here — admin review only.
import { json, timingSafeEqual, listSubs, fetchDeals, matchDeal, alreadyNotified, notifiedToday, dealItemId, sendAlertEmail } from "./_alert-lib.js";

export async function onRequestPost({ request, env }) {
  if (!env.ALERT_KV) return json({ error: "alert storage not configured" }, 503);
  const token = (request.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "");
  const ok = (env.ALERT_RUN_TOKEN && timingSafeEqual(token, env.ALERT_RUN_TOKEN))
    || (env.ADMIN_TOKEN && timingSafeEqual(token, env.ADMIN_TOKEN));
  if (!ok) return json({ error: "unauthorized" }, 401);

  const dry = new URL(request.url).searchParams.get("dry") === "1";
  let deals;
  try {
    const body = await request.clone().json().catch(() => null);
    deals = body && Array.isArray(body.deals) ? body.deals : await fetchDeals(env);
  } catch (e) { return json({ error: String(e.message || e) }, 502); }

  const now = Date.now();
  const subs = (await listSubs(env)).filter((s) => s.status === "active" && s.selection_type === "db_auto");
  const results = [];
  for (const sub of subs) {
    for (const d of deals) {
      if (!matchDeal(sub, d, now)) continue;
      const itemId = dealItemId(d);
      if (!itemId || alreadyNotified(sub, itemId)) continue;
      if (notifiedToday(sub, now) >= 5) { results.push({ email: sub.email, item: itemId, skipped: "daily_cap_5" }); continue; }
      if (dry) { results.push({ email: sub.email, card: sub.card_name, item: itemId, dry: true }); continue; }
      const sent = await sendAlertEmail(env, sub, d, now, sub.key);
      if (sent) {
        sub.notified = [...(sub.notified || []), { id: itemId, at: new Date(now).toISOString() }].slice(-50);
        const { key, ...stored } = sub;
        await env.ALERT_KV.put(key, JSON.stringify(stored));
      }
      results.push({ email: sub.email, card: sub.card_name, item: itemId, sent });
    }
  }
  return json({ ok: true, dry, deals: deals.length, db_auto_active: subs.length, matches: results });
}
