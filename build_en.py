#!/usr/bin/env python3
"""Generate SlabRadar English pages (/en/) from deals_data.json + en_cards.json.

Static generation only: no scanner logic is touched. Run after each scan so
card pages stay current; cards without a live deal remain as price pages.
"""
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
SITE = "https://slab-radar.com"
EPN_CAMP_ID = "5339265301"
UMAMI_ID = "e7a5bc49-6507-45b6-a2d9-d127030d81a0"


def esc(v):
    return html.escape(str(v), quote=True)


def usd(hkd, rate):
    return hkd / rate if rate else 0


def money(v):
    return f"${v:,.0f}" if v >= 100 else f"${v:,.2f}"


def custom_id(slug):
    # Existing site convention (index.html buildCustomId): alnum, max 64 chars.
    return ("en" + re.sub(r"[^a-zA-Z0-9]", "", slug))[:64]


def ebay_url(deal, slug):
    cid = custom_id(slug)
    item = re.sub(r"\D", "", str(deal.get("ebay_item_id") or ""))
    if item:
        return (f"https://www.ebay.com/itm/{item}?mkcid=1&mkrid=711-53200-19255-0"
                f"&siteid=0&campid={EPN_CAMP_ID}&customid={cid}&toolid=10001&mkevt=1")
    q = quote(f"{deal.get('card_name','pokemon japanese psa 10')}")
    return (f"https://www.ebay.com/sch/i.html?_nkw={q}&_sop=15&mkcid=1"
            f"&mkrid=711-53200-19255-0&siteid=0&campid={EPN_CAMP_ID}"
            f"&customid={cid}&toolid=10001&mkevt=1")


def ebay_search_url(card):
    q = quote(f"pokemon japanese {card['english_name']} {card['card_number']} psa 10")
    return (f"https://www.ebay.com/sch/i.html?_nkw={q}&_sop=15&mkcid=1"
            f"&mkrid=711-53200-19255-0&siteid=0&campid={EPN_CAMP_ID}"
            f"&customid={custom_id(card['slug'])}&toolid=10001&mkevt=1")


