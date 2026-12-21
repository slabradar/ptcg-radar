// POST /api/alert — store subscription in ALERT_KV, double opt-in via Resend if configured.
// db_auto (existing pool card) auto-sends via /api/alert-run; wishlist_freetext waits for admin review.
// Sender is alert@slab-radar.com (Resend-verified domain), never Gmail.
import { checkRateLimit, hashForRateLimit, unsubscribeUrl, countActiveAlerts, MAX_ACTIVE_ALERTS } from "./_alert-lib.js";
export async function onRequestPost({ request, env }) {
  const json = (b, s = 200) =>
    new Response(JSON.stringify(b), { status: s, headers: { "Content-Type": "application/json" } });
  let d;
  try { d = await request.json(); } catch { return json({ error: "bad json" }, 400); }
  const email = String(d.email || "").trim().toLowerCase();
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return json({ error: "invalid email" }, 400);
  if (!env.ALERT_KV) return json({ error: "alert storage not configured" }, 503);

  const locale = d.locale === "en" ? "en" : "zh";
  const msg = (zh, en) => (locale === "en" ? en : zh);
  // Rate limit (KV, 1-hour fixed window): max 5 signup attempts per email
  // per hour and 10 per IP per hour (IP stored only as a truncated hash).
  const hour = new Date().toISOString().slice(0, 13);
  const ipHash = await hashForRateLimit(request.headers.get("CF-Connecting-IP") || "unknown");
  if (!await checkRateLimit(env, `alert:email:${hour}:${email}`, 5, 3600)
      || !await checkRateLimit(env, `alert:ip:${hour}:${ipHash}`, 10, 3600)) {
    return json({ error: "rate_limited",
      message: msg("提交太頻密，請一小時後再試。", "Too many alert signups. Please try again in an hour.") }, 429);
  }
  const selectionType = ["db_auto", "wishlist_freetext"].includes(d.selection_type) ? d.selection_type : "wishlist_freetext";
  const trigger = ["ending_2h", "bin_low", "ending_2h_or_bin"].includes(d.trigger) ? d.trigger : "ending_2h_or_bin";
  const price = (v) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Number(v) : null);

  const cardId = String(d.card_key || d.card_name || "wishlist").slice(0, 200);
  const key = `alert:${email}:${cardId}`;
  const existingRaw = await env.ALERT_KV.get(key);
  const existing = existingRaw ? JSON.parse(existingRaw) : null;

  // Same email + card_key already active: only the price cap changes.
  // No re-confirmation, no other field is touched, and the active-alert
  // cap below does not block updating an alert you already have.
  if (existing && existing.status === "active") {
    existing.max_price_hkd = price(d.max_price_hkd);
    existing.max_price_usd = price(d.max_price_usd);
    existing.updated_at = new Date().toISOString();
    await env.ALERT_KV.put(key, JSON.stringify(existing));
    return json({ ok: true, status: "active", updated: true, confirmation_sent: false,
      manual_review: existing.selection_type !== "db_auto" });
  }
  // Free cap: at most MAX_ACTIVE_ALERTS active alerts per email. Updating
  // an existing pending alert for the same card is not a new slot.
  if (!(existing && existing.status === "pending_confirm")
      && await countActiveAlerts(env, email) >= MAX_ACTIVE_ALERTS) {
    return json({ error: "max_active_alerts",
      message: msg(`你已有 ${MAX_ACTIVE_ALERTS} 個啟用中提醒，請先取消舊提醒再加新嘅。`,
                   `You already have ${MAX_ACTIVE_ALERTS} active alerts. Please cancel an old alert before adding a new one.`) }, 400);
  }

  const sub = {
    email,
    selection_type: selectionType,
    card_key: d.card_key ? String(d.card_key).slice(0, 200) : null,
    card_name: d.card_name ? String(d.card_name).slice(0, 200) : null,
    series: d.series ? String(d.series).slice(0, 120) : null,
    number: d.number ? String(d.number).slice(0, 60) : null,
    trigger,
    max_price_hkd: price(d.max_price_hkd),
    max_price_usd: price(d.max_price_usd),
    locale,
    status: existing && existing.status === "active" ? "active" : "pending_confirm",
    unsubscribe_token: existing?.unsubscribe_token || crypto.randomUUID(),
    confirm_token: existing ? existing.confirm_token : crypto.randomUUID(),
    created_at: existing ? existing.created_at : new Date().toISOString(),
    updated_at: new Date().toISOString(),
    notified: existing ? (existing.notified || []) : [],
  };
  await env.ALERT_KV.put(key, JSON.stringify(sub));
  await env.ALERT_KV.put(`unsub:${sub.unsubscribe_token}`, key);
  if (sub.status === "pending_confirm") {
    await env.ALERT_KV.put(`confirm:${sub.confirm_token}`, key, { expirationTtl: 60 * 60 * 24 * 7 });
  }

  let confirmation_sent = false;
  if (env.RESEND_API_KEY && sub.status === "pending_confirm") {
    const res = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${env.RESEND_API_KEY}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        from: env.ALERT_FROM || "SlabRadar <alert@slab-radar.com>",
        reply_to: "slabradar.hk@gmail.com",
        to: email,
        subject: sub.locale === "en" ? "Confirm your SlabRadar deal alert" : "確認 SlabRadar 截標提醒",
        headers: { "List-Unsubscribe": `<${unsubscribeUrl(sub)}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" },
        text: sub.locale === "en"
          ? `You set a SlabRadar deal alert${sub.card_name ? ` for ${sub.card_name}` : ""}.\nConfirm (valid 7 days): https://slab-radar.com/api/alert-confirm?t=${encodeURIComponent(sub.confirm_token)}\nIf this was not you, ignore this email.\nUnsubscribe: ${unsubscribeUrl(sub)}`
          : `你設定咗 SlabRadar 低水截標提醒${sub.card_name ? `：${sub.card_name}` : ""}。\n確認提醒（7 日內有效）：https://slab-radar.com/api/alert-confirm?t=${encodeURIComponent(sub.confirm_token)}\n唔係你設定嘅話，唔使理呢封信。\n退訂：${unsubscribeUrl(sub)}`,
        html: sub.locale === "en"
          ? `<p>You set a SlabRadar deal alert${sub.card_name ? ` for ${String(sub.card_name).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}` : ""}.</p><p><a href="https://slab-radar.com/api/alert-confirm?t=${encodeURIComponent(sub.confirm_token)}">Tap here to confirm</a> (valid 7 days).</p><p>If this was not you, ignore this email.</p><p style="color:#888"><a href="${unsubscribeUrl(sub)}">Unsubscribe</a></p>`
          : `<p>你設定咗 SlabRadar 低水截標提醒${sub.card_name ? `：${String(sub.card_name).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}` : ""}。</p><p><a href="https://slab-radar.com/api/alert-confirm?t=${encodeURIComponent(sub.confirm_token)}">撳呢度確認提醒</a>（7 日內有效）</p><p>唔係你設定嘅話，唔使理呢封信。</p><p style="color:#888"><a href="${unsubscribeUrl(sub)}">退訂呢個提醒</a></p>`,
      }),
    });
    confirmation_sent = res.ok;
  }
  return json({ ok: true, status: sub.status, confirmation_sent, manual_review: sub.selection_type !== "db_auto" });
}
