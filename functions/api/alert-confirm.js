// GET /api/alert-confirm?t=<random token> — double opt-in confirmation.
export async function onRequestGet({ request, env }) {
  const html = (body, s = 200) =>
    new Response(`<!doctype html><meta charset="utf-8"><title>SlabRadar</title><body style="font-family:sans-serif;background:#0B161C;color:#fff;padding:40px">${body}</body>`,
      { status: s, headers: { "Content-Type": "text/html; charset=utf-8" } });
  if (!env.ALERT_KV) return html("<p>提醒服務暫未接通。</p>", 503);
  const t = new URL(request.url).searchParams.get("t");
  if (!t) return html("<p>確認連結唔完整。</p>", 400);
  const key = await env.ALERT_KV.get(`confirm:${t}`);
  if (!key) return html("<p>確認連結已過期或無效，請重新設定提醒。</p>", 404);
  const raw = await env.ALERT_KV.get(key);
  if (!raw) return html("<p>搵唔到呢個提醒，請重新設定。</p>", 404);
  const sub = JSON.parse(raw);
  sub.status = "active";
  sub.confirmed_at = new Date().toISOString();
  await env.ALERT_KV.put(key, JSON.stringify(sub));
  await env.ALERT_KV.delete(`confirm:${t}`);
  return html("<h2>✅ 已確認</h2><p>SlabRadar 有啱你設定嘅低水盤時會通知你。</p><p><a style='color:#10C48C' href='https://slab-radar.com'>返 SlabRadar</a></p>");
}
