// Cloudflare Pages Function: POST /api/waitlist
// Requires a KV namespace bound as WAITLIST_KV in the Pages project settings.
// Without the binding this returns 503 honestly instead of pretending to store.
export async function onRequestPost(context) {
  const { request, env } = context;
  let body;
  try { body = await request.json(); } catch { return json({ error: "Invalid request." }, 400); }
  const email = String(body.email || "").trim().toLowerCase();
  const slug = String(body.card_slug || "").trim();
  const intent = String(body.pay_intent || "").trim();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || email.length > 254) {
    return json({ error: "Please enter a valid email." }, 400);
  }
  if (!/^[a-z0-9-]{3,120}$/.test(slug)) return json({ error: "Invalid card." }, 400);
  if (!["yes", "maybe", "no"].includes(intent)) return json({ error: "Please answer the US$9 question." }, 400);
  if (!env.WAITLIST_KV) return json({ error: "Signup is not available yet. Please try again later." }, 503);
  const key = `waitlist:${email}:${slug}`;
  await env.WAITLIST_KV.put(key, JSON.stringify({
    email, card_slug: slug, pay_intent: intent,
    created_at: new Date().toISOString(),
  }));
  return json({ ok: true }, 200);
}
function json(obj, status) {
  return new Response(JSON.stringify(obj), {
    status, headers: { "content-type": "application/json" },
  });
}