CSS = """
:root{--bg:#0B161C;--surface:#101f28;--surface2:#0d1a22;--border:#1e3442;--text:#e8f1f4;--muted:#9db4bf;--green:#10C48C;--amber:#f5a623}
*{box-sizing:border-box;margin:0;padding:0}html{-webkit-text-size-adjust:100%}
body{background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;line-height:1.55}
a{color:var(--green)}img{max-width:100%}
header{position:sticky;top:0;z-index:20;background:rgba(11,22,28,.94);border-bottom:1px solid var(--border)}
.nav{max-width:1120px;margin:auto;padding:12px 18px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;color:var(--text);text-decoration:none;font-weight:800;font-size:19px}
.brand img{width:36px;height:36px;border-radius:9px}
.nav nav{margin-left:auto;display:flex;gap:16px;flex-wrap:wrap}.nav nav a{color:var(--muted);text-decoration:none;font-weight:600}
main{max-width:1120px;margin:auto;padding:26px 18px 70px}
.hero h1{font-size:clamp(30px,6vw,52px);line-height:1.08;max-width:760px}
.hero p{color:var(--muted);max-width:720px;margin-top:14px;font-size:17px}
.trust{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:26px 0}
.trust div,.panel,.card{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:16px}
.trust b{display:block}.trust span{color:var(--muted);font-size:14px}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0}
.filters button{background:var(--surface);color:var(--muted);border:1px solid var(--border);border-radius:999px;padding:8px 16px;font:inherit;font-weight:700;cursor:pointer}
.filters button.active{background:var(--green);color:#04231a;border-color:var(--green)}
.searchbar{margin:14px 0 0}.searchbar input{width:100%;padding:13px 16px;border-radius:999px;border:1px solid var(--border);background:var(--surface);color:var(--text);font:inherit}.searchbar input:focus{outline:2px solid var(--green);outline-offset:2px}.resultcount{color:var(--muted);font-size:13px;margin:8px 2px 0}.featuredlinks{display:flex;flex-wrap:wrap;gap:8px}.featuredlinks a{border:1px solid var(--border);background:var(--surface);border-radius:999px;padding:7px 12px;color:var(--text);text-decoration:none;font-size:13px;font-weight:700}
.controls{display:flex;gap:10px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.controls .filters{margin:18px 0}
.sortbox{display:flex;gap:8px;align-items:center;color:var(--muted);font-weight:700}
.sortbox select{background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:999px;padding:8px 14px;font:inherit;font-weight:700;cursor:pointer}
.ends{color:var(--amber);font-weight:800;font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:16px}
.card{display:flex;flex-direction:column;gap:10px}
.card .thumb{display:block;text-align:center;background:var(--surface2);border-radius:12px;padding:10px}
.card .thumb img{height:230px;width:auto;object-fit:contain}
.card h2,.card h3{font-size:18px;line-height:1.25}.card h2 a,.card h3 a{color:var(--text);text-decoration:none}
.meta{color:var(--muted);font-size:13px}
.prices{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.price{background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:10px}
.price small{display:block;color:var(--muted);font-size:12px}.price strong{font-size:20px}
.badge{display:inline-block;border-radius:999px;padding:2px 9px;font-size:12px;font-weight:800}
.sold{background:rgba(16,196,140,.16);color:var(--green);border:1px solid var(--green)}
.ask{background:rgba(245,166,35,.14);color:var(--amber);border:1px solid var(--amber)}
.deal{color:var(--green);font-weight:800}
.jp-short{display:none}
.guide{display:inline-block;font-size:11px;font-weight:800;color:var(--green);border:1px solid var(--green);border-radius:999px;padding:1px 8px;text-decoration:none}
.listings{font-size:13px}.listings summary{cursor:pointer;color:var(--green);font-weight:800;list-style:none}.listings summary::-webkit-details-marker{display:none}.listings ul{list-style:none;margin-top:8px;display:grid;gap:6px}.listings li{display:flex;justify-content:space-between;gap:8px;align-items:center;background:var(--surface2);border:1px solid var(--border);border-radius:9px;padding:7px 9px}.listings li a{font-weight:800;text-decoration:none;white-space:nowrap}.listings .lmeta{color:var(--muted)}.nodeal{color:var(--muted);font-weight:700}
.cta{display:flex;gap:10px;flex-wrap:wrap;margin-top:auto}
.btn{display:inline-flex;align-items:center;justify-content:center;background:var(--green);color:#04231a!important;text-decoration:none;font-weight:800;border-radius:999px;padding:11px 18px;border:1px solid var(--green)}
.btn.secondary{background:transparent;color:var(--green)!important}
.crumb{color:var(--muted);font-size:14px;margin-bottom:14px;overflow-wrap:anywhere}
.crumb a{color:var(--muted)}
.cardpage{display:grid;grid-template-columns:minmax(0,420px) 1fr;gap:26px;align-items:start}
.bigslab{background:var(--surface);border:1px solid var(--border);border-radius:18px;padding:16px;text-align:center}
.bigslab img{width:auto;height:auto;max-height:520px;object-fit:contain}
h1.cardtitle{font-size:clamp(28px,5vw,42px);line-height:1.12}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}
.chip{border:1px solid var(--border);border-radius:999px;padding:4px 11px;color:var(--muted);font-size:13px;font-weight:700}
.banner{border:1px solid var(--green);background:rgba(16,196,140,.12);border-radius:14px;padding:14px 16px;font-weight:800;margin:16px 0}
table{width:100%;border-collapse:collapse;margin:16px 0}td,th{border-bottom:1px solid var(--border);padding:10px 6px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600;width:42%}
.disclosure,.note{color:var(--muted);font-size:13px;margin-top:12px}
form.waitlist{display:grid;gap:10px;margin-top:12px}
form.waitlist input[type=email]{width:100%;padding:12px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);font:inherit}
form.waitlist label{display:block;color:var(--muted)}
footer{border-top:1px solid var(--border);color:var(--muted);padding:26px 18px;max-width:1120px;margin:auto;font-size:14px}
section.block{margin-top:42px}section.block h2{margin-bottom:12px}
.faq details{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 16px;margin-bottom:10px}
.faq summary{font-weight:800;cursor:pointer}.faq p{color:var(--muted);margin-top:8px}
@media(max-width:860px){
 .trust{grid-template-columns:1fr}
 .cardpage{grid-template-columns:1fr}
 .bigslab img{max-height:260px}
 .cta{flex-direction:column}.cta .btn{width:100%}
 .prices{grid-template-columns:1fr 1fr}
}
@media(max-width:640px){
 .nav{padding:8px 12px;flex-wrap:nowrap}
 .brand{font-size:17px}.brand img{width:30px;height:30px}
 .nav nav{gap:12px;flex-wrap:nowrap;font-size:14px}
 .nav nav a[href="/en/#how"],.nav nav a[href="/en/#faq"]{display:none}
 main{padding:14px 12px 56px}
 .hero h1{font-size:25px;line-height:1.15}
 .hero p{font-size:14px;line-height:1.45;margin-top:8px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
 .hero .trust{display:flex;flex-wrap:wrap;gap:5px;margin:12px 0 4px}
 .hero .trust div{padding:4px 8px;border-radius:999px}
 .hero .trust b{display:inline;font-size:10.5px;white-space:nowrap}
 .hero .trust span{display:none}
 #deals h2{font-size:20px;margin-top:10px}
 .searchbar{margin-top:10px}.searchbar input{padding:11px 14px;font-size:16px}
 .controls{flex-wrap:nowrap}
 .controls .filters{margin:10px 0;gap:5px;flex-wrap:nowrap}
 .filters button{padding:6px 8px;font-size:12.5px;white-space:nowrap}
 .sortbox{font-size:13px;gap:5px}
 .sortbox select{padding:6px 6px;font-size:12.5px;max-width:106px}
 .ends{font-size:11.5px}
 .grid{grid-template-columns:1fr 1fr;gap:10px}
 .card{padding:10px;gap:6px;border-radius:13px;min-width:0}
 .card .thumb{padding:4px;border-radius:9px}
 .card .thumb img{height:92px}
 .card h2,.card h3{font-size:13.5px;line-height:1.3;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;min-height:53px}
 .meta{font-size:11.5px}
 .card .prices{display:block}
 .card .price{background:none;border:0;padding:0;border-radius:0;min-width:0}
 .card .price-ebay small{display:none}
 .card .price-ebay strong{font-size:20px;white-space:nowrap}
 .card .price-jp{margin-top:1px;color:var(--muted);font-size:12px}
 .card .price-jp small{display:inline;font-size:12px}
 .card .jp-long{display:none}
 .card .jp-short{display:inline}
 .card .price-jp strong{font-size:12.5px;font-weight:700;color:var(--muted);white-space:nowrap}
 .badge{font-size:10.5px;padding:2px 7px}
 .deal,.nodeal{font-size:12.5px;line-height:1.4}
 .card .btn{padding:9px 6px;font-size:13.5px;width:100%}
}
"""

