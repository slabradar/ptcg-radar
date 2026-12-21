// Shared helpers for SlabRadar alert auto-match + admin review.
// db_auto subscriptions (card picked from existing pool) auto-send on match.
// wishlist_freetext subscriptions NEVER auto-send: they wait in the admin
// review queue until Lau approves a deal or maps them to a card_key.
export const EPN_CAMP_ID = "5339265301";

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export function timingSafeEqual(a, b) {
  const x = new TextEncoder().encode(String(a || ""));
  const y = new TextEncoder().encode(String(b || ""));
  if (!x.length || x.length !== y.length) return false;
  let diff = 0;
  for (let i = 0; i < x.length; i++) diff |= x[i] ^ y[i];
  return diff === 0;
}

// Admin auth: Bearer token vs env.ADMIN_TOKEN (Pages secret, set by Lau).
// Fail closed: no secret configured -> 503, never open.
export function requireAdmin(request, env) {
  if (!env.ADMIN_TOKEN) return { error: "admin not configured", status: 503 };
  const token = (request.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "");
  if (!timingSafeEqual(token, env.ADMIN_TOKEN)) return { error: "unauthorized", status: 401 };
  return null;
}

export const json = (b, s = 200) => new Response(JSON.stringify(b), {
  status: s,
  headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
});

const norm = (v) => String(v || "").trim().toUpperCase().replace(/\s+/g, " ");

// Must mirror frontend alertPoolKey(): `${series}|${search_key}` (uppercased).
export function dealCardKey(d) {
  const num = norm(d.search_key);
  return num ? `${norm(d.series)}|${num}` : null;
}

export function dealTotalHkd(d) {
  return Number(d.ebay_current_hkd || 0) + Number(d.ebay_shipping_hkd || 0);
}
export function dealJpHkd(d) {
  return Number(d.snkr_ref_hkd ?? d.snkr_last_sold_hkd ?? 0);
}
export function dealItemId(d) {
  const m = String(d.ebay_item_id || "").match(/(\d{9,15})/);
  return m ? m[1] : String(d.ebay_item_id || "");
}
export function remainingHours(d, nowMs) {
  if (d.item_end_time) {
    const ms = Date.parse(d.item_end_time);
    if (Number.isFinite(ms)) return (ms - nowMs) / 3600000;
  }
  return typeof d.hours_left === "number" ? d.hours_left : null;
}

// Pure match test for one db_auto subscription against one live deal.
export function matchDeal(sub, d, nowMs = Date.now()) {
  if (!sub || sub.status !== "active") return false;
  if (sub.selection_type !== "db_auto" || !sub.card_key) return false;
  if (dealCardKey(d) !== norm(sub.card_key)) return false;
  const total = dealTotalHkd(d), jp = dealJpHkd(d);
  if (!total || !jp || total > jp * 0.92) return false; // >=8% below JP ref
  if (sub.max_price_hkd != null && total > Number(sub.max_price_hkd)) return false;
  if (sub.trigger === "bin_low") return d.listing_type === "BIN";
  // default ending_2h: auction closing within 2h, not yet closed
  if (d.listing_type === "BIN") return false;
  const left = remainingHours(d, nowMs);
  return left !== null && left > 0 && left <= 2;
}

export function alreadyNotified(sub, itemId) {
  return (sub.notified || []).some((n) => (typeof n === "string" ? n : n.id) === itemId);
}
export function notifiedToday(sub, nowMs = Date.now()) {
  const day = new Date(nowMs).toISOString().slice(0, 10);
  return (sub.notified || []).filter((n) => typeof n === "object" && String(n.at || "").startsWith(day)).length;
}

export function ebayAlertUrl(d) {
  const id = dealItemId(d);
  const cid = `srAlert${String(d.search_key || "card").replace(/[^a-zA-Z0-9]/g, "").slice(0, 16)}`;
  return `https://www.ebay.com/itm/${encodeURIComponent(id)}?mkcid=1&mkrid=711-53200-19255-0&siteid=0&campid=${EPN_CAMP_ID}&customid=${encodeURIComponent(cid)}&toolid=10001&mkevt=1`;
}

export async function sendAlertEmail(env, sub, d, nowMs = Date.now()) {
  if (!env.RESEND_API_KEY) return false;
  const total = Math.round(dealTotalHkd(d)), jp = Math.round(dealJpHkd(d));
  const off = jp ? Math.round((1 - total / jp) * 100) : 0;
  const left = remainingHours(d, nowMs);
  const leftTxt = d.listing_type === "BIN" ? "一口價（BIN）"
    : left !== null ? `剩 ${Math.floor(left)}h ${String(Math.round((left % 1) * 60)).padStart(2, "0")}m 截標` : "快將截標";
  const name = esc(sub.card_name || d.card_name || "你追蹤嘅卡");
  const res = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: { Authorization: `Bearer ${env.RESEND_API_KEY}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      from: env.ALERT_FROM || "SlabRadar <alert@slab-radar.com>",
      reply_to: "slabradar.hk@gmail.com",
      to: sub.email,
      subject: `🔔 ${sub.card_name || d.card_name} 低水 ${leftTxt}｜SlabRadar`,
      html: `<p><strong>${name}</strong> 有低水盤：${esc(leftTxt)}。</p>`
        + `<p>eBay 連運費 HK$${total.toLocaleString()}｜日本${d.snkr_price_type === "ASK" ? " ASK 掛盤價" : " SOLD 成交價"} HK$${jp.toLocaleString()}（平 ${off}%）</p>`
        + `<p><a href="${ebayAlertUrl(d)}">去 eBay 睇現價 →</a></p>`
        + `<p style="color:#888">拍賣現價未截標，最終成交價可能變。SlabRadar 每 30 分鐘掃描。</p>`,
    }),
  });
  return res.ok;
}

export async function listSubs(env) {
  const subs = [];
  let cursor;
  do {
    const page = await env.ALERT_KV.list({ prefix: "alert:", cursor });
    for (const k of page.keys) {
      const raw = await env.ALERT_KV.get(k.name);
      if (raw) subs.push({ key: k.name, ...JSON.parse(raw) });
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  return subs;
}

export async function fetchDeals(env) {
  const url = env.DEALS_DATA_URL || "https://slab-radar.com/deals_data.json";
  const res = await fetch(`${url}?t=${Date.now()}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`deals_data HTTP ${res.status}`);
  const data = await res.json();
  return Array.isArray(data.auction_deals) ? data.auction_deals : [];
}

// Fuzzy suggestion score for wishlist review only (never auto-send).
export function wishlistScore(text, d) {
  const toks = String(text || "").toLowerCase().split(/[^a-z0-9/]+/).filter((t) => t.length > 1);
  if (!toks.length) return 0;
  const hay = `${d.card_name || ""} ${d.series || ""} ${d.search_key || ""}`.toLowerCase();
  return toks.filter((t) => hay.includes(t)).length / toks.length;
}
