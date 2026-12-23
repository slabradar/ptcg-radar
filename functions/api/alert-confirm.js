// GET /api/alert-confirm?t=<random token> — double opt-in confirmation.
// Tracking-only addition (2026-12-23): the landing page fires one Umami
// event (alert_confirm_success / alert_confirm_error) so double opt-in
// drop-off is measurable. Confirmation logic below is unchanged.
// Privacy: the token in ?t= must never reach Umami — auto pageview is off
// (data-auto-track="false") and the query string is stripped via
// history.replaceState before track() reads location.href.
import { countActiveAlerts, MAX_ACTIVE_ALERTS } from "./_alert-lib.js";
const UMAMI_WEBSITE_ID = "e7a5bc49-6507-45b6-a2d9-d127030d81a0";
export async function onRequestGet({ request, env }) {
  const html = (body, s = 200, event = "alert_confirm_error", props = {}) => {
    const payload = JSON.stringify({ page_type: "confirm", status: s, ...props });
    const track = `<script>try{history.replaceState(null,"",location.pathname);}catch(_){}</script>`
      + `<script defer src="https://cloud.umami.is/script.js" data-website-id="${UMAMI_WEBSITE_ID}" data-auto-track="false" onload="try{window.umami&&window.umami.track('${event}',${payload});}catch(_){}"></script>`;
    return new Response(`<!doctype html><meta charset="utf-8"><title>SlabRadar</title><body style="font-family:sans-serif;background:#0B161C;color:#fff;padding:40px">${body}${track}</body>`,
      { status: s, headers: { "Content-Type": "text/html; charset=utf-8" } });
  };
  if (!env.ALERT_KV) return html("<p>提醒服務暫未接通。</p>", 503, "alert_confirm_error", { reason: "service_unavailable" });
  const t = new URL(request.url).searchParams.get("t");
  if (!t) return html("<p>確認連結唔完整。</p>", 400, "alert_confirm_error", { reason: "missing_token" });
  const key = await env.ALERT_KV.get(`confirm:${t}`);
  if (!key) return html("<p>確認連結已過期或無效，請重新設定提醒。</p>", 404, "alert_confirm_error", { reason: "expired_or_invalid" });
  const raw = await env.ALERT_KV.get(key);
  if (!raw) return html("<p>搵唔到呢個提醒，請重新設定。</p>", 404, "alert_confirm_error", { reason: "not_found" });
  const sub = JSON.parse(raw);
  if (sub.status === "unsubscribed") return html("<p>呢個提醒已退訂，唔會再寄。想重新設定請返 SlabRadar。</p>", 410, "alert_confirm_error", { reason: "unsubscribed", locale: sub.locale || "zh" });
  if (sub.status === "active") return html("<h2>✅ 已確認</h2><p>呢個提醒已經啟用。</p><p><a style='color:#10C48C' href='https://slab-radar.com'>返 SlabRadar</a></p>", 200, "alert_confirm_success", { already_active: true, locale: sub.locale || "zh" });
  // Active cap is also enforced here so pending alerts cannot bypass it:
  // confirming a 4th alert while 3 are active is refused, not activated.
  if (await countActiveAlerts(env, sub.email) >= MAX_ACTIVE_ALERTS) {
    return html(sub.locale === "en"
      ? `<p>You already have ${MAX_ACTIVE_ALERTS} active alerts. Please cancel an old alert (unsubscribe link in its emails) before confirming a new one.</p>`
      : `<p>你已有 ${MAX_ACTIVE_ALERTS} 個啟用中提醒，請先取消舊提醒（用舊提醒信入面嘅退訂連結），再確認呢個。</p>`, 400, "alert_confirm_error", { reason: "cap_reached", locale: sub.locale || "zh" });
  }
  sub.status = "active";
  sub.confirmed_at = new Date().toISOString();
  await env.ALERT_KV.put(key, JSON.stringify(sub));
  await env.ALERT_KV.delete(`confirm:${t}`);
  return html("<h2>✅ 已確認</h2><p>SlabRadar 有啱你設定嘅低水盤時會通知你。</p><p><a style='color:#10C48C' href='https://slab-radar.com'>返 SlabRadar</a></p>", 200, "alert_confirm_success", { already_active: false, locale: sub.locale || "zh" });
}