JS = """
document.querySelectorAll('[data-track]').forEach(function(el){
 el.addEventListener('click',function(){
  if(window.umami&&window.umami.track){
   window.umami.track(el.dataset.track,{locale:'en',card_slug:el.dataset.slug||'',listing_type:el.dataset.listing||'',benchmark_type:el.dataset.benchmark||''});
  }
 });
});
var activeFilter='all';
function applyFilters(){
 var q=((document.getElementById('deal-search')||{}).value||'').trim().toLowerCase();
 var shown=0,listings=0;
 document.querySelectorAll('#deals [data-listing-card]').forEach(function(card){
  var types=(card.dataset.listingCard||'').split(' ');
  var ok=(activeFilter==='all'||types.indexOf(activeFilter)>-1)&&(!q||(card.dataset.search||'').indexOf(q)>-1);
  card.style.display=ok?'':'none';if(ok){shown++;listings+=parseInt(card.dataset.listings||'1');}
 });
 var count=document.getElementById('result-count');
 if(count)count.textContent=shown+' cards · '+listings+' listings shown';
 var empty=document.getElementById('no-results');
 if(empty)empty.style.display=shown?'none':'block';
}
document.querySelectorAll('.filters button').forEach(function(btn){
 btn.addEventListener('click',function(){
  document.querySelectorAll('.filters button').forEach(function(b){b.classList.remove('active')});
  btn.classList.add('active');activeFilter=btn.dataset.filter;applyFilters();
 });
});
var searchBox=document.getElementById('deal-search');
if(searchBox)searchBox.addEventListener('input',applyFilters);
applyFilters();
function relTime(iso){
 var t=new Date(iso).getTime();if(isNaN(t))return'';
 var s=Math.max(0,Math.floor((Date.now()-t)/1000));
 if(s<60)return'just now';
 var m=Math.floor(s/60);if(m<60)return m+(m===1?' minute ago':' minutes ago');
 var h=Math.floor(m/60);if(h<24)return h+(h===1?' hour ago':' hours ago');
 var d=Math.floor(h/24);return d+(d===1?' day ago':' days ago');
}
function endsIn(iso){
 var t=new Date(iso).getTime();if(isNaN(t))return'';
 var s=Math.floor((t-Date.now())/1000);
 if(s<=0)return'Ended';
 var d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);
 if(d>0)return'Ends in '+d+'d '+h+'h';
 if(h>0)return'Ends in '+h+'h '+m+'m';
 return'Ends in '+Math.max(m,1)+'m';
}
function tickTimes(){
 document.querySelectorAll('[data-rel-time]').forEach(function(el){el.textContent=relTime(el.dataset.relTime);});
 document.querySelectorAll('[data-ends]').forEach(function(el){el.textContent=endsIn(el.dataset.ends);});
}
tickTimes();setInterval(tickTimes,30000);
var sortSel=document.getElementById('sort');
if(sortSel){sortSel.addEventListener('change',function(){
 var grid=document.querySelector('#deals .grid');if(!grid)return;
 var cards=Array.prototype.slice.call(grid.querySelectorAll('[data-listing-card]'));
 cards.sort(function(a,b){
  if(sortSel.value==='discount')return parseFloat(a.dataset.discount)-parseFloat(b.dataset.discount);
  if(sortSel.value==='ending')return parseFloat(a.dataset.endsTs)-parseFloat(b.dataset.endsTs);
  return parseInt(a.dataset.order)-parseInt(b.dataset.order);
 });
 cards.forEach(function(c){grid.appendChild(c);});
});}
document.querySelectorAll('form.waitlist').forEach(function(form){
 form.addEventListener('submit',function(ev){
  ev.preventDefault();
  var status=form.querySelector('.form-status');
  var data=Object.fromEntries(new FormData(form).entries());
  status.textContent='Sending…';
  fetch('/api/waitlist',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(data)})
   .then(function(r){return r.json().then(function(j){return{ok:r.ok,j:j}})})
   .then(function(res){
     if(res.ok){status.textContent='You are on the list. We will email you when instant alerts launch.';form.reset();}
     else{status.textContent=res.j.error||'Signup is not available yet. Please try again later.';}
   })
   .catch(function(){status.textContent='Signup is not available yet. Please try again later.';});
 });
});
"""


def head(title, desc, canonical, og_image, hreflang=False, extra=""):
    alt = ""
    if hreflang:
        alt = (f'<link rel="alternate" hreflang="zh-Hant" href="{SITE}/" />'
               f'<link rel="alternate" hreflang="en" href="{SITE}/en/" />'
               f'<link rel="alternate" hreflang="x-default" href="{SITE}/" />')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}" />
<link rel="canonical" href="{esc(canonical)}" />
<meta name="robots" content="index, follow" />
{alt}
<meta property="og:type" content="website" />
<meta property="og:site_name" content="SlabRadar" />
<meta property="og:locale" content="en_US" />
<meta property="og:title" content="{esc(title)}" />
<meta property="og:description" content="{esc(desc)}" />
<meta property="og:url" content="{esc(canonical)}" />
<meta property="og:image" content="{esc(og_image)}" />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="{esc(title)}" />
<meta name="twitter:description" content="{esc(desc)}" />
<meta name="twitter:image" content="{esc(og_image)}" />
<script defer src="https://cloud.umami.is/script.js" data-website-id="{UMAMI_ID}"></script>
<link rel="icon" type="image/png" href="/favicon.png?v=4" />
<style>{CSS}</style>
{extra}
</head>"""


def header():
    return """<body>
<header><div class="nav">
<a class="brand" href="/en/"><img src="/logo-icon.png" alt="SlabRadar logo" />SlabRadar</a>
<nav><a href="/en/#deals">Live deals</a><a href="/en/#how">How it works</a><a href="/en/#faq">FAQ</a><a href="/">繁中</a></nav>
</div></header>"""


def footer():
    return """<footer>
<p>SlabRadar tracks Japanese Pokémon PSA 10 slabs on eBay against the Japan Market Price, anchored in SNKRDUNK sold prices. ASK listings are labelled separately and are not sold prices.</p>
<p class="note">Affiliate disclosure: eBay links on this site are affiliate links. If you buy through them, SlabRadar may earn a commission at no extra cost to you. Auction prices are current bids, not final prices — always verify the listing before bidding.</p>
<p class="note"><a href="/">繁體中文版</a></p>
</footer>
<script>""" + JS + """</script>
</body>
</html>"""


def benchmark(card, deal, rate):
    """Return (type, usd, jpy, asof) preferring live deal, else registry snapshot."""
    if deal:
        return (deal.get("snkr_price_type") or "SOLD",
                usd(float(deal.get("snkr_ref_hkd") or 0), rate),
                deal.get("snkr_ref_jpy"), None)
    return (card["benchmark_type"], usd(float(card["benchmark_hkd"]), rate),
            card["benchmark_jpy"], card["benchmark_asof"])


def badge(btype):
    if btype == "ASK":
        return '<span class="badge ask">ASK — not a sold price</span>'
    return '<span class="badge sold">SOLD benchmark</span>'


def waitlist_form(slug):
    return f"""<form class="waitlist" method="post" action="/api/waitlist">
