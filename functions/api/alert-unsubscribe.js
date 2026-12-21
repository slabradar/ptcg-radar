// /api/alert-unsubscribe?t=<token> — per-subscription unsubscribe.
// GET shows a confirm button (email link prefetchers must not unsubscribe
// people); POST performs it, including RFC 8058 one-click from mail clients.
const html = (body, s = 200) =>
  new Response(`<!doctype html><meta charset="utf-8"><title>SlabRadar</title><body style="font-family:sans-serif;background:#0B161C;color:#fff;padding:40px">${body}</body>`,
    { status: s, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });

async function lookup(env, request) {
  if (!env.ALERT_KV) return { error: html("<p>提醒服務暫未接通。</p>", 503) };
  const t = new URL(request.url).searchParams.get("t");
  if (!t) return { error: html("<p>退訂連結唔完整。</p>", 400) };
  const key = await env.ALERT_KV.get(`unsub:${t}`);
  if (!key) return { error: html("<p>退訂連結已失效，可能已經退訂。</p>", 404) };
  const raw = await env.ALERT_KV.get(key);
  if (!raw) return { error: html("<p>搵唔到呢個提醒，可能已經退訂。</p>", 404) };
  return { t, key, sub: JSON.parse(raw) };
}

export async function onRequestGet({ request, env }) {
  const r = await lookup(env, request);
  if (r.error) return r.error;
  if (r.sub.status === "unsubscribed") {
    return html("<h2>✅ 已退訂</h2><p>呢個提醒已經退訂，唔會再寄。想再追卡隨時返 <a style='color:#10C48C' href='https://slab-radar.com'>SlabRadar</a> 設定。</p>");
  }
  return html(`<h2>退訂 SlabRadar 提醒？</h2>
<p>撳下面掣之後，呢個提醒唔會再寄 email 俾你。其他提醒不受影響。</p>
<form method="post" action="/api/alert-unsubscribe?t=${encodeURIComponent(r.t)}">
<button type="submit" style="background:#10C48C;border:0;border-radius:10px;padding:12px 20px;font-size:16px;cursor:pointer">確認退訂 / Unsubscribe</button>
</form>`);
}

export async function onRequestPost({ request, env }) {
  const r = await lookup(env, request);
  if (r.error) return r.error;
  const wasUnsubscribed = r.sub.status === "unsubscribed";
  r.sub.status = "unsubscribed";
  if (!wasUnsubscribed) {
    r.sub.unsubscribed_at = new Date().toISOString();
    r.sub.updated_at = r.sub.unsubscribed_at;
  }
  // Idempotent: the unsub:<token> mapping is kept (not deleted) so a
  // repeated POST — double tap, mail-client one-click retry — finds the
  // already-unsubscribed record and returns 200 again, never 404/500.
  if (!wasUnsubscribed) {
    await env.ALERT_KV.put(r.key, JSON.stringify(r.sub));
    if (r.sub.confirm_token) await env.ALERT_KV.delete(`confirm:${r.sub.confirm_token}`);
  }
  return html("<h2>✅ 已退訂</h2><p>呢個提醒唔會再寄。想再追卡隨時返 <a style='color:#10C48C' href='https://slab-radar.com'>SlabRadar</a> 設定。</p>");
}
