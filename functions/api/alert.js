// POST /api/alert — store subscription in ALERT_KV, double opt-in via Resend if configured.
// db_auto (existing pool card) auto-sends via /api/alert-run; wishlist_freetext waits for admin review.
// Sender is alert@slab-radar.com (Resend-verified domain), never Gmail.
export async function onRequestPost({ request, env }) {
  const json = (b, s = 200) =>
    new Response(JSON.stringify(b), { status: s, headers: { "Content-Type": "application/json" } });
  let d;
  try { d = await request.json(); } catch { return json({ error: "bad json" }, 400); }
  const email = String(d.email || "").trim().toLowerCase();
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return json({ error: "invalid email" }, 400);
  if (!env.ALERT_KV) return json({ error: "alert storage not configured" }, 503);

  const cardId = String(d.card_key || d.card_name || "wishlist").slice(0, 200);
  const key = `alert:${email}:${cardId}`;
  const existingRaw = await env.ALERT_KV.get(key);
  const existing = existingRaw ? JSON.parse(existingRaw) : null;

  const sub = {
    email,
    selection_type: d.selection_type || null,
    card_key: d.card_key || null,
    card_name: d.card_name || null,
    series: d.series || null,
    number: d.number || null,
    trigger: d.trigger || null,
    max_price_hkd: d.max_price_hkd ?? null,
    max_price_usd: d.max_price_usd ?? null,
    locale: d.locale || "zh",
    status: existing ? existing.status : "pending_confirm",
    confirm_token: existing ? existing.confirm_token : crypto.randomUUID(),
    created_at: existing ? existing.created_at : new Date().toISOString(),
    updated_at: new Date().toISOString(),
    notified: existing ? (existing.notified || []) : [],
  };
  await env.ALERT_KV.put(key, JSON.stringify(sub));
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
        subject: "確認 SlabRadar 截標提醒",
        html: `<p>你設定咗 SlabRadar 低水截標提醒${sub.card_name ? `：${String(sub.card_name).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}` : ""}。</p><p><a href="https://slab-radar.com/api/alert-confirm?t=${encodeURIComponent(sub.confirm_token)}">撳呢度確認提醒</a>（7 日內有效）</p><p>唔係你設定嘅話，唔使理呢封信。</p>`,
      }),
    });
    confirmation_sent = res.ok;
  }
  return json({ ok: true, status: sub.status, confirmation_sent, manual_review: sub.selection_type !== "db_auto" });
}