<input type="hidden" name="card_slug" value="{esc(slug)}" />
<label>Email for instant price alerts
<input type="email" name="email" required autocomplete="email" placeholder="you@example.com" /></label>
<fieldset style="border:0"><legend style="color:var(--muted);margin-bottom:6px">Would you pay US$9/month for instant Buy It Now alerts?</legend>
<label><input type="radio" name="pay_intent" value="yes" required /> Yes</label>
<label><input type="radio" name="pay_intent" value="maybe" /> Maybe</label>
<label><input type="radio" name="pay_intent" value="no" /> No</label></fieldset>
<button class="btn" type="submit" data-track="alert_signup_click" data-slug="{esc(slug)}">Get price alerts</button>
<p class="form-status note" role="status"></p>
</form>"""


def card_view(card, deals_by_url, rate):
    matches = deals_by_url.get(card["snkr_url"], [])
    deal = min(matches, key=lambda z: float(z.get("ebay_current_hkd") or 0) + float(z.get("ebay_shipping_hkd") or 0)) if matches else None
    btype, bench_usd, bench_jpy, asof = benchmark(card, deal, rate)
    total_usd = None
    if deal:
        total_usd = usd(float(deal.get("ebay_current_hkd") or 0) + float(deal.get("ebay_shipping_hkd") or 0), rate)
    return deal, btype, bench_usd, bench_jpy, asof, total_usd

def ends_ts(deal):
    """Epoch seconds for auction end, or a far-future sentinel for sorting."""
    if deal and (deal.get("listing_type") or "").lower() == "auction" and deal.get("item_end_time"):
        try:
            return int(datetime.fromisoformat(deal["item_end_time"]).timestamp())
        except ValueError:
            pass
    return 9999999999


def ends_line(deal):
    if deal and (deal.get("listing_type") or "").lower() == "auction" and deal.get("item_end_time"):
        return f'<p class="ends" data-ends="{esc(deal["item_end_time"])}">Ending soon</p>'
    return ""


def card_tile(card, deals_by_url, rate, order=0, heading="h2", internal_cta=False):
    deal, btype, bench, _jpy, _asof, total = card_view(card, deals_by_url, rate)
    listing = (deal.get("listing_type") or "").lower() if deal else "none"
    listing_label = {"auction": "Auction", "bin": "Buy It Now"}.get(listing, "Price page")
    if deal and bench:
        pct = total / bench * 100
        deal_line = f'<p class="deal">{pct:.0f}% of Japan price · {money(bench-total)} below</p>'
        ebay = ebay_url(deal, card["slug"])
        price_box = f'<div class="price price-ebay"><small>eBay incl. shipping</small><strong>{money(total)}</strong></div>'
        discount = f"{pct:.2f}"
    else:
        deal_line = '<p class="nodeal">No live deal right now</p>'
        ebay = ebay_search_url(card)
        price_box = '<div class="price price-ebay"><small>eBay</small><strong>—</strong></div>'
        discount = "999"
    if internal_cta:
        cta = f'<div class="cta"><a class="btn" href="/en/cards/{card["slug"]}/">View deal</a></div>'
    else:
        cta = (f'<div class="cta"><a class="btn" href="{esc(ebay)}" target="_blank" rel="sponsored noopener" '
               f'data-track="ebay_click" data-slug="{card["slug"]}" data-listing="{listing}" '
               f'data-benchmark="{btype.lower()}">View on eBay ↗</a></div>')
    return f"""<article class="card" data-listing-card="{listing}" data-order="{order}" data-discount="{discount}" data-ends-ts="{ends_ts(deal)}">
