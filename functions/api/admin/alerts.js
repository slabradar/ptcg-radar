// /api/admin/alerts — Lau-only review queue. Auth: Bearer env.ADMIN_TOKEN.
// GET: all subscriptions + wishlist queue with fuzzy deal suggestions.
// POST actions: approve_send | dismiss | map | pause | resume | delete
import { json, requireAdmin, listSubs, fetchDeals, wishlistScore, dealItemId, dealCardKey, dealTotalHkd, dealJpHkd, sendAlertEmail, alreadyNotified } from "../_alert-lib.js";

const dealView = (d) => ({
  item_id: dealItemId(d), card_key: dealCardKey(d), card_name: d.card_name,
  series: d.series || "", number: d.search_key || "", listing_type: d.listing_type || "AUCTION",
  total_hkd: Math.round(dealTotalHkd(d)), jp_hkd: Math.round(dealJpHkd(d)),
  jp_type: d.snkr_price_type || "SOLD", hours_left: d.hours_left ?? null, item_end_time: d.item_end_time || null,
});

export async function onRequestGet({ request, env }) {
  const denied = requireAdmin(request, env); if (denied) return json(denied, denied.status);
  if (!env.ALERT_KV) return json({ error: "alert storage not configured" }, 503);
  const [subs, deals] = await Promise.all([listSubs(env), fetchDeals(env).catch(() => [])]);
  const wishlist = subs
    .filter((s) => s.selection_type === "wishlist_freetext" && s.status === "active")
    .map((s) => ({
      ...s, confirm_token: undefined, unsubscribe_token: undefined,
      suggestions: deals
        .map((d) => ({ score: wishlistScore(s.card_name, d), deal: dealView(d) }))
        .filter((x) => x.score >= 0.5 && !alreadyNotified(s, x.deal.item_id) && !(s.dismissed || []).includes(x.deal.item_id))
        .sort((a, b) => b.score - a.score).slice(0, 5),
    }));
  return json({
    ok: true, deals_live: deals.length,
    counts: {
      total: subs.length,
      active: subs.filter((s) => s.status === "active").length,
      db_auto: subs.filter((s) => s.selection_type === "db_auto").length,
      wishlist_pending_review: wishlist.length,
    },
    wishlist,
    subs: subs.map((s) => ({ ...s, confirm_token: undefined, unsubscribe_token: undefined })),
  });
}

export async function onRequestPost({ request, env }) {
  const denied = requireAdmin(request, env); if (denied) return json(denied, denied.status);
  if (!env.ALERT_KV) return json({ error: "alert storage not configured" }, 503);
  let d; try { d = await request.json(); } catch { return json({ error: "bad json" }, 400); }
  const raw = d.key ? await env.ALERT_KV.get(d.key) : null;
  if (!raw) return json({ error: "subscription not found" }, 404);
  const sub = JSON.parse(raw);

  if (d.action === "delete") { await env.ALERT_KV.delete(d.key); return json({ ok: true, deleted: d.key }); }
  if (d.action === "pause") sub.status = "paused";
  else if (d.action === "resume") sub.status = "active";
  else if (d.action === "dismiss") {
    sub.dismissed = [...new Set([...(sub.dismissed || []), String(d.item_id)])].slice(-50);
  } else if (d.action === "map") {
    // Lau maps wishlist text to an existing pool card -> becomes db_auto, future matches auto-send.
    if (!d.card_key) return json({ error: "card_key required" }, 400);
    sub.selection_type = "db_auto";
    sub.card_key = d.card_key;
    sub.mapped_from_wishlist = sub.card_name;
    if (d.card_name) sub.card_name = d.card_name;
    if (d.series) sub.series = d.series;
    if (d.number) sub.number = d.number;
    sub.mapped_at = new Date().toISOString();
  } else if (d.action === "approve_send") {
    const deals = await fetchDeals(env);
    const deal = deals.find((x) => dealItemId(x) === String(d.item_id));
    if (!deal) return json({ error: "deal no longer live" }, 410);
    if (alreadyNotified(sub, String(d.item_id))) return json({ error: "already notified" }, 409);
    const sent = await sendAlertEmail(env, sub, deal, Date.now(), d.key);
    if (!sent) return json({ error: "send failed (Resend)" }, 502);
    sub.notified = [...(sub.notified || []), { id: String(d.item_id), at: new Date().toISOString(), manual: true }].slice(-50);
  } else return json({ error: "unknown action" }, 400);

  sub.updated_at = new Date().toISOString();
  await env.ALERT_KV.put(d.key, JSON.stringify(sub));
  return json({ ok: true, action: d.action, status: sub.status, selection_type: sub.selection_type });
}