<a class="thumb" href="/en/cards/{card['slug']}/"><img src="{esc(deal['image_url'] if deal else card['image_url'])}" alt="{esc(card['english_name'])} Japanese PSA 10 slab" loading="lazy" referrerpolicy="no-referrer" /></a>
<{heading}><a href="/en/cards/{card['slug']}/">{esc(short_curated_name(card))}</a></{heading}>
<p class="meta">{esc(card['card_number'])} · PSA 10 · {listing_label}</p>
{ends_line(deal)}
<div class="prices">{price_box}<div class="price price-jp"><small><span class="jp-long">Japan Market Price</span><span class="jp-short">vs JP </span></small><strong>{money(bench)}</strong></div></div>
{badge(btype)}
{deal_line}
{cta}
</article>"""



def short_curated_name(card):
    """Board display name for curated cards; PSA 10 lives in the meta line."""
    name = f"{card['set_name_en']} {card['english_name']}"
    return name.replace("1st Edition", "1st Ed.")


_ACRONYMS = {"CD", "BW", "BW-P", "SM-P", "XY-P", "S-P", "DP-P", "ADV-P",
             "DPT-P", "L-P", "SM", "XY", "DP", "VS", "SV", "GX", "VMAX",
             "VSTAR", "LV.X", "SAR", "MC", "PLAY"}


def _case_word(word):
    if "-" in word and not re.fullmatch(r"[A-Za-z]+-[A-Za-z]", word):
        return "-".join(_case_word(part) for part in word.split("-"))
    core = word.rstrip(".,:")
    suffix = word[len(core):]
    upper = core.upper()
    if upper in _ACRONYMS:
        return upper + suffix
    if re.fullmatch(r"SV\d+[A-Za-z]", core, flags=re.I):
        return core.upper()[:-1] + core[-1].lower() + suffix
    if re.fullmatch(r"[A-Za-z]+-P", core, flags=re.I):
        # Promo codes: SM-P / XY-P / BW-P upper, DPt-P mixed.
        return ("DPt-P" if upper == "DPT-P" else upper) + suffix
    if core.lower() in ("ii", "iii", "iv"):
        return upper + suffix
    if core.lower() == "ex":
        # Preserve era styling: old EX stays EX, modern ex stays ex.
        return ("EX" if core == "EX" else "ex") + suffix
    if core.lower() == "mcdonald's":
        return "McDonald's" + suffix
    if core.lower() in ("at", "the", "from", "of", "a"):
        return core.lower() + suffix
    return core[:1].upper() + core[1:].lower() + suffix


def clean_ebay_title(title):
    """Readable display name from the eBay title; no invented translation.

    Strips seller filler (year, Pokemon/Japanese/Jpn, HOLO, Gem Mint,
    certificate numbers, repeated/truncated PSA, card number which the
    meta line already shows) and normalises case (CD, BW-P, III, SV4a).
    Meaningful variant info is kept in compact form: 1st Ed. (a real
    price-relevant edition on Japanese vintage sets), Promo source,
    Full Art, Crystal, SAR. PSA 10 is shown in the tile meta line, not
    repeated in every name, so names can stay near the 40-char target.
    """
    text = re.sub(r"\s+", " ", str(title or "")).strip()
    text = re.sub(r"\bspecial art rare\b", "SAR", text, flags=re.I)
    text = re.sub(r"\b\d{6,}\b", " ", text)  # PSA certificate numbers
    text = re.sub(r"\bPSA(?:\s*10|\s*1)?\b", " ", text, flags=re.I)
    text = re.sub(r"\bGEM\s+MINT\b|\bGEM\b", " ", text, flags=re.I)
    text = re.sub(r"\b(?:19|20)\d{2}\b", " ", text)  # year
    text = re.sub(r"\b(?:pok[eé]mon|japanese|jpn|jp|tcg|nintendo|swsh)\b",
                  " ", text, flags=re.I)
    text = re.sub(r"\bp\.m\.?(?=\s|$)", " ", text, flags=re.I)
    text = re.sub(r"\bcert(?:ificate)?\b", " ", text, flags=re.I)
    text = re.sub(r"[-/ ]holo(?:\s+rare)?\b", " ", text, flags=re.I)
    text = re.sub(r"\b(?:holo|rare)\b", " ", text, flags=re.I)
    # Card numbers: meta line shows search_key, so drop title copies.
    text = re.sub(r"#\s*\d+(?:/[A-Za-z-]+)?", " ", text)
    text = re.sub(r"\b\d{2,3}/\d{2,3}\b", " ", text)
    text = re.sub(r"\b\d{2,3}/(?:SM-P|XY-P|S-P|BW-P|DP-P|ADV-P|DPT-P|L-P)\b",
                  " ", text, flags=re.I)
    text = re.sub(r"\b1st\s+(?:edition|ed\.?)\b", " 1st Ed. ", text, flags=re.I)
    text = re.sub(r"\bFA\b", "Full Art", text)  # Fa/FA = Full Art
    text = re.sub(r"\bPS\b", " ", text, flags=re.I)  # truncated PSA
    text = re.sub(r"\s+\d\s*$", " ", text)  # truncated tail e.g. CENTER KYOTO 0
    text = re.sub(r"\s+P\s*$", " ", text, flags=re.I)  # truncated PSA tail
    text = text.replace("/", " ")
    text = re.sub(r"\bB\s*&\s*W\b", "BW", text, flags=re.I)
    text = re.sub(r"\bpromos\b", "Promo", text, flags=re.I)
    # Era prefix is redundant when a named set + Full Art already identify
    # the card (Sun & Moon Sky Legend / Black & White Cold Flare).
    text = re.sub(r"^\s*(?:sun & moon|black & white)\s+(?=.*\bfull art\b)",
                  "", text, flags=re.I)
    # Duplicate set alias (Neo Genesis = Gold, Silver, to a New World).
    text = re.sub(r"\bneo genesis\s+(?=gold silver)", "", text, flags=re.I)
    text = re.sub(r"\bpromo\s+(?=special box\b)", "", text, flags=re.I)
    text = re.sub(r"\bsubscription\b", " ", text, flags=re.I)
    text = re.sub(r"\bbattle collection\b", " ", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" -–—:,")
    # Drop consecutive duplicate words (Promo Promo, Full Art Full Art...).
    words, out = text.split(" "), []
    for w in words:
        if out and out[-1].lower() == w.lower():
            continue
        out.append(w)
    text = " ".join(out)
    text = re.sub(r"\b(Full Art)\s+\1\b", r"\1", text, flags=re.I)
    words = [_case_word(w) for w in text.split(" ") if w]
    if words and words[0] in ("at", "the", "from", "of", "a"):
        words[0] = words[0].capitalize()
    text = " ".join(words)
    text = re.sub(r"\s+([.,:])", r"\1", text)
    return re.sub(r"\s+", " ", text).strip(" -")


def deal_total_hkd(deal):
    return (float(deal.get("ebay_current_hkd") or 0) +
            float(deal.get("ebay_shipping_hkd") or 0))


def group_deals(deals):
    """Group listings of the same card by snkr_url.

    Each group is sorted cheapest first (earliest ending breaks ties), so
    group[0] is the headline listing; every listing keeps its own EPN
    link in the tile's expandable list.
    """
    groups, order = {}, []
    for deal in deals:
        key = deal.get("snkr_url") or f"item:{deal.get('ebay_item_id')}"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(deal)
    result = []
    for key in order:
        result.append(sorted(groups[key],
                             key=lambda d: (deal_total_hkd(d), ends_ts(d))))
    return result


def deal_tile(group, curated_by_url, rate, order=0):
    deal = group[0]  # lowest price
    curated = curated_by_url.get(deal.get("snkr_url"))
    listing = (deal.get("listing_type") or "").lower()
    types = sorted({(d.get("listing_type") or "").lower() for d in group})
    listing_label = {"auction": "Auction", "bin": "Buy It Now"}.get(listing, "Listing")
    if len(types) > 1:
        listing_label = "Auction + Buy It Now"
    btype = deal.get("snkr_price_type") or "SOLD"
    bench = usd(float(deal.get("snkr_ref_hkd") or 0), rate)
    total = usd(deal_total_hkd(deal), rate)
    pct = total / bench * 100 if bench else 999
    if curated:
        name = short_curated_name(curated)
        number = curated["card_number"]
        slug = curated["slug"]
        title_link = thumb_link = f"/en/cards/{slug}/"
    else:
        name = clean_ebay_title(deal.get("card_name"))
        number = deal.get("search_key") or ""
        slug = "deal" + re.sub(r"\D", "", str(deal.get("ebay_item_id") or ""))
        title_link = thumb_link = ebay_url(deal, slug)
    ebay = ebay_url(deal, slug)
    search_text = " ".join(str(x or "") for d in group for x in (
        name, d.get("card_name"), number, d.get("series"),
        d.get("search_key"))).lower()
    external = '' if curated else (
        ' target="_blank" rel="sponsored noopener" data-track="ebay_click" '
        f'data-slug="{esc(slug)}" data-listing="{listing}" '
        f'data-benchmark="{btype.lower()}"')
    # Headline countdown = earliest ending auction in the group.
    soonest = min(group, key=ends_ts)
    ends = ends_line(soonest) if ends_ts(soonest) != 9999999999 else ""
    listings_html = ""
    if len(group) > 1:
        rows = []
        for other in group[1:]:
            otype = (other.get("listing_type") or "").lower()
            olabel = {"auction": "Auction", "bin": "Buy It Now"}.get(otype, "Listing")
            oslug = slug if curated else "deal" + re.sub(
                r"\D", "", str(other.get("ebay_item_id") or ""))
            oprice = money(usd(deal_total_hkd(other), rate))
            oends = (f' · <span data-ends="{esc(other["item_end_time"])}">Ending soon</span>'
                     if otype == "auction" and other.get("item_end_time") else "")
            rows.append(
                f'<li><span>{oprice} <span class="lmeta">{olabel}{oends}</span></span>'
                f'<a href="{esc(ebay_url(other, oslug))}" target="_blank" '
                f'rel="sponsored noopener" data-track="ebay_click" '
                f'data-slug="{esc(oslug)}" data-listing="{otype}" '
                f'data-benchmark="{btype.lower()}">View ↗</a></li>')
        listings_html = (f'<details class="listings"><summary>{len(group)} listings ▾</summary>'
                         f'<ul>{"".join(rows)}</ul></details>')
    guide_html = (f' <a class="guide" href="/en/cards/{slug}/">Price guide ↗</a>'
                  if curated else "")
    return f"""<article class="card" data-listing-card="{esc(' '.join(types))}" data-order="{order}" data-discount="{pct:.2f}" data-ends-ts="{ends_ts(soonest)}" data-listings="{len(group)}" data-search="{esc(search_text)}">
<a class="thumb" href="{esc(thumb_link)}"{external}><img src="{esc(deal.get('image_url') or '')}" alt="{esc(name)} Japanese PSA 10 slab" loading="lazy" referrerpolicy="no-referrer" /></a>
<h2><a href="{esc(title_link)}"{external}>{esc(name)}</a></h2>
<p class="meta">{esc(number)} · PSA 10 · {listing_label}</p>
{ends}
<div class="prices"><div class="price price-ebay"><small>eBay incl. shipping</small><strong>{money(total)}</strong></div><div class="price price-jp"><small><span class="jp-long">Japan Market Price</span><span class="jp-short">vs JP </span></small><strong>{money(bench)}</strong></div></div>
{badge(btype)}{guide_html}
<p class="deal">{pct:.0f}% of Japan price · {money(bench-total)} below</p>
{listings_html}
<div class="cta"><a class="btn" href="{esc(ebay)}" target="_blank" rel="sponsored noopener" data-track="ebay_click" data-slug="{esc(slug)}" data-listing="{listing}" data-benchmark="{btype.lower()}">View on eBay ↗</a></div>
</article>"""


def home_page(cards, deals_by_url, rate, generated, all_deals=None):
    def sort_key(pair):
        idx, card = pair
        deal, _b, bench, _j, _a, total = card_view(card, deals_by_url, rate)
        if deal and bench and total:
            return (0, total / bench, idx)
        return (1, 0, idx)
    featured = [c for _i, c in sorted(enumerate(cards), key=sort_key)]
    curated_by_url = {c["snkr_url"]: c for c in cards}
    # Best deals (default order): SOLD-benchmark cards first, then by
    # discount. Biggest discount ignores benchmark type; Ending soon
    # uses the earliest auction end in each group. The three sorts are
    # deliberately different orderings.
    def best_key(group):
        head = group[0]
        ratio = deal_total_hkd(head) / float(head.get("snkr_ref_hkd") or 1)
        return (0 if (head.get("snkr_price_type") or "SOLD") == "SOLD" else 1,
                ratio)
    groups = sorted(group_deals(all_deals or []), key=best_key)
    items = [deal_tile(group, curated_by_url, rate, order=i)
             for i, group in enumerate(groups)]
    featured_links = "".join(
        f'<a href="/en/cards/{c["slug"]}/">{esc(c["english_name"])} · {esc(c["card_number"])}</a>'
        for c in featured)
    title = "Japanese PSA 10 Deals vs Japan Market Price | SlabRadar"
    desc = ("SlabRadar scans eBay for Japanese Pokémon PSA 10 slabs below the Japan Market Price, "
            "anchored in SNKRDUNK sold prices. USD, shipping included, updated every 30 minutes.")
    return head(title, desc, f"{SITE}/en/", f"{SITE}/og-image-en.png?v=1", hreflang=True) + header() + f"""
<main>
<section class="hero">
<h1>Japanese PSA 10 deals, priced against Japan.</h1>
<p>We scan eBay every 30 minutes and compare each Japanese Pokémon PSA 10 slab with the Japan Market Price — anchored in SNKRDUNK sold prices, with ASK listings always labelled separately. Prices in USD, shipping included.</p>
<div class="trust">
<div><b>Updated every 30 min</b><span>Last scan: <span data-rel-time="{esc(generated)}">recently</span></span></div>
<div><b>SOLD ≠ ASK</b><span>Sold benchmarks and asking prices are never mixed.</span></div>
<div><b>USD incl. shipping</b><span>Auction prices are current bids, not final prices.</span></div>
</div>
</section>
<section id="deals">
<h2>All live deals below Japan Market Price</h2>
<div class="searchbar"><input id="deal-search" type="search" placeholder="Search card name or number…" aria-label="Search live deals by card name or number" /></div>
<p class="resultcount" id="result-count"></p>
<div class="controls">
<div class="filters">
<button class="active" data-filter="all">All</button>
<button data-filter="auction">Auction</button>
<button data-filter="bin">Buy It Now</button>
</div>
<label class="sortbox">Sort
<select id="sort" aria-label="Sort deals">
<option value="default">Best deals</option>
<option value="discount">Biggest discount</option>
<option value="ending">Ending soon</option>
</select></label>
</div>
<div class="grid">{''.join(items)}</div>
<p class="note" id="no-results" style="display:none">No live deals match that search.</p>
</section>
<section class="block"><h2>Featured card price pages</h2><p class="note">Verified English price pages for 20 popular Japanese PSA 10 cards.</p><div class="featuredlinks">{featured_links}</div></section>
<section class="block" id="how">
<h2>How it works</h2>
<div class="trust">
<div><b>1. Japan Market Price</b><span>SNKRDUNK sold price is the benchmark. If only an ASK listing exists, we label it clearly: not a sold price.</span></div>
<div><b>2. eBay scan</b><span>Auctions and Buy It Now listings are checked against the benchmark, shipping included.</span></div>
<div><b>3. You verify and bid</b><span>Open the eBay listing, check the slab and seller, and stay under the suggested maximum bid.</span></div>
</div>
</section>
<section class="block faq" id="faq">
<h2>FAQ</h2>
<details><summary>What is the Japan Market Price?</summary><p>It is our benchmark for what a Japanese PSA 10 slab trades for in Japan, anchored in SNKRDUNK sold prices. ASK listings are shown separately and are never presented as sold prices.</p></details>
<details><summary>Are auction prices final?</summary><p>No. Auction figures are current bids including shipping at the last scan. Prices can rise before the auction ends.</p></details>
<details><summary>Why is there no deal on some cards?</summary><p>Those pages stay live as price pages with the Japan Market Price and an alert signup, so you can see the benchmark even when eBay has nothing below it.</p></details>
<details><summary>Does SlabRadar earn money from eBay links?</summary><p>Yes. eBay links are affiliate links and may earn SlabRadar a commission at no extra cost to you.</p></details>
</section>
</main>
""" + footer()


def card_page(card, deals_by_url, history_by_url, rate, generated, all_cards=None):
    deal, btype, bench, bench_jpy, asof, total = card_view(card, deals_by_url, rate)
    name = card["english_name"]
    setname = card["set_name_en"]
    title = f"{name} ({setname} JP) PSA 10 Price — Japan Market Price vs eBay | SlabRadar"
    date_label = (generated or "")[:10]
    if deal:
        pct = total / bench * 100 if bench else 0
        if btype == "ASK":
            desc = (f"{name} Japanese PSA 10: Japan Market Price {money(bench)} based on the lowest "
                    f"SNKRDUNK ASK listing (not a sold price) vs eBay {money(total)} incl. shipping — "
                    f"{pct:.0f}% of Japan market.")
        else:
            desc = (f"{name} Japanese PSA 10: Japan Market Price {money(bench)} (SNKRDUNK sold, "
                    f"{date_label}) vs eBay {money(total)} incl. shipping — {pct:.0f}% of Japan market. "
                    f"ASK listings labelled separately.")
        listing = (deal.get("listing_type") or "").lower()
        listing_label = "Buy It Now" if listing == "bin" else "Auction — current bid, not final price"
        ends = deal.get("item_end_time") or ""
        banner = f'<div class="banner">{pct:.0f}% of Japan Market Price — {money(bench-total)} below benchmark</div>'
        ebay = ebay_url(deal, card["slug"])
        deal_panel = f"""<div class="price"><small>eBay incl. shipping</small><strong>{money(total)}</strong><br /><span class="meta">{listing_label}</span></div>"""
        rows = "" if listing == "bin" else f"""
<tr><th>Suggested maximum bid (90% of benchmark)</th><td>{money(bench*0.9)}</td></tr>
<tr><th>eBay listing ends</th><td><span class="ends" data-ends="{esc(ends)}">Ending soon</span></td></tr>
<tr><th>Bids</th><td>{esc(deal.get('bids_count','—'))}</td></tr>"""
        image = deal.get("image_url") or card["image_url"]
    else:
        pct = None
        desc = (f"{name} Japanese PSA 10 Japan Market Price: {money(bench)} "
                f"({'SNKRDUNK ASK, not a sold price' if btype=='ASK' else 'SNKRDUNK sold'}), "
                f"price history and eBay deal alerts from SlabRadar.")
        listing = "none"
        banner = '<div class="banner">No live below-market eBay listing right now. This page stays live as a price page.</div>'
        ebay = ebay_search_url(card)
        deal_panel = '<div class="price"><small>eBay</small><strong>—</strong><br /><span class="meta">No live deal in the latest scan</span></div>'
        rows = ""
        image = card["image_url"]
    history = history_by_url.get(card["snkr_url"], [])[:5]
    if history:
        def hamount(h):
            amt = float(h.get('ebay_last_sold_hkd') or 0)
            if str(h.get('outcome', '')).lower() == 'unsold' or amt <= 0:
                return '—'
            return money(usd(amt, rate))
        hrows = "".join(
            f"<tr><td>{esc(h.get('closed_date',''))}</td><td>{hamount(h)}</td>"
            f"<td>{esc(h.get('outcome',''))}</td></tr>" for h in history)
        history_html = f"""<section class="block"><h2>Recent verified eBay outcomes</h2>
<p class="note">Recorded by SlabRadar when auctions closed. These are eBay outcomes, not the Japan Market Price benchmark.</p>
<table><tr><th>Date</th><th>eBay total</th><th>Outcome</th></tr>{hrows}</table></section>"""
    else:
        history_html = """<section class="block"><h2>Price history</h2>
<p class="note">SlabRadar is still accumulating verified closing records for this card. We show records only when they exist — no invented history.</p></section>"""

    related_html = ""
    if all_cards:
        cands = []
        for other in all_cards:
            if other["slug"] == card["slug"]:
                continue
            odeal, _ob, obench, _oj, _oa, ototal = card_view(other, deals_by_url, rate)
            if odeal and obench and ototal:
                cands.append((ototal / obench, other))
        cands.sort(key=lambda z: z[0])
        tiles = "".join(card_tile(o, deals_by_url, rate, order=i, heading="h3",
                                  internal_cta=True)
                        for i, (_r, o) in enumerate(cands[:4]))
        if tiles:
            related_html = ('<section class="block"><h2>More below-market deals</h2>'
                            f'<div class="grid">{tiles}</div></section>')
    canonical = f"{SITE}/en/cards/{card['slug']}/"
    breadcrumb_ld = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/en/"},
            {"@type": "ListItem", "position": 2, "name": "Cards", "item": f"{SITE}/en/#deals"},
            {"@type": "ListItem", "position": 3, "name": f"{setname} {name} (JP) PSA 10", "item": canonical},
        ],
    }
    ld = f'<script type="application/ld+json">{json.dumps(breadcrumb_ld)}</script>'
    return head(title, desc, canonical, image, extra=ld) + header() + f"""
<main>
<p class="crumb"><a href="/en/">Home</a> / <a href="/en/#deals">Cards</a> / {esc(setname)} {esc(name)} (JP) PSA 10</p>
<div class="cardpage">
<div class="bigslab"><img src="{esc(image)}" alt="{esc(name)} Japanese PSA 10 slab, {esc(setname)} {esc(card["card_number"])}" referrerpolicy="no-referrer" /></div>
<div>
<h1 class="cardtitle">{esc(setname)} {esc(name)} (JP) PSA 10</h1>
<div class="chips"><span class="chip">Japanese</span><span class="chip">{esc(setname)}</span><span class="chip">{esc(card['card_number'])}</span><span class="chip">PSA 10</span></div>
<div class="prices">
<div class="price"><small>Japan Market Price</small><strong>{money(bench)}</strong><br />{badge(btype)}</div>
{deal_panel}
</div>
{banner}
<table>
<tr><th>Benchmark source</th><td><a href="{esc(card['snkr_url'])}" target="_blank" rel="noopener" data-track="snkr_click" data-slug="{card['slug']}" data-benchmark="{btype.lower()}">SNKRDUNK</a> — {'lowest ASK listing (not a sold price)' if btype=='ASK' else 'latest sold price'}</td></tr>
<tr><th>Benchmark in JPY</th><td>¥{int(bench_jpy):,}</td></tr>
<tr><th>Benchmark as of</th><td>{esc((asof or generated or "")[:10])}</td></tr>
{rows}
<tr><th>FX</th><td>USD/HKD {rate} (scanner rate, updated with each scan)</td></tr>
<tr><th>Last scan</th><td><span data-rel-time="{esc(generated)}">recently</span></td></tr>
</table>
<div class="cta">
<a class="btn" href="{esc(ebay)}" target="_blank" rel="sponsored noopener" data-track="ebay_click" data-slug="{card['slug']}" data-listing="{listing}" data-benchmark="{btype.lower()}">View on eBay ↗</a>
<a class="btn secondary" href="#alerts">Get price alerts</a>
</div>
<p class="disclosure">Affiliate disclosure: the eBay link above is an affiliate link. SlabRadar may earn a commission if you buy, at no extra cost to you. Always verify the slab, edition and seller on eBay before bidding.</p>
<div class="panel" id="alerts" style="margin-top:22px">
<h2>Instant deal alerts</h2>
<p class="note">Premium alerts are not live yet. Join the waitlist and tell us whether instant Buy It Now alerts would be worth US$9/month.</p>
{waitlist_form(card['slug'])}
</div>
</div>
</div>
{history_html}
{related_html}
</main>
""" + footer()


def main():
    data = json.loads((ROOT / "deals_data.json").read_text())
    cards = json.loads((ROOT / "en_cards.json").read_text())
    rate = float(data.get("rates", {}).get("usd_to_hkd") or 7.8)
    generated = data.get("generated_at") or ""
    deals_by_url = {}
    for d in data.get("auction_deals", []):
        deals_by_url.setdefault(d.get("snkr_url"), []).append(d)
    history_by_url = {}
    for h in data.get("closed_outcomes", []):
        if h.get("verified_outcome"):
            history_by_url.setdefault(h.get("snkr_url"), []).append(h)
    for v in history_by_url.values():
        v.sort(key=lambda z: z.get("closed_date") or "", reverse=True)

    en_dir = ROOT / "en"
    (en_dir / "cards").mkdir(parents=True, exist_ok=True)
    (en_dir / "index.html").write_text(home_page(cards, deals_by_url, rate, generated, all_deals=data.get("auction_deals", [])))
    urls = [(f"{SITE}/", generated), (f"{SITE}/en/", generated)]
    for card in cards:
        page_dir = en_dir / "cards" / card["slug"]
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(
            card_page(card, deals_by_url, history_by_url, rate, generated, all_cards=cards))
        urls.append((f"{SITE}/en/cards/{card['slug']}/", generated))
    lastmod = (generated or datetime.now(timezone.utc).isoformat())[:10]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url, _g in urls:
        sitemap.append(f"  <url><loc>{url}</loc><lastmod>{lastmod}</lastmod></url>")
    sitemap.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(sitemap) + "\n")
    print(f"Generated /en/ home + {len(cards)} card pages + sitemap ({len(urls)} URLs)")


if __name__ == "__main__":
    main()
