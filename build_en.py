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


def _load_card_content():
    path = ROOT / "card_content.json"
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except (OSError, ValueError):
        return {}


CARD_CONTENT = _load_card_content()


def _load_hub_content():
    path = ROOT / "hub_content.json"
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except (OSError, ValueError):
        return {}


HUB_CONTENT = _load_hub_content()


def official_image_for(slug):
    return (CARD_CONTENT.get(slug) or {}).get("official_image_url") or ""


def esc(v):
    # Unescape first so already-escaped registry text (e.g. McDonald&#x27;s)
    # is not double-escaped into &amp;#x27; on the page.
    return html.escape(html.unescape(str(v)), quote=True)


def money_hkd(v):
    return f"HK${v:,.0f}"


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
:root{--bg:#0B161C;--surface:#101f28;--surface2:#0d1a22;--border:rgba(255,255,255,.08);--text:#e8f1f4;--muted:#9db4bf;--green:#10C48C;--amber:#f5a623}
*{box-sizing:border-box;margin:0;padding:0}html{-webkit-text-size-adjust:100%}
body{background:radial-gradient(ellipse 90% 420px at 50% -80px,rgba(16,196,140,.16),transparent 70%),var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;line-height:1.55}
a{color:var(--green)}img{max-width:100%}
header{position:sticky;top:0;z-index:20;background:rgba(11,22,28,.94);border-bottom:1px solid var(--border)}
.nav{max-width:1120px;margin:auto;padding:12px 18px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;color:var(--text);text-decoration:none;font-weight:800;font-size:19px}
.brand .sr-logo{width:36px;height:36px;border-radius:9px;object-fit:cover;flex:none}
.lang-cta{display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border-radius:999px;color:var(--green)!important;background:rgba(16,196,140,.13);border:1px solid rgba(16,196,140,.38);font-weight:700}
.lang-cta:hover{border-color:var(--green)}
.nav nav{margin-left:auto;display:flex;gap:16px;flex-wrap:wrap}.nav nav a{color:var(--muted);text-decoration:none;font-weight:600}
main{max-width:1120px;margin:auto;padding:26px 18px 70px}
.hero h1{font-size:clamp(30px,6vw,52px);line-height:1.08;max-width:760px;letter-spacing:-0.03em}.hero h1 .accent{color:#10C48C}
.hero p{color:var(--muted);max-width:720px;margin-top:14px;font-size:17px}
.trust{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:26px 0}
.trust div,.panel{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:16px}
.card{background:linear-gradient(180deg,rgba(255,255,255,.035),rgba(255,255,255,0) 55%),var(--surface);border:1px solid rgba(255,255,255,.08);border-radius:16px;padding:16px}
.trust b{display:block}.trust span{color:var(--muted);font-size:14px}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0}
.filters button{background:var(--surface);color:var(--muted);border:1px solid var(--border);border-radius:999px;padding:8px 16px;font:inherit;font-weight:700;cursor:pointer}
.filters button.active{background:rgba(16,196,140,.16);color:#34d399;border-color:rgba(52,211,153,.5)}
.searchbar{margin:14px 0 0}.searchbar input{width:100%;padding:13px 16px;border-radius:999px;border:1px solid var(--border);background:var(--surface);color:var(--text);font:inherit}.searchbar input:focus{outline:2px solid var(--green);outline-offset:2px}.resultcount{color:var(--muted);font-size:13px;margin:8px 2px 0}.featuredlinks{display:flex;flex-wrap:wrap;gap:8px}.featuredlinks a{border:1px solid var(--border);background:var(--surface);border-radius:999px;padding:7px 12px;color:var(--text);text-decoration:none;font-size:13px;font-weight:700}
.controls{display:flex;gap:10px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.controls .filters{margin:18px 0}
.sortbox{display:flex;gap:8px;align-items:center;color:var(--muted);font-weight:700}
.sortbox select{background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:999px;padding:8px 14px;font:inherit;font-weight:700;cursor:pointer}
.ends{color:var(--amber);font-weight:800;font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:16px;align-items:stretch}
.card{display:flex;flex-direction:column;gap:10px;height:100%}
.card .thumb{text-decoration:none;position:relative;display:block;text-align:center;background:radial-gradient(ellipse at 50% 35%,#17453c 0,#0d1a22 68%);border-radius:12px;padding:36px 10px 32px;overflow:hidden}
.card .thumb img{height:205px;width:auto;object-fit:contain;display:block;margin:auto}
.offbadge{position:absolute;left:8px;top:8px;background:rgba(4,20,16,.82);color:#34d399;border:1px solid rgba(52,211,153,.45);font-weight:800;font-size:11.5px;border-radius:999px;padding:2px 8px;z-index:2}
.offbadge.muted{background:rgba(20,28,34,.88);color:#9fb0bc;border-color:rgba(159,176,188,.4);font-weight:700}
.endschip{position:absolute;right:8px;bottom:8px;top:auto;background:rgba(4,20,16,.82);color:#ffd27a;font-weight:800;font-size:12px;border-radius:999px;padding:3px 8px;z-index:2}
.vsline{color:var(--muted);font-size:13px;line-height:1.4;min-height:2.8em}.vsline .vs{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.vsline .dot{color:var(--green)}.vsline.askline .dot{color:var(--amber)}
.save{color:var(--green);font-weight:800}
.subline{display:flex;gap:4px 12px;flex-wrap:wrap;justify-content:center;align-content:flex-start;font-size:12.5px;line-height:1.4;margin-top:auto;min-height:1.4em}.subline+.cta{margin-top:0}.subline a,.subline summary{color:var(--muted);font-weight:700;text-decoration:none}.subline .listings{font-size:inherit;line-height:1.4}
.tabs{display:flex;gap:4px;margin:16px 0 4px;background:#0d1a22;padding:4px;border-radius:14px;border:1px solid rgba(255,255,255,.08)}.tabs button{flex:1;background:transparent;color:var(--muted);border:0;border-radius:10px;padding:10px;font:inherit;font-weight:800;cursor:pointer}.tabs button.active{background:rgba(16,196,140,.16);color:#34d399}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:16px 0 4px}.stats div{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:12px;text-align:center}.stats b{display:block;font-size:22px;color:#fff}.stats div:nth-child(2) b{color:#34d399}.stats span{color:var(--muted);font-size:12px;font-weight:700}
.soldtag{color:var(--muted);font-weight:700;font-size:12px}
.card h2,.card h3{font-size:18px;line-height:1.25;min-height:2.5em;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.card h2 a,.card h3 a{color:var(--text);text-decoration:none}
.meta{color:var(--muted);font-size:13px;line-height:1.4;min-height:1.4em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.prices{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.card .prices{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0;background:var(--surface2);border:1px solid var(--border);border-radius:10px;padding:8px 10px;line-height:1.25}.card .price{background:none;border:0;padding:0;min-width:0}.card .price-jp{border-left:1px solid var(--border);padding-left:10px}.card .price small{display:block;color:var(--muted);font-size:10.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.card .price strong{font-size:19px;font-weight:800;color:#fff;font-variant-numeric:tabular-nums;white-space:nowrap}.card .price-jp strong{color:#cbd5e1}.saveline{font-size:11.5px;color:var(--muted);margin-top:2px}.saveline b{color:#34d399;font-weight:800}.saveline.muted{color:var(--muted);font-weight:400}.saveline.muted b{color:var(--muted);font-weight:400}
.price{background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:10px}
.price small{display:block;color:var(--muted);font-size:12px}.price strong{font-size:20px;font-variant-numeric:tabular-nums}
.badge{display:inline-block;border-radius:999px;padding:2px 9px;font-size:12px;font-weight:800}
.sold{background:rgba(16,196,140,.16);color:var(--green);border:1px solid var(--green)}
.ask{background:rgba(245,166,35,.14);color:var(--amber);border:1px solid var(--amber)}
.deal{color:var(--green);font-weight:800}
.jp-short{display:none}
.guide{font-size:12.5px;font-weight:700;color:var(--muted);text-decoration:none}
.listings{font-size:13px;text-align:center}.listings summary{cursor:pointer;color:var(--muted);font-weight:700;list-style:none}.listings summary::-webkit-details-marker{display:none}.listings ul{list-style:none;margin-top:8px;display:grid;gap:6px}.listings li{display:flex;justify-content:space-between;gap:8px;align-items:center;background:var(--surface2);border:1px solid var(--border);border-radius:9px;padding:7px 9px}.listings li a{font-weight:800;text-decoration:none;white-space:nowrap}.listings .lmeta{color:var(--muted)}.nodeal{color:var(--muted);font-weight:700}
.cta{display:flex;gap:10px;flex-wrap:wrap;margin-top:auto}
.btn{display:inline-flex;align-items:center;justify-content:center;background:var(--green);color:#04231a!important;text-decoration:none;font-weight:800;border-radius:999px;padding:11px 18px;border:1px solid var(--green)}
.btn.secondary{background:transparent;color:var(--green)!important}
.crumb{color:var(--muted);font-size:14px;margin-bottom:14px;overflow-wrap:anywhere}
.crumb a{color:var(--muted)}
.cardpage{display:grid;grid-template-columns:minmax(0,420px) 1fr;gap:26px;align-items:start}
.bigslab{background:var(--surface);border:1px solid var(--border);border-radius:18px;padding:16px;text-align:center}
.bigslab img{width:auto;height:auto;max-width:100%;max-height:520px;object-fit:contain}
.bigslab .img-credit{font-size:12px;color:var(--muted);margin:8px 0 0}
h1.cardtitle{font-size:clamp(28px,5vw,42px);line-height:1.12}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}
.chip{border:1px solid var(--border);border-radius:999px;padding:4px 11px;color:var(--muted);font-size:13px;font-weight:700}
.banner{border:1px solid var(--green);background:rgba(16,196,140,.12);border-radius:14px;padding:14px 16px;font-weight:800;margin:16px 0}
table{width:100%;border-collapse:collapse;margin:16px 0}td,th{border-bottom:1px solid var(--border);padding:10px 6px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600;width:42%}
.disclosure,.note{color:var(--muted);font-size:13px;margin-top:12px}
form.alert-form{display:grid;gap:10px;margin-top:12px}.chipbtn{background:var(--surface2);color:var(--text);border:1px solid var(--border);border-radius:999px;padding:6px 12px;cursor:pointer;font:inherit;font-size:13px}
form.alert-form input[type=email],form.alert-form input[type=number]{width:100%;padding:12px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);font:inherit}
form.alert-form label{display:block;color:var(--muted)}
.pay-options{display:flex;gap:8px}
.pay-options label{flex:1;cursor:pointer}
.pay-options input{position:absolute;opacity:0;pointer-events:none}
.pay-options span{display:block;text-align:center;padding:9px 6px;border:1px solid var(--border);border-radius:999px;color:var(--muted);font-weight:800;background:var(--surface2)}
.pay-options input:checked+span{border-color:var(--green);color:var(--green);background:rgba(16,196,140,.14)}
.pay-options input:focus-visible+span{outline:2px solid var(--green);outline-offset:2px}
.cardpage .cta{margin:0 0 4px}
.related .card .thumb{padding-top:34px}
.vsline .save{display:block;margin-top:1px}
.history-note{margin-top:18px}
.slab-fallback{width:170px;max-width:100%;height:240px;margin:auto;border-radius:12px;background:linear-gradient(160deg,#173442,#0A1820);border:1px solid var(--border);display:flex;flex-direction:column;overflow:hidden;text-align:center}
.slab-fallback .psa-head{background:#c0392b;color:#fff;font-weight:800;font-size:11px;padding:5px}
.slab-fallback .psa-body{flex:1;display:flex;flex-direction:column;justify-content:center;gap:6px;padding:10px;color:var(--text);font-weight:800;font-size:14px;overflow-wrap:anywhere}
.slab-fallback .psa-body small{color:var(--muted);font-weight:700}
.card .thumb .slab-fallback,.rel-thumb .slab-fallback{width:96px;height:132px;margin:0 auto}
.card .thumb .slab-fallback .psa-body{font-size:11px;padding:6px}
.cardpage .prices{background:var(--surface2);border:1px solid var(--border);border-radius:14px;padding:14px;gap:0}
.cardpage .price{background:none;border:0;padding:0 10px 0 0;min-width:0}.cardpage .price small{white-space:normal}.cardpage table .ends{font-size:inherit}
.cardpage .price-jp{border-left:1px solid var(--border);padding-left:14px}
.cardpage .price strong{font-size:26px;color:#fff}
.cardpage .price-jp strong{color:#cbd5e1}
.banner{border-color:rgba(52,211,153,.45);background:rgba(16,196,140,.08);font-size:15px}
.banner.ask-banner{border-color:rgba(245,166,35,.5);background:rgba(245,166,35,.09)}
.banner small{display:block;font-weight:600;font-size:12.5px;opacity:.75;margin-top:2px}
.related .grid{grid-template-columns:repeat(2,1fr)}
@media(min-width:861px){.related .grid{grid-template-columns:repeat(4,1fr)}}
.stale-banner{margin:12px 0 4px;padding:10px 14px;border-radius:12px;background:rgba(245,166,35,.12);border:1px solid rgba(245,166,35,.4);font-size:12.5px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}.stale-banner[hidden]{display:none}.stale-toggle{background:rgba(245,166,35,.18);color:#ffd27a;border:1px solid rgba(245,166,35,.45);border-radius:999px;padding:4px 10px;font:inherit;font-size:12px;font-weight:700;cursor:pointer;white-space:nowrap}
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
 .brand{font-size:17px}.brand .sr-logo{width:30px;height:30px}.lang-cta{padding:6px 10px}.nav nav a[href="/en/#deals"]{display:none}
 .nav nav{gap:12px;flex-wrap:nowrap;font-size:14px}
 .nav nav a[href="/en/#how"],.nav nav a[href="/en/#faq"]{display:none}
 main{padding:14px 12px 56px}
 .hero h1{font-size:27px;line-height:1.15}
 .hero p{font-size:14px;line-height:1.45;margin-top:8px}
 .hero .trust{display:flex;flex-wrap:wrap;gap:5px;margin:12px 0 4px}
 .hero .trust div{padding:4px 8px;border-radius:999px}
 .hero .trust b{display:inline;font-size:10.5px;white-space:nowrap}
 .hero .trust span{display:none}
 #deals h2{font-size:20px;margin-top:10px}
 .searchbar{margin-top:10px}.searchbar input{padding:11px 14px;font-size:16px}
 .controls{flex-direction:column;align-items:stretch;flex-wrap:nowrap}
 .controls .filters{margin:10px 0 4px;gap:5px;flex-wrap:nowrap}
 .filters button{padding:6px 8px;font-size:12.5px;white-space:nowrap}
 .sortbox{font-size:13px;gap:5px}
 .sortbox select{padding:6px 10px;font-size:12.5px;max-width:none;flex:1}
 .ends{font-size:11.5px}
 .grid{grid-template-columns:1fr 1fr;gap:10px}
 .card{padding:10px;gap:6px;border-radius:13px;min-width:0}
 .card .thumb{padding:36px 4px 32px;border-radius:9px}
 .card .thumb img{height:162px}
 .offbadge{font-size:11px;padding:1px 7px}.endschip{font-size:11px;padding:2px 6px}
 .stats{gap:7px}.stats div{padding:9px 4px}.stats b{font-size:18px}
 .card h2{font-size:14.5px;line-height:1.25;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:2.5em}
 .card h3{font-size:13.5px;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:2.6em}
 .meta{font-size:11.5px}
 .card .prices{padding:7px 8px}
 .card .price-jp{padding-left:8px}
 .card .price-ebay strong{font-size:18px;font-weight:800;color:#fff}
 .card .price-jp strong{font-size:14.5px;color:var(--muted)}
 .card .jp-long{display:none}
 .card .jp-short{display:inline}
 .badge{font-size:10.5px;padding:2px 7px}
 .deal,.nodeal{font-size:12.5px;line-height:1.4}
 .card .btn{padding:9px 6px;font-size:13.5px;width:100%}
 .subline{font-size:11.5px;justify-content:flex-start;flex-wrap:nowrap;gap:4px 8px}
 .subline .guide,.subline summary{white-space:nowrap;font-size:inherit}
 .vsline{font-size:12.5px}
}
"""

JS = """
document.addEventListener('error',function(ev){
 var img=ev.target;
 if(!img||img.tagName!=='IMG'||!img.dataset.fallbackName)return;
 var fb=document.createElement('div');fb.className='slab-fallback';
 var head=document.createElement('div');head.className='psa-head';head.textContent='PSA 10';
 var body=document.createElement('div');body.className='psa-body';
 var name=document.createElement('span');name.textContent=img.dataset.fallbackName;
 var small=document.createElement('small');small.textContent='Japanese PSA 10';
 body.appendChild(name);body.appendChild(small);fb.appendChild(head);fb.appendChild(body);
 img.replaceWith(fb);
},true);
document.querySelectorAll('[data-track]').forEach(function(el){
 el.addEventListener('click',function(){
  if(window.umami&&window.umami.track){
   window.umami.track(el.dataset.track,{page_type:el.dataset.pageType||(/\\/(en|zh)\\/cards\\//.test(location.pathname)?'card':(/\\/hubs\\//.test(location.pathname)?'hub':'home')),locale:location.pathname.indexOf('/zh/')===0?'zh':'en',card_slug:el.dataset.slug||'',listing_type:el.dataset.listing||'',benchmark_type:el.dataset.benchmark||''});
  }
 });
});
var activeFilter='all';var showEnded=false;
function endsList(card){return (card.dataset.endsList||'').split(',').filter(Boolean).map(Number);}
function liveListings(card){
 var list=endsList(card);
 if(!list.length)return parseInt(card.dataset.listings||'1');
 var now=Date.now()/1000;
 return list.filter(function(ts){return !(ts>0&&ts<9999999999&&ts<=now);}).length;
}
function isEnded(card){
 if(endsList(card).length)return liveListings(card)===0;
 var ts=parseFloat(card.dataset.endsTs||'0');return ts>0&&ts<9999999999&&ts*1000<=Date.now();
}
function nextEndsTs(card){
 var now=Date.now()/1000;
 var future=endsList(card).filter(function(ts){return ts>now;});
 if(future.length)return Math.min.apply(null,future);
 return parseFloat(card.dataset.endsTs||'9999999999');
}
function refreshStats(){
 var live=0,best=0;
 document.querySelectorAll('#deals [data-listing-card]').forEach(function(card){
  if(isEnded(card)&&!showEnded)return;
  live+=showEnded?parseInt(card.dataset.listings||'1'):liveListings(card);
  var off=Math.round(100-parseFloat(card.dataset.discount||'100'));
  if(off>best)best=off;
 });
 var lc=document.getElementById('stat-live-count');if(lc)lc.textContent=live;
 var bo=document.getElementById('stat-best-off');if(bo)bo.textContent='-'+best+'% vs JP';
}
function applyFilters(){
 var q=((document.getElementById('deal-search')||{}).value||'').trim().toLowerCase();
 var shown=0,listings=0;
 document.querySelectorAll('#deals [data-listing-card]').forEach(function(card){
  var types=(card.dataset.listingCard||'').split(' ');
  var ok=(showEnded||!isEnded(card))&&(activeFilter==='all'||types.indexOf(activeFilter)>-1)&&(!q||(card.dataset.search||'').indexOf(q)>-1);
  card.style.display=ok?'':'none';if(ok){shown++;listings+=showEnded?parseInt(card.dataset.listings||'1'):liveListings(card);}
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
var searchTimer=null;
if(searchBox)searchBox.addEventListener('input',function(){
 applyFilters();
 clearTimeout(searchTimer);
 searchTimer=setTimeout(function(){
  var q=(searchBox.value||'').trim().toLowerCase();
  if(q.length<2)return;
  var shown=0;
  document.querySelectorAll('#deals [data-listing-card]').forEach(function(card){if(card.style.display!=='none')shown++;});
  if(window.umami&&window.umami.track)window.umami.track('search_used',{query_length:q.length,has_results:shown>0,results_count:shown,locale:'en'});
 },800);
});
applyFilters();refreshStats();
(function(){
 var banner=document.getElementById('stale-banner');if(!banner)return;
 var gen=banner.dataset.generated;var t=new Date(gen).getTime();
 var stale=!isNaN(t)&&(Date.now()-t>45*60*1000);
 var ended=0;document.querySelectorAll('#deals [data-listing-card]').forEach(function(c){if(isEnded(c))ended++;});
 if(!stale&&!ended)return;
 banner.hidden=false;
 var msg=document.createElement('span');
 msg.textContent=stale?'This snapshot is over 45 minutes old — some auctions may have ended.':'Some auctions in this snapshot have ended and are hidden.';
 var btn=document.createElement('button');btn.className='stale-toggle';btn.type='button';btn.textContent='Show ended snapshot';
 btn.addEventListener('click',function(){showEnded=!showEnded;btn.textContent=showEnded?'Hide ended':'Show ended snapshot';applyFilters();refreshStats();});
 banner.appendChild(msg);banner.appendChild(btn);
})();
function relTime(iso){
 var t=new Date(iso).getTime();if(isNaN(t))return'';
 var s=Math.max(0,Math.floor((Date.now()-t)/1000));
 if(s<60)return'now';
 var m=Math.floor(s/60);if(m<60)return m+'m ago';
 var h=Math.floor(m/60);if(h<24)return h+'h ago';
 var d=Math.floor(h/24);return d+'d ago';
}
function endsIn(iso){
 var t=new Date(iso).getTime();if(isNaN(t))return'';
 var s=Math.floor((t-Date.now())/1000);
 if(s<=0)return'Ended';
 var d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);
 if(d>0)return d+'d left';
 if(h>0)return h+'h left';
 return Math.max(m,1)+'m left';
}
function tickTimes(){
 document.querySelectorAll('[data-rel-time]').forEach(function(el){el.textContent=relTime(el.dataset.relTime);});
 document.querySelectorAll('[data-ends]').forEach(function(el){
  var isos=(el.dataset.endsGroup||el.dataset.ends||'').split('|').filter(Boolean);
  var next=isos.filter(function(iso){return new Date(iso).getTime()>Date.now();})[0];
  el.textContent=next?endsIn(next):'Ended';
 });applyFilters();refreshStats();
}
tickTimes();setInterval(tickTimes,30000);
var sortSel=document.getElementById('sort');
if(sortSel){sortSel.addEventListener('change',function(){
 var grid=document.querySelector('#deals .grid');if(!grid)return;
 var cards=Array.prototype.slice.call(grid.querySelectorAll('[data-listing-card]'));
 cards.sort(function(a,b){
  if(sortSel.value==='discount')return parseFloat(a.dataset.discount)-parseFloat(b.dataset.discount);
  if(sortSel.value==='saved')return parseFloat(b.dataset.save||0)-parseFloat(a.dataset.save||0);
  if(sortSel.value==='ending')return nextEndsTs(a)-nextEndsTs(b);
  return parseInt(a.dataset.order)-parseInt(b.dataset.order);
 });
 cards.forEach(function(c){grid.appendChild(c);});
});}
document.querySelectorAll('[data-tab]').forEach(function(btn){
 btn.addEventListener('click',function(){
  document.querySelectorAll('[data-tab]').forEach(function(b){b.classList.remove('active')});
  btn.classList.add('active');
  document.getElementById('live-panel').style.display=btn.dataset.tab==='live'?'':'none';
  document.getElementById('recent-panel').style.display=btn.dataset.tab==='recent'?'':'none';
 });
});
document.querySelectorAll('form.alert-form').forEach(function(form){
 var chip=form.querySelector('.chipbtn');if(chip)chip.addEventListener('click',function(){var inp=form.querySelector('input[type=number]');if(inp){inp.value=chip.dataset.suggest;inp.focus();}});
 function alertTrack(name,extra){if(window.umami&&window.umami.track){var props={page_type:'card',card_slug:form.dataset.slug||'',locale:form.dataset.locale||'en'};if(extra)for(var k in extra)props[k]=extra[k];window.umami.track(name,props);}}
 // Denominator for card-page funnel (separate from homepage alert_modal_open):
 // alert_form_view fires once per page load when the form first enters the
 // viewport; alert_form_focus once on first interaction. Neither repeats.
 var formViewed=false;
 function markFormView(){if(formViewed)return;formViewed=true;alertTrack('alert_form_view');}
 if('IntersectionObserver' in window){var io=new IntersectionObserver(function(entries){entries.forEach(function(en){if(en.isIntersecting){markFormView();io.disconnect();}});},{threshold:0.3});io.observe(form);}
 else{markFormView();}
 var formFocused=false;
 form.addEventListener('focusin',function(){if(formFocused)return;formFocused=true;alertTrack('alert_form_focus');});
 var prefLink=form.querySelector('.channel-pref-link');
 if(prefLink)prefLink.addEventListener('click',function(){alertTrack('alert_channel_pref',{channel:'telegram_discord'});var msg=form.querySelector('.channel-pref-msg');if(msg)msg.hidden=false;prefLink.hidden=true;});
 var lastInvalid=0;
 form.addEventListener('invalid',function(ev){var now=Date.now();if(now-lastInvalid<1000)return;lastInvalid=now;alertTrack('alert_submit_invalid',{reason:(ev.target&&ev.target.name)||'field'});},true);
 form.addEventListener('submit',function(ev){
  ev.preventDefault();
  var status=form.querySelector('.form-status');
  var data=Object.fromEntries(new FormData(form).entries());
  if(data.max_price_hkd){data.max_price_hkd=Number(data.max_price_hkd);delete data.max_price_usd;}
  else if(data.max_price_usd){data.max_price_usd=Number(data.max_price_usd);data.max_price_hkd=Math.round(data.max_price_usd*Number(form.dataset.usdHkd||7.8));}
  else{delete data.max_price_usd;delete data.max_price_hkd;}
  var btn=form.querySelector('button[type=submit]');if(btn)btn.disabled=true;
  status.textContent=form.dataset.locale==='zh'?'傳送中…':'Sending…';
  alertTrack('alert_submit_attempt',{selection_type:data.selection_type||'',has_target_price:!!data.max_price_hkd});
  fetch('/api/alert',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(data)})
   .then(function(r){return r.json().then(function(j){return{ok:r.ok,status:r.status,j:j}})})
   .then(function(res){
     var zh=form.dataset.locale==='zh';
     // alert_submit_success only on API 2xx; non-2xx is alert_submit_error.
     if(res.ok){alertTrack('alert_submit_success',{selection_type:data.selection_type||''});}
     else{alertTrack('alert_submit_error',{status:res.status||0,error:(res.j&&res.j.error)||''});}
     if(res.ok&&res.j.confirmation_sent){status.textContent=zh?'請查看電郵，撳確認連結啟動提醒。':'Check your email and tap the confirmation link to activate this alert.';form.reset();}
     else if(res.ok){status.textContent=zh?'提醒已儲存。如未啟動，請查看電郵確認連結。':'Alert saved. If it is not active yet, check your email for a confirmation link.';form.reset();}
     else if(res.j.message){status.textContent=res.j.message;}
     else if(res.j.error==='rate_limited'){status.textContent=zh?'提醒登記太頻密，請一小時後再試。':'Too many alert signups. Please try again in an hour.';}
     else{status.textContent=zh?'提醒登記暫時未能使用，請稍後再試。':'Alert signup is not available right now. Please try again later.';}
   })
   .catch(function(){alertTrack('alert_submit_error',{status:0,error:'network'});status.textContent=form.dataset.locale==='zh'?'提醒登記暫時未能使用，請稍後再試。':'Alert signup is not available right now. Please try again later.';})
   .finally(function(){if(btn)btn.disabled=false;});
 });
});
"""


def head(title, desc, canonical, og_image, hreflang=False, extra="", alternates=None, lang="en"):
    alt = ""
    if hreflang:
        alt = (f'<link rel="alternate" hreflang="zh-Hant" href="{SITE}/" />'
               f'<link rel="alternate" hreflang="en" href="{SITE}/en/" />'
               f'<link rel="alternate" hreflang="x-default" href="{SITE}/" />')
    if alternates:
        alt = "".join(f'<link rel="alternate" hreflang="{k}" href="{v}" />' for k, v in alternates)
    return f"""<!DOCTYPE html>
<html lang="{lang}">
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
<meta property="og:locale" content="{"zh_HK" if lang.startswith("zh") else "en_US"}" />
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


def header(locale="en", paired_slug=None):
    if locale == "zh":
        switch = (f"/en/cards/{paired_slug}/" if paired_slug else "/en/")
        return f"""<body>
<header><div class="nav">
<a class="brand" href="/"><img class="sr-logo" src="/logo-icon.png?v=4" alt="" width="36" height="36">SlabRadar</a>
<nav><a href="/">即時低水</a><a href="/#methodology">運作原理</a><a class="lang-cta" href="{switch}" aria-label="English version" title="English">🌐 English</a></nav>
</div></header>"""
    switch = (f"/zh/cards/{paired_slug}/" if paired_slug else "/")
    return f"""<body>
<header><div class="nav">
<a class="brand" href="/en/"><img class="sr-logo" src="/logo-icon.png?v=4" alt="" width="36" height="36">SlabRadar</a>
<nav><a href="/en/#deals">Live deals</a><a href="/en/#how">How it works</a><a href="/en/#faq">FAQ</a><a class="lang-cta" href="{switch}" aria-label="中文版" title="中文">🌐 中文</a></nav>
</div></header>"""


def footer(locale="en"):
    if locale == "zh":
        return """<footer>
<p>SlabRadar 追蹤 eBay 日版 Pokémon PSA 10 盤源，對照日本市價（以 SNKRDUNK 成交價為主）。掛盤價（ASK）會分開標明，唔係成交價。</p>
<p class="note">聯盟披露：本站 eBay 連結係聯盟連結，你經連結購買，SlabRadar 可能收到佣金，你唔使俾多啲。拍賣價係現價、未截標，落標前請自行核對。</p>
<p class="note"><a href="/en/">English version</a></p>
</footer>
<script>""" + JS + """</script>
</body>
</html>"""
    return """<footer>
<p>SlabRadar tracks Japanese Pokémon PSA 10 slabs on eBay against the Japan Market Price, anchored in SNKRDUNK sold prices. ASK listings are labelled separately and are not sold prices.</p>
<p class="note">Affiliate disclosure: eBay links on this site are affiliate links. If you buy through them, SlabRadar may earn a commission at no extra cost to you. Auction prices are current bids, not final prices — always verify the listing before bidding.</p>
<p class="note"><a href="/">繁體中文版</a></p>
</footer>
<script>""" + JS + """</script>
</body>
</html>"""


def freshest_jp_by_url(data):
    """Freshest scanner JP reference per SNKR URL across all deal collections.

    Live deals are as of generated_at; historical/closed records are as of
    their closed_date. This keeps the 20 curated pages on scanner data even
    when a card has no live below-market deal this scan, instead of falling
    back to the hand-registered en_cards.json snapshot. Cards with no scanner
    record at all still fall back to that snapshot (labelled by its as-of).
    """
    generated = data.get("generated_at") or ""
    best = {}
    collections = [
        ("auction_deals", lambda r: generated),
        ("historical_deals", lambda r: r.get("closed_date") or ""),
        ("closed_outcomes", lambda r: r.get("closed_date") or ""),
    ]
    for name, asof_of in collections:
        for r in data.get(name, []) or []:
            url = r.get("snkr_url")
            if not url or not r.get("snkr_ref_hkd"):
                continue
            asof = str(asof_of(r) or "")
            if url not in best or asof > best[url]["asof"]:
                best[url] = {
                    "type": r.get("snkr_price_type") or "SOLD",
                    "hkd": float(r["snkr_ref_hkd"]),
                    "jpy": r.get("snkr_ref_jpy"),
                    "asof": asof,
                    "series": r.get("series") or "",
                    "search_key": r.get("search_key") or "",
                }
    return best


def benchmark(card, deal, rate, jp_by_url=None):
    """Return (type, usd, jpy, asof): live deal, else freshest scanner
    record for this SNKR URL, else the registry snapshot (stale, labelled)."""
    if deal:
        return (deal.get("snkr_price_type") or "SOLD",
                usd(float(deal.get("snkr_ref_hkd") or 0), rate),
                deal.get("snkr_ref_jpy"), None)
    fresh = (jp_by_url or {}).get(card["snkr_url"])
    if fresh:
        return (fresh["type"], usd(fresh["hkd"], rate), fresh["jpy"], fresh["asof"])
    return (card["benchmark_type"], usd(float(card["benchmark_hkd"]), rate),
            card["benchmark_jpy"], card["benchmark_asof"])


def badge(btype):
    if btype == "ASK":
        return '<span class="badge ask">JP Ask · not sold</span>'
    return '<span class="badge sold">JP Sold</span>'


def label_tier(btype, listing="bin"):
    """Task 4A four-tier label strength = price certainty.

    L1 BIN+JP Sold (and verified sold history): Save + green %.
    L2 Bid+JP Sold / L3 BIN+JP Ask: no Save, muted grey %.
    L4 Bid+JP Ask: no Save, no % at all (both sides unsettled).
    """
    if listing == "sold":
        return 1
    ask = btype == "ASK"
    auction = listing == "auction"
    if auction and ask:
        return 4
    if ask:
        return 3
    if auction:
        return 2
    return 1


def vs_label(total, bench, btype, listing="bin", locale="en"):
    """Tiered honest gap label; basis (JP Ask/Sold) always named."""
    if not bench or total is None or total >= bench:
        return ""
    pct = round((1 - total / bench) * 100)
    if pct <= 0:
        return ""
    tier = label_tier(btype, listing)
    if locale == "zh":
        if tier == 1:
            # Verified sold history keeps full strength; basis still named
            # (a sold-vs-Ask record must not claim JP Sold).
            tag = "成交" if listing == "sold" else "一口價"
            basis = "低於日本掛盤" if btype == "ASK" else "低於日本成交價"
            return f"{basis} {pct}% · {tag}"
        if tier == 2:
            return f"現價低於日本成交價 {pct}% · 未截標"
        if tier == 3:
            return f"低於日本掛盤 {pct}%（掛盤價，未成交）· 一口價"
        return "現價對日本掛盤（未成交）· 未截標"
    if tier == 1:
        tag = "Sold" if listing == "sold" else "BIN"
        basis = "vs JP Ask" if btype == "ASK" else "vs JP Sold"
        return f"{basis}: -{pct}% · {tag}"
    if tier == 2:
        return f"Current bid {pct}% below JP Sold · not final"
    if tier == 3:
        return f"{pct}% below JP Ask (asking price, not sold) · BIN"
    return "Current bid vs JP Ask (not sold) · not final"


def off_badge(total, bench, btype="SOLD", listing="bin", locale="en",
              ends_soon=False):
    """Image pill: L1 keeps the green % pill; L2-L4 are muted status
    pills with no %. "ending soon" only when the auction ends within
    24h (ends_soon, computed by the caller); otherwise the neutral
    "Current bid" / "Auction" wording is used."""
    label = vs_label(total, bench, btype, listing, locale)
    if not label:
        return ""
    tier = label_tier(btype, listing)
    if tier == 1:
        return f'<span class="offbadge">{label}</span>'
    if locale == "zh":
        if tier == 2:
            text = "出價 · 即將截標" if ends_soon else "拍賣現價"
        elif tier == 3:
            text = "日本掛盤 · 未成交"
        else:
            text = "出價 · 日本掛盤 · 即將截標" if ends_soon else "出價 · 日本掛盤"
    else:
        if tier == 2:
            text = "Bid · ending soon" if ends_soon else "Current bid"
        elif tier == 3:
            text = "JP Ask · not sold"
        else:
            text = "Bid · JP Ask · ending soon" if ends_soon else "Bid · JP Ask"
    return f'<span class="offbadge muted">{text}</span>'


def vs_line(btype, bench, total=None, locale="en", rate=7.8, listing="bin"):
    label = vs_label(total, bench, btype, listing, locale)
    if not label:
        return ""
    if label_tier(btype, listing) != 1:
        # Bid and/or JP Ask: no Save amount, muted grey small text.
        return f'<p class="saveline muted">{label}</p>'
    if locale == "zh":
        return f'<p class="saveline"><b>{label}</b> · 平 {money_hkd((bench-total)*rate)}</p>'
    return f'<p class="saveline"><b>{label}</b> · Save ${bench-total:,.0f}</p>'


def price_grid(ebay_label, total, btype, bench, locale="en", rate=7.8):
    if locale == "zh":
        jp_label = "日本掛盤價" if btype == "ASK" else "日本成交價"
        return (f'<div class="prices"><div class="price price-ebay"><small>{ebay_label}</small>'
                f'<strong>{money_hkd(total * rate)}</strong></div>'
                f'<div class="price price-jp"><small>{jp_label}</small>'
                f'<strong>{money_hkd(bench * rate)}</strong></div></div>')
    jp_label = "JP Ask" if btype == "ASK" else "JP Sold"
    return (f'<div class="prices"><div class="price price-ebay"><small>{ebay_label}</small>'
            f'<strong>{money(total)}</strong></div>'
            f'<div class="price price-jp"><small>{jp_label}</small>'
            f'<strong>{money(bench)}</strong></div></div>')


def alert_form(card, jp_by_url=None, rate=7.8, locale="en", bench_usd=None):
    """Real /api/alert signup (replaces the old waitlist).

    If the scanner has a record for this card we can derive the exact
    card_key (series|search_key) and subscribe as db_auto (auto-match).
    Otherwise subscribe as wishlist_freetext, which Lau reviews manually —
    never pretend an unmapped card auto-matches.
    """
    fresh = (jp_by_url or {}).get(card["snkr_url"]) or {}
    series = str(fresh.get("series") or "").strip().upper()
    search_key = str(fresh.get("search_key") or "").strip().upper()
    if series and search_key:
        selection = "db_auto"
        card_key = f"{series}|{search_key}"
    else:
        selection = "wishlist_freetext"
        card_key = ""
    zh = locale == "zh"
    # Optional 90%-of-JP suggestion chip; never prefilled (blank already
    # triggers at >=8% below JP, prefilling would tighten to >=10%).
    chip = ""
    if bench_usd:
        if zh:
            sug = round(bench_usd * rate * 0.9)
            chip = (f'<p class="note"><button type="button" class="chipbtn" '
                    f'data-suggest="{sug}">建議上限 HK${sug:,}（日本價 9 折，選填）</button></p>')
        else:
            sug = round(bench_usd * 0.9)
            chip = (f'<p class="note"><button type="button" class="chipbtn" '
                    f'data-suggest="{sug}">Suggested max ${sug:,} (90% of JP price, optional)</button></p>')
    email_label = "接收提醒嘅電郵" if zh else "Email for deal alerts"
    if zh:
        # Backend matching reads max_price_hkd; submit HKD directly.
        price_field = """<label>目標價上限（連運費，HK$，選填）
<input type="number" name="max_price_hkd" min="1" step="1" inputmode="numeric" placeholder="留空＝低過日本市價即通知" /></label>"""
        submit_label = "設定提醒"
    else:
        price_field = """<label>Max price incl. shipping (US$, optional)
<input type="number" name="max_price_usd" min="1" step="1" inputmode="numeric" placeholder="Leave blank = any below-market price" /></label>"""
        submit_label = "Set deal alert"
    return f"""<form class="alert-form" method="post" action="/api/alert" data-usd-hkd="{rate}" data-locale="{locale}" data-slug="{esc(card['slug'])}">
<input type="hidden" name="selection_type" value="{selection}" />
<input type="hidden" name="card_key" value="{esc(card_key)}" />
<input type="hidden" name="card_name" value="{esc(card['english_name'])} {esc(card['card_number'])}" />
<input type="hidden" name="series" value="{esc(fresh.get('series') or card['set_name_en'])}" />
<input type="hidden" name="number" value="{esc(fresh.get('search_key') or card['card_number'])}" />
<input type="hidden" name="trigger" value="ending_2h_or_bin" />
<input type="hidden" name="locale" value="{locale}" />
<label>{email_label}
<input type="email" name="email" required autocomplete="email" placeholder="you@example.com" /></label>
{price_field}
{chip}
<button class="btn" type="submit" data-selection="{selection}">{submit_label}</button>
<p class="form-status note" role="status"></p>
<p class="note"><button type="button" class="channel-pref-link" style="background:none;border:0;padding:0;color:inherit;text-decoration:underline;cursor:pointer;font:inherit">{'較想用 Telegram / Discord 收通知？' if zh else 'Prefer Telegram / Discord alerts?'}</button><span class="channel-pref-msg" hidden>{'收到！而家先用 Email，有 Telegram / Discord 通知會再公布。' if zh else 'Noted — email for now; we will announce Telegram / Discord alerts if they launch.'}</span></p>
</form>"""

def card_view(card, deals_by_url, rate, jp_by_url=None):
    matches = deals_by_url.get(card["snkr_url"], [])
    deal = min(matches, key=lambda z: float(z.get("ebay_current_hkd") or 0) + float(z.get("ebay_shipping_hkd") or 0)) if matches else None
    btype, bench_usd, bench_jpy, asof = benchmark(card, deal, rate, jp_by_url)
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


def card_tile(card, deals_by_url, rate, order=0, heading="h2", internal_cta=False, jp_by_url=None, locale="en"):
    deal, btype, bench, _jpy, _asof, total = card_view(card, deals_by_url, rate, jp_by_url)
    listing = (deal.get("listing_type") or "").lower() if deal else "none"
    listing_label = {"auction": "Auction", "bin": "Buy It Now"}.get(listing, "Price page")
    if deal and bench:
        pct = total / bench * 100
        deal_line = vs_line(btype, bench, total, locale=locale, rate=rate, listing=listing)
        ebay = ebay_url(deal, card["slug"])
        price_box = price_grid('eBay 連運費' if locale=='zh' else 'eBay + ship', total, btype, bench, locale, rate)
        discount = f"{pct:.2f}"
    else:
        deal_line = vs_line(btype, bench, locale=locale, rate=rate)
        ebay = ebay_search_url(card)
        price_box = '<div class="prices"><div class="price price-ebay"><small>eBay</small><strong>—</strong></div></div>'
        discount = "999"
    prefix = "/zh" if locale == "zh" else "/en"
    if internal_cta:
        # Only a true live deal (>=8% below the JP reference, same rule as
        # the hub matrix) earns the filled-green "View deal" CTA. No-deal
        # tiles (eBay —, or a listing not >=8% below) get a neutral
        # secondary "View price guide" so the button never implies a deal
        # that is not there. Applies to every internal tile: all 6 hubs
        # plus related-card tiles on EN/ZH card pages.
        live_deal = bool(deal and bench and total is not None
                         and total <= bench * 0.92)
        btn_class = "btn" if live_deal else "btn secondary"
        if locale == "zh":
            cta_label = "查看價錢"
        else:
            cta_label = "View deal" if live_deal else "View price guide"
        cta = f'<div class="cta"><a class="{btn_class}" href="{prefix}/cards/{card["slug"]}/">{cta_label}</a></div>'
    else:
        cta = (f'<div class="cta"><a class="btn" href="{esc(ebay)}" target="_blank" rel="sponsored noopener" '
               f'data-track="ebay_click" data-slug="{card["slug"]}" data-listing="{listing}" '
               f'data-benchmark="{btype.lower()}">View on eBay ↗</a></div>')
    return f"""<article class="card" data-listing-card="{listing}" data-order="{order}" data-discount="{discount}" data-ends-ts="{ends_ts(deal)}">
<a class="thumb" href="{prefix}/cards/{card['slug']}/"><img src="{esc(official_image_for(card['slug']) or (deal['image_url'] if deal else card['image_url']))}" alt="{esc(card['english_name'])} Japanese PSA 10 slab" data-fallback-name="{esc(card['english_name'])}" loading="lazy" referrerpolicy="no-referrer" /></a>
<{heading}><a href="{prefix}/cards/{card['slug']}/">{esc(card.get('chinese_name') if locale=='zh' and card.get('chinese_name') else short_curated_name(card))}</a></{heading}>
<p class="meta">{esc(card['card_number'])} · PSA 10 · {listing_label}</p>
{price_box}
{deal_line}
{cta}
</article>"""



def short_curated_name(card):
    """Board display name for curated cards; PSA 10 lives in the meta line."""
    name = f"{card['english_name']} · {card['set_name_en']}"
    return name.replace("1st Edition", "1st Ed.")


_ACRONYMS = {"CD", "BW", "BW-P", "SM-P", "XY-P", "S-P", "DP-P", "ADV-P",
             "DPT-P", "L-P", "SM", "XY", "DP", "VS", "SV", "GX", "VMAX",
             "VSTAR", "LV.X", "SAR", "MC", "PLAY", "DX", "SR"}


def _case_word(word):
    if "-" in word and not re.fullmatch(r"[A-Za-z]+-[A-Za-z]", word):
        return "-".join(_case_word(part) for part in word.split("-"))
    core = word.rstrip(".,:")
    suffix = word[len(core):]
    upper = core.upper()
    if upper.startswith("DX'"):
        return "DX's" + suffix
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
    text = re.sub(r"\bhigh[- ]?cls\.?\s*dk\.?\b", " ", text, flags=re.I)
    text = re.sub(r"\brsc\.tm\.dx's\b", "Rescue Team DX's", text, flags=re.I)
    text = re.sub(r"\bp\.m\.d\.?\b", " ", text, flags=re.I)
    text = re.sub(r"\b[A-Za-z]\d{4}\b", " ", text)  # cert-like tail e.g. Q5939
    text = re.sub(r"\bgem\s+mi\w*\b", " ", text, flags=re.I)  # truncated Gem Mint
    text = re.sub(r"\b(?:japanes|japane)\b", " ", text, flags=re.I)
    text = re.sub(r"\b\d{2,3}/\d{2,3}\b", " ", text)  # before #-number strip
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
    text = re.sub(r"\s+\d{4}\s*$", " ", text)  # short cert tail e.g. PSA 8314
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
    # Drop repeated two-word phrases (Gengar VMAX Gengar VMAX).
    text = re.sub(r"\b([A-Za-z]+\s+[A-Za-z0-9.]+)\s+\1\b", r"\1", text, flags=re.I)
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
    text = re.sub(r"(Rescue Team DX's Pikachu)\.?\s+Rescue Team$", r"\1", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip(" -#")



_SPECIES = ("Pikachu|Charizard|Mewtwo|Mew|Gengar|Eevee|Umbreon|Espeon|"
            "Vaporeon|Jolteon|Flareon|Glaceon|Leafeon|Sylveon|Rayquaza|"
            "Dragonite|Gyarados|Blastoise|Venusaur|Alakazam|Machamp|Raichu|"
            "Crobat|Giratina|Celebi|Jirachi|Hoopa|Altaria|Cramorant|Skarmory|"
            "Yanmega|Kingdra|Psyduck|Slowpoke|Slowbro|Ditto|Magneton|"
            "Charmander|Pichu|Tyranitar|Ninetales|Arbok|Zapdos|Aerodactyl|"
            "Scizor|Archeops|Suicune|Rowlet|Cynthia|Jessie & James|"
            "Bulbasaur|Squirtle|Snorlax|Lapras|Articuno|Moltres|Lugia|Ho-Oh|"
            "Gardevoir|Lucario|Greninja|Mimikyu|Rowlet|Litten|Popplio|"
            "Togepi|Marill|Wooper|Mareep|Houndoom|Ampharos|Blissey|"
            "Salamence|Metagross|Milotic|Absol|Flygon|Aggron|Latias|Latios|"
            "Kyogre|Groudon|Dialga|Palkia|Darkrai|Shaymin|Arceus|Zoroark|"
            "Reshiram|Zekrom|Kyurem|Genesect|Xerneas|Yveltal|Zygarde|"
            "Decidueye|Incineroar|Primarina|Lunala|Solgaleo|Necrozma|"
            "Zacian|Zamazenta|Eternatus|Corviknight|Toxtricity|Alcremie|"
            "Koraidon|Miraidon|Terapagos|Ogerpon|Pecharunt|Bulbasaur")
_SPECIES_RE = re.compile(
    r"(?P<mod>(?:[A-Z][\w'-]*'s\s+|Lt\.\s+Surge's\s+|Dark\s+|Armored\s+|"
    r"Detective\s+|Warm\s+|Cosplay\s+|Poncho-Wearing\s+|Tea Party\s+|"
    r"Pretend Team Skull\s+|Rescue Team DX's\s+|Shiny\s+)?)"
    r"(?P<species>" + _SPECIES + r")"
    r"(?P<variant>(?:\s+(?:ex|EX|GX|VMAX|VSTAR|V|LV\.X|G|Crystal|Bros\.))*)\b")


def species_first(clean):
    """'SM-P Promo Red's Pikachu' -> "Red's Pikachu · SM-P Promo".

    Same 'Species · Set' shape for curated and non-curated tiles alike,
    so narrow 2-column cards never truncate the Pokemon name.
    """
    if " · " in clean:
        left, right = clean.split(" · ", 1)
        lm = _SPECIES_RE.search(left)
        if lm and lm.start() == 0:
            return clean
        clean = f"{left} {right}"
    m = _SPECIES_RE.search(clean)
    if not m:
        return clean
    species = re.sub(r"\s+", " ", m.group(0)).strip()
    prefix = clean[:m.start()].strip(" -·")
    suffix = clean[m.end():].strip(" -·")
    # XY Promo - XY-P Hoopa: drop the duplicated promo code.
    prefix = re.sub(r"\b(XY|BW|SM) Promo\s*-\s*\1-P$", r"\1-P Promo", prefix)
    rest = " ".join(x for x in (prefix, suffix) if x)
    rest = re.sub(r"\s+", " ", rest).strip(" -·")
    return f"{species} · {rest}" if rest else species


def display_name(title):
    """Species-first display name: 'Ditto · Clash at the Summit 1st Ed.'

    The species phrase usually follows the card number in eBay titles
    (#064 DITTO, 004/L-P Gyarados-HOLO); move it to the front so narrow
    2-column tiles never truncate the Pokemon name. Falls back to the
    cleaned title when no species phrase is recognisable.
    """
    clean = clean_ebay_title(title)
    raw = re.sub(r"\s+", " ", str(title or ""))
    m = re.search(r"#\s*\d+(?:/[A-Za-z-]+)?\s+([A-Za-z][A-Za-z'\.\- ]{1,40}?)(?:\s*-?\s*(?:HOLO|PSA|GEM)\b|\s+Japanese\b|$)", raw, flags=re.I)
    if not m:
        m = re.search(r"\b\d{2,3}/[A-Za-z-]+\s+([A-Za-z][A-Za-z'\.\- ]{1,40}?)(?:\s*-?\s*(?:HOLO|PSA|GEM)\b|\s+Japanese\b|$)", raw, flags=re.I)
    if not m:
        return species_first(clean)
    species = clean_ebay_title(m.group(1))
    if not species or len(species.split()) > 4 or re.search(r'\b(full art|stamp|promo|edition|series|collection)\b', species, flags=re.I):
        return species_first(clean)
    rest = re.sub(re.escape(species), "", clean, flags=re.I)
    rest = re.sub(r"\s+", " ", rest).strip(" -·")
    return species_first(f"{species} · {rest}") if rest else species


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
    # Headline = cheapest listing still live at build time; an ended
    # cheapest listing must not hide or headline the whole group.
    now_ts = datetime.now(timezone.utc).timestamp()
    deal = next((d for d in group if ends_ts(d) > now_ts), group[0])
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
        name = display_name(deal.get("card_name"))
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
    # Countdown carries every auction end in the group (earliest first);
    # the frontend shows the nearest still-live one and only hides the
    # tile when every listing has ended.
    auctions = sorted((d for d in group if ends_ts(d) != 9999999999
                       and d.get("item_end_time")), key=ends_ts)
    soonest = auctions[0] if auctions else deal
    ends_group = "|".join(d["item_end_time"] for d in auctions)
    ends_list = ",".join(str(ends_ts(d)) for d in group)
    listings_html = ""
    if len(group) > 1:
        rows = []
        for other in group:
            if other is deal:
                continue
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
    guide_html = (f'<a class="guide" href="/en/cards/{slug}/">Price guide →</a>'
                  if curated else "")
    subline = f'<div class="subline">{guide_html}{listings_html}</div>'
    ends_chip = (f'<span class="endschip" data-ends="{esc(soonest["item_end_time"])}" '
                 f'data-ends-group="{esc(ends_group)}">Ending soon</span>'
                 if auctions else "")
    return f"""<article class="card" data-listing-card="{esc(' '.join(types))}" data-order="{order}" data-discount="{pct:.2f}" data-save="{bench-total:.2f}" data-ends-ts="{max(ends_ts(d) for d in group)}" data-ends-list="{ends_list}" data-listings="{len(group)}" data-search="{esc(search_text)}">
<a class="thumb" href="{esc(thumb_link)}"{external}>{off_badge(total, bench, btype, listing, ends_soon=bool(auctions) and 0 < ends_ts(soonest) - now_ts <= 24 * 3600)}{ends_chip}<img src="{esc(deal.get('image_url') or '')}" alt="{esc(name)} Japanese PSA 10 slab" data-fallback-name="{esc(name)}" loading="lazy" referrerpolicy="no-referrer" /></a>
<h2><a href="{esc(title_link)}"{external}>{esc(name)}</a></h2>
<p class="meta">{esc(number)} · PSA 10 · {listing_label}</p>
{price_grid("eBay + ship", total, btype, bench)}
{vs_line(btype, bench, total, listing=listing)}
{subline}
<div class="cta"><a class="btn" href="{esc(ebay)}" target="_blank" rel="sponsored noopener" data-track="ebay_click" data-slug="{esc(slug)}" data-listing="{listing}" data-benchmark="{btype.lower()}">View on eBay ↗</a></div>
</article>"""


def sold_date_label(closed_date):
    """Short sold date for narrow mobile tiles: 'Sold Dec 16'."""
    try:
        d = datetime.strptime(str(closed_date or ""), "%Y-%m-%d")
    except ValueError:
        return f"Sold {closed_date}" if closed_date else "Sold"
    return f"Sold {d.strftime('%b')} {d.day}"


def recent_sales(closed, rate, limit=24, curated_by_url=None):
    """Verified eBay sales that closed below the JP reference.

    Only verified_sold outcomes with a real amount; unsold and
    unverified records never appear. Returns (tiles_html, stats dict).
    """
    sold = [h for h in (closed or []) if h.get("verified_sold")
            and str(h.get("outcome", "")).lower() == "sold"
            and float(h.get("ebay_last_sold_hkd") or 0) > 0]
    below = [h for h in sold if h.get("below_snkr_ref")]
    below.sort(key=lambda z: z.get("item_end_time") or z.get("closed_date") or "",
               reverse=True)
    dates = sorted({h.get("closed_date") for h in sold if h.get("closed_date")})
    tiles = []
    for h in below[:limit]:
        total = usd(float(h["ebay_last_sold_hkd"]), rate)
        bench = usd(float(h.get("snkr_ref_hkd") or 0), rate)
        btype = h.get("snkr_price_type") or "SOLD"
        curated = (curated_by_url or {}).get(h.get("snkr_url"))
        name = (short_curated_name(curated) if curated
                else display_name(h.get("card_name")))
        slug = "recent" + re.sub(r"\D", "", str(h.get("ebay_item_id") or ""))
        url = ebay_url(h, slug)
        q = quote(f"pokemon japanese {name} {h.get('search_key') or ''} psa 10")
        find_url = (f"https://www.ebay.com/sch/i.html?_nkw={q}&_sop=15&mkcid=1"
                    f"&mkrid=711-53200-19255-0&siteid=0&campid={EPN_CAMP_ID}"
                    f"&customid={custom_id(slug)}&toolid=10001&mkevt=1")
        tiles.append(f"""<article class="card">
<a class="thumb" href="{esc(url)}" target="_blank" rel="sponsored noopener" data-track="ebay_click" data-slug="{esc(slug)}" data-listing="sold" data-benchmark="{btype.lower()}">{off_badge(total, bench, btype, "sold")}<img src="{esc(h.get('image_url') or '')}" alt="{esc(name)} Japanese PSA 10 slab" data-fallback-name="{esc(name)}" loading="lazy" referrerpolicy="no-referrer" /></a>
<h3>{f'<a href="/en/cards/{curated["slug"]}/">{esc(name)}</a>' if curated else esc(name)}</h3>
<p class="meta">{esc(h.get('search_key') or '')} · <span class="soldtag">{esc(sold_date_label(h.get('closed_date')))}</span></p>
{price_grid("eBay sold", total, btype, bench)}
{vs_line(btype, bench, total, listing="sold")}
<div class="cta"><a class="btn" href="{esc(find_url)}" target="_blank" rel="sponsored noopener" data-track="ebay_click" data-slug="{esc(slug)}" data-listing="sold" data-benchmark="{btype.lower()}">Find on eBay ↗</a></div>
</article>""")
    stats = {"sold": len(sold), "below": len(below),
             "from": dates[0] if dates else "", "to": dates[-1] if dates else "",
             "shown": min(limit, len(below))}
    return "".join(tiles), stats



HUBS = [
    ("pikachu", "Pikachu", "比卡超／皮卡丘", ["pikachu"]),
    ("charizard", "Charizard", "噴火龍", ["charizard"]),
    ("umbreon", "Umbreon", "月亮伊布／月伊", ["umbreon"]),
    ("gengar", "Gengar", "耿鬼", ["gengar"]),
    ("mew", "Mew", "夢幻", ["mew ex", "'s mew", " mew "]),
    ("promo", "Promo", "特典卡", ["promo", "-p ", "/sm-p", "/xy-p", "/s-p", "/bw-p", "/dp-p"]),
]
def hubs_for(card):
    hay = (card.get("english_name","") + " " + card.get("set_name_en","") + " " + card.get("card_number","")).lower() + " "
    return [h for h in HUBS if any(k in hay for k in h[3])]
def hub_links(card, locale="en"):
    hs = hubs_for(card)
    if not hs: return ""
    label = "相關專題" if locale=="zh" else "Price-guide hubs"
    links = "".join(f'<a class="chip" href="/en/hubs/{h[0]}/">{esc(h[2] if locale=="zh" else h[1])}</a>' for h in hs)
    return f'<p class="meta">{label}: {links}</p>'
def hub_matrix_rows(members, content, deals_by_url, rate, jp_by_url=None):
    """One row per member card page (zero orphans); prices generated from
    the latest scan data, never hand-written in hub_content.json."""
    release_types = (content or {}).get("release_types") or {}
    rows = []
    for c in members:
        deal, btype, bench, _jpy, _asof, total = card_view(
            c, deals_by_url, rate, jp_by_url)
        pack = CARD_CONTENT.get(c["slug"]) or {}
        set_no = ((content or {}).get("set_names") or {}).get(c["slug"]) or pack.get("set_name_en") or c["set_name_en"]
        number = pack.get("card_number") or c["card_number"]
        release = release_types.get(c["slug"]) or pack.get("rarity") or "Japanese PSA 10"
        jp_ref = (f"{money(bench)} · {'JP Ask · not sold' if btype == 'ASK' else 'JP Sold'}"
                  if bench else "—")
        if deal and bench and total and total <= bench * 0.92:
            listing = (deal.get("listing_type") or "").lower()
            tag = "Bid" if listing == "auction" else "BIN"
            status = (f"Live listing vs JP Ask · {tag}" if btype == "ASK"
                      else f"Live deal ≥8% below JP Sold · {tag}")
        elif deal:
            status = "Live listing, not ≥8% below JP reference"
        else:
            status = "No ≥8% deal now"
        rows.append(
            f'<tr><td><a href="/en/cards/{c["slug"]}/">{esc(c["english_name"])}</a></td>'
            f"<td>{esc(set_no)} · {esc(number)}</td><td>{esc(release)}</td>"
            f"<td>{esc(jp_ref)}</td>"
            f'<td style="font-weight:700">{esc(status)}</td></tr>')
    return "".join(rows)


def hub_content_sections(hub, members, deals_by_url, rate, jp_by_url=None):
    """Expanded hub modules (intro, matrix, traps, pricing, FAQ) for hubs
    with an entry in hub_content.json; other hubs keep the plain tile list.
    Returns (top_html, bottom_html, faqs)."""
    slug, en_name, _zh, _keys = hub
    content = HUB_CONTENT.get(slug)
    if not content:
        return "", "", []
    intro = esc(content.get("intro_en", "")).replace("{count}", str(len(members)))
    top = f"""<section class="block"><h2>{esc(en_name)} Japanese PSA 10, priced against Japan</h2><p>{intro}</p></section>
<section class="block"><h2>Top {esc(en_name)} cards tracked</h2><p class="note">{esc(content.get("matrix_note_en", ""))}</p><div style="overflow-x:auto"><table class="matrix"><thead><tr><th style="width:auto">Card</th><th style="width:auto">Set &amp; No.</th><th style="width:auto">Release type</th><th style="width:auto">JP reference</th><th style="width:auto">Deal status</th></tr></thead><tbody>{hub_matrix_rows(members, content, deals_by_url, rate, jp_by_url)}</tbody></table></div></section>"""
    traps = "".join(
        f"<h3>{esc(t)}</h3><p>{esc(b)}</p>" for t, b in content.get("traps_en", []))
    faqs = [(q, a) for q, a in content.get("faq_en", [])]
    faq_html = "".join(
        f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>"
        for q, a in faqs)
    other_hubs = "".join(
        f'<a href="/en/hubs/{h[0]}/">{esc(h[1])} price guides</a>'
        for h in HUBS if h[0] != slug)
    bottom = f"""<section class="block"><h2>Collector traps: check the printing</h2>{traps}</section>
<section class="block"><h2>How {esc(en_name)} prices are compared</h2><p>{esc(content.get("pricing_en", ""))}</p></section>
<section class="block faq"><h2>{esc(en_name)} PSA 10 FAQ</h2>{faq_html}</section>
<section class="block"><h2>More Japanese PSA 10 price-guide hubs</h2><div class="featuredlinks">{other_hubs}</div></section>"""
    return top, bottom, faqs


def hub_page(hub, cards, zh_cards, deals_by_url, rate, generated, jp_by_url=None):
    slug, en_name, _zh_name, _ = hub
    members = [c for c in cards if hub in hubs_for(c)]
    zh_slugs = {c["slug"] for c in zh_cards}
    tiles = "".join(card_tile(c, deals_by_url, rate, order=i, heading="h2", internal_cta=True, jp_by_url=jp_by_url) for i, c in enumerate(members))
    zh_links = "".join(f'<a href="/zh/cards/{c["slug"]}/">{esc(c.get("chinese_name") or c["english_name"])} · {esc(c["card_number"])}</a>' for c in zh_cards if hub in hubs_for(c))
    title = f"{en_name} Japanese PSA 10 Price Guides | SlabRadar"
    desc = f"{len(members)} {en_name} Japanese PSA 10 price pages: eBay vs Japan Market Price (SNKRDUNK sold, JP Ask labelled), closing history and alerts."
    canonical = f"{SITE}/en/hubs/{slug}/"
    ld = json.dumps({"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","position":1,"name":"Home","item":f"{SITE}/en/"},{"@type":"ListItem","position":2,"name":f"{en_name} price guides","item":canonical}]})
    top_html, bottom_html, faqs = hub_content_sections(
        hub, members, deals_by_url, rate, jp_by_url)
    # Keep unexpanded hubs byte-identical: no stray blank lines.
    top_block = top_html + "\n" if top_html else ""
    bottom_block = bottom_html + "\n" if bottom_html else ""
    extra = f'<script type="application/ld+json">{ld}</script>'
    if faqs:
        # Same FAQPage pattern as card pages; no Product/Offer schema.
        faq_ld = {"@context": "https://schema.org", "@type": "FAQPage",
                  "mainEntity": [{"@type": "Question", "name": q,
                                  "acceptedAnswer": {"@type": "Answer", "text": a}}
                                 for q, a in faqs]}
        extra += f'<script type="application/ld+json">{json.dumps(faq_ld, ensure_ascii=False)}</script>'
    return head(title, desc, canonical, f"{SITE}/og-image-en.png?v=1", extra=extra) + header() + f"""
<main>
<p class="crumb"><a href="/en/">Home</a> / {esc(en_name)} price guides</p>
<h1>{esc(en_name)} Japanese PSA 10 price guides</h1>
<p class="note">{len(members)} verified card pages · JP Sold primary, JP Ask (unsold asking price) always labelled · last scan {esc((generated or "")[:10])}</p>
{top_block}<div class="grid">{tiles}</div>
{bottom_block}{('<section class="block"><h2>繁體中文卡頁</h2><div class="featuredlinks">' + zh_links + '</div></section>') if zh_links else ''}
</main>
""" + footer()

def home_page(cards, deals_by_url, rate, generated, all_deals=None, closed=None, jp_by_url=None):
    def sort_key(pair):
        idx, card = pair
        deal, _b, bench, _j, _a, total = card_view(card, deals_by_url, rate, jp_by_url)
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
    max_off = 0
    for group in groups:
        lead = group[0]
        ref = float(lead.get("snkr_ref_hkd") or 0)
        if ref:
            max_off = max(max_off, round((1 - deal_total_hkd(lead) / ref) * 100))
    recent_tiles, rstats = recent_sales(closed, rate, curated_by_url=curated_by_url)
    featured_links = "".join(
        f'<a href="/en/cards/{c["slug"]}/">{esc(c["english_name"])} · {esc(c["card_number"])}</a>'
        for c in featured)
    hub_links_home = "".join(f'<a href="/en/hubs/{h[0]}/">{h[1]} price guides</a>' for h in HUBS)
    title = "Japanese PSA 10s, Priced Against Japan | SlabRadar"
    desc = ("Live eBay deals on Japanese Pokémon PSA 10 slabs vs JP Sold prices on SNKRDUNK. "
            "USD, shipping included, updated every 30 minutes. JP Ask always labelled.")
    return head(title, desc, f"{SITE}/en/", f"{SITE}/og-image-en.png?v=1", hreflang=True) + header() + f"""
<main>
<section class="hero">
<h1>Japanese PSA 10s, <span class="accent">priced against Japan.</span></h1>
<p>eBay incl. shipping vs Japan Market Price (SNKRDUNK sold, ask labelled) · Updated every 30m · USD</p>
<div class="stats">
<div><b id="stat-live-count">{len(all_deals or [])}</b><span>Live listings</span></div>
<div><b id="stat-best-off">-{max_off}% vs JP</b><span>Biggest gap vs JP price</span></div>
<div><b data-rel-time="{esc(generated)}">recently</b><span>Last scan</span></div>
</div>
</section>
<div class="stale-banner" id="stale-banner" role="alert" hidden data-generated="{esc(generated)}"></div>
<div class="tabs" role="tablist">
<button class="active" data-tab="live">Live Deals</button>
<button data-tab="recent">Recent Sales</button>
</div>
<section id="deals">
<div id="live-panel">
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
<option value="discount">Biggest gap vs JP</option>
<option value="saved">Most $ saved</option>
<option value="ending">Ending soon</option>
</select></label>
</div>
<div class="grid">{''.join(items)}</div>
<p class="note" id="no-results" style="display:none">No live deals match that search.</p>
</div>
<div id="recent-panel" style="display:none">
<p class="note">Latest {rstats['shown']} verified eBay sales that closed below the JP reference ({esc(rstats['from'])} to {esc(rstats['to'])}). Early sample — not a guarantee. JP Ask is an asking price, not a sale.</p>
<div class="grid" style="margin-top:14px">{recent_tiles}</div>
</div>
</section>
<section class="block"><h2>Popular Japanese PSA 10 price guides</h2><div class="featuredlinks">{hub_links_home}</div><p class="note">Verified English price pages for {len(cards)} popular Japanese PSA 10 cards.</p><div class="featuredlinks">{featured_links}</div></section>
<section class="block" id="how">
<h2>How it works</h2>
<div class="trust">
<div><b>1. JP Sold price</b><span>Real SNKRDUNK sold prices in Japan. If only an asking price exists, we label it JP Ask — never as a sale.</span></div>
<div><b>2. eBay scan</b><span>Auctions and Buy It Now listings are checked against the benchmark, shipping included.</span></div>
<div><b>3. You verify and bid</b><span>Open the eBay listing, check the slab and seller, and stay under the suggested maximum bid.</span></div>
</div>
</section>
<section class="block faq" id="faq">
<h2>FAQ</h2>
<details><summary>What do JP Sold and JP Ask mean?</summary><p>JP Sold is a real SNKRDUNK sold price in Japan. JP Ask is the lowest asking price when no recent sale exists — it is not a sold price, and we always label it.</p></details>
<details><summary>Are auction prices final?</summary><p>No. Auction figures are current bids including shipping at the last scan. Prices can rise before the auction ends.</p></details>
<details><summary>Why is there no deal on some cards?</summary><p>Those pages stay live as price pages with the Japan Market Price and an alert signup, so you can see the JP price even when eBay has nothing below it.</p></details>
<details><summary>Does SlabRadar earn money from eBay links?</summary><p>Yes. eBay links are affiliate links and may earn SlabRadar a commission at no extra cost to you.</p></details>
</section>
</main>
""" + footer()



def fmt_money(locale, usd_value, rate):
    return money_hkd(usd_value * rate) if locale == "zh" else money(usd_value)


def _pop_as_of(pop):
    """Registry date: as_of_date is canonical, as_of is legacy fallback."""
    if not pop:
        return ""
    return pop.get("as_of_date") or pop.get("as_of") or ""


def _psa10_pop(pop):
    value = (pop or {}).get("psa10_pop")
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _gem_rate(pop):
    """Gem rate as a 0-1 decimal, shown only with a real denominator.

    Requires total_graded > 0. Uses the stored gem_rate when present
    (and in range); otherwise derives psa10_pop / total_graded. An
    out-of-range stored value is never displayed.
    """
    if not pop:
        return None
    total = pop.get("total_graded")
    if isinstance(total, bool) or not isinstance(total, (int, float)) or total <= 0:
        return None
    gem = pop.get("gem_rate")
    if gem is not None:
        if isinstance(gem, bool) or not isinstance(gem, (int, float)):
            return None
        return gem if 0 <= gem <= 1 else None
    psa10 = _psa10_pop(pop)
    if psa10 is not None and psa10 <= total:
        return psa10 / total
    return None


def price_ladder(locale, bench_usd, total_usd, btype, rate, pop=None):
    """Raw/PSA8/9/10 ladder; hidden until a second tier has price data.

    PSA 10 comparison already sits in the price grid above; pop lives
    in the identity table. A psa10_pop on its own must not revive the
    ladder: it appears only with a real, sourced PSA 9 price in the
    registry entry (psa9_price_usd > 0 plus a non-empty psa9_source).
    """
    psa9_usd = (pop or {}).get("psa9_price_usd")
    psa9_source = str((pop or {}).get("psa9_source") or "").strip()
    if (isinstance(psa9_usd, bool) or not isinstance(psa9_usd, (int, float))
            or psa9_usd <= 0 or not psa9_source):
        return ""
    zh = locale == "zh"
    rows = [f"<tr><th>PSA 9</th><td>{fmt_money(locale, psa9_usd, rate)}"
            f" — {esc(psa9_source)}</td></tr>"]
    psa10 = fmt_money(locale, bench_usd, rate)
    kind = ("日本最低掛盤價（未核實）· 非成交價" if zh and btype == "ASK" else
            "日本最新成交價（SNKRDUNK）" if zh else
            "Japan unsold asking price · not sold" if btype == "ASK" else
            "Japan latest sold price (SNKRDUNK)")
    if total_usd:
        kind += (f"；eBay 連運費現價 {fmt_money(locale, total_usd, rate)}" if zh
                 else f"; eBay incl. shipping now {fmt_money(locale, total_usd, rate)}")
    psa10_pop = _psa10_pop(pop)
    if psa10_pop:
        kind += (f"；PSA 10 數量 {psa10_pop:,}" if zh else f"; PSA 10 population {psa10_pop:,}")
        gem = _gem_rate(pop)
        if gem is not None:
            kind += (f"（10 分率 {gem:.0%}）" if zh else f" (gem rate {gem:.0%})")
        if _pop_as_of(pop):
            kind += f" · {_pop_as_of(pop)}"
    rows.append(f"<tr><th>PSA 10</th><td>{psa10} — {esc(kind)}</td></tr>")
    title = "價格梯" if zh else "Price ladder"
    note = ("裸卡、PSA 8 價格未有可靠數據來源之前唔顯示，唔作數。"
            if zh else
            "Raw and PSA 8 rows appear only when SlabRadar has a reliable price source for them.")
    return (f'<section class="block"><h2>{title}</h2><table>{"".join(rows)}</table>'
            f'<p class="note">{note}</p></section>')


def content_sections(content, locale, pop=None):
    """About + identity table + FAQ for cards with a content pack."""
    if not content:
        return "", []
    zh = locale == "zh"
    about = content.get("about_zh" if zh else "about_en") or ""
    note = content.get("variant_note_zh" if zh else "variant_note_en") or ""
    faqs = content.get("faq_zh" if zh else "faq_en") or []
    fields = [
        ("系列" if zh else "Set",
         f"{content.get('set_name_zh') if zh else content.get('set_name_en')} ({content.get('set_code','')})"),
        ("編號" if zh else "Number", content.get("card_number", "")),
        ("稀有度" if zh else "Rarity", content.get("rarity", "")),
        ("發售日期" if zh else "Released", content.get("release_date", "")),
        ("插畫" if zh else "Illustrator", content.get("illustrator", "")),
    ]
    psa10_pop = _psa10_pop(pop)
    if psa10_pop:
        value = f"{psa10_pop:,}"
        gem = _gem_rate(pop)
        if gem is not None:
            value += (f"（10 分率 {gem:.0%}）" if zh else f" (gem rate {gem:.0%})")
        if _pop_as_of(pop):
            value += f" · {_pop_as_of(pop)}"
        fields.append(("PSA 10 數量" if zh else "PSA 10 population", value))
    rows = "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in fields if v)
    faq_html = ""
    if faqs:
        items = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>"
                        for q, a in faqs)
        faq_html = (f'<section class="block faq"><h2>{"常見問題" if zh else "FAQ"}</h2>{items}</section>')
    html_out = (f'<section class="block"><h2>{"呢張卡係咩" if zh else "About this card"}</h2>'
                f'<p>{esc(about)}</p><p class="note">{esc(note)}</p>'
                f'<table>{rows}</table></section>' + faq_html)
    return html_out, faqs


def card_page(card, deals_by_url, history_by_url, rate, generated, all_cards=None, jpy_to_hkd=None, jp_by_url=None, locale="en", paired=False, content=None, pop=None):
    deal, btype, bench, bench_jpy, asof, total = card_view(card, deals_by_url, rate, jp_by_url)
    zh = locale == "zh"
    name = card.get("chinese_name") if zh and card.get("chinese_name") else card["english_name"]
    setname = card["set_name_en"]
    fmt = lambda v: fmt_money(locale, v, rate)
    if content:
        title = (f"{content['name_zh_hk']} {content['card_number']} 日版 PSA 10 價錢 | SlabRadar" if zh else
                 f"{content['name_en']} {content['card_number']} Japanese PSA 10 Price | SlabRadar")
    else:
        title = (f"{name} {card['card_number']} 日版 PSA 10 價錢 | SlabRadar" if zh else
                 f"{name} {card['card_number']} Japanese PSA 10 Price | SlabRadar")
    date_label = (generated or "")[:10]
    if deal:
        pct = total / bench * 100 if bench else 0
        if zh:
            desc = (f"{name} 日版 PSA 10 即時價：eBay 連運費 {fmt(total)} 對日本市價 {fmt(bench)}"
                    f"（SNKRDUNK {'最低掛盤價，未成交' if btype=='ASK' else '最新成交價'}），"
                    f"成交同掛盤分清，約每 30 分鐘更新，可設定低水提醒。")
        elif btype == "ASK":
            desc = (f"{name} Japanese PSA 10: eBay {money(total)} incl. shipping vs Japan Market "
                    f"Price {money(bench)} based on the lowest SNKRDUNK ask (not sold). "
                    f"Not a sold-price comparison.")
        else:
            desc = (f"{name} Japanese PSA 10: eBay {money(total)} incl. shipping vs Japan Market "
                    f"Price {money(bench)} (SNKRDUNK sold, {date_label}). "
                    f"JP Ask labelled separately.")
        listing = (deal.get("listing_type") or "").lower()
        listing_label = (("一口價" if listing == "bin" else "拍賣 · 現價") if zh else
                         ("Buy It Now" if listing == "bin" else "Auction · current bid"))
        ends = deal.get("item_end_time") or ""
        # A live eBay price (auction bid or BIN ask) is never a sold price,
        # so no discount % headline here: side-by-side prices only. A %
        # claim is reserved for sold-vs-sold comparisons.
        banner = (f'<div class="banner{" ask-banner" if btype=="ASK" else ""}">eBay 連運費 {fmt(total)} · 日本{"掛盤價" if btype=="ASK" else "成交價"} {fmt(bench)}<small>非成交價比較</small></div>' if zh else
                  f'<div class="banner{" ask-banner" if btype=="ASK" else ""}">eBay incl. shipping {money(total)} · {"JP Ask" if btype=="ASK" else "JP Sold"} {money(bench)}<small>Not a sold-price comparison</small></div>')
        ebay = ebay_url(deal, card["slug"])
        deal_panel = f"""<div class="price"><small>{"eBay 連運費" if zh else "eBay + ship"}</small><strong>{fmt(total)}</strong><br /><span class="meta">{listing_label}</span></div>"""
        if listing == "bin" or btype == "ASK":
            bid_row = ""
        elif total > bench * 0.9:
            bid_row = ('<tr><th>建議最高出價（9 折）</th><td>現價已高過日本成交價 9 折</td></tr>' if zh else '<tr><th>Suggested max bid (90%)</th><td>Current bid already above 90% of JP Sold</td></tr>')
        else:
            bid_row = (f'<tr><th>建議最高出價（9 折）</th><td>{fmt(bench*0.9)}（連運費）</td></tr>' if zh else f'<tr><th>Suggested max bid (90%)</th><td>{money(bench*0.9)} (incl. shipping)</td></tr>')
        rows = "" if listing == "bin" else f"""
{bid_row}
<tr><th>{"eBay 截標" if zh else "eBay listing ends"}</th><td><span class="ends" data-ends="{esc(ends)}">{"即將截標" if zh else "Ending soon"}</span></td></tr>
<tr><th>{"出價次數" if zh else "Bids"}</th><td>{esc(deal.get('bids_count','—'))}</td></tr>"""
        image = deal.get("image_url") or card["image_url"]
    else:
        pct = None
        desc = (f"{name} 日版 PSA 10 日本市價 {fmt(bench)}"
                f"（SNKRDUNK {'最低掛盤價，未成交' if btype=='ASK' else '最新成交價'}），"
                f"成交紀錄同低水提醒，約每 30 分鐘更新。" if zh else
                f"{name} Japanese PSA 10 Japan Market Price: {money(bench)} "
                f"({'SNKRDUNK ask, not sold' if btype=='ASK' else 'SNKRDUNK sold'}), "
                f"price history and eBay deal alerts from SlabRadar.")
        listing = "none"
        banner = '<div class="banner">' + ('最新掃描暫無低過日本市價嘅現行盤。此頁保留作價錢頁。' if zh else 'No live below-market listing in the latest scan. This page stays live as a price page.') + '</div>'
        ebay = ebay_search_url(card)
        deal_panel = ('<div class="price"><small>eBay</small><strong>—</strong><br /><span class="meta">最新掃描暫無低過日本市價嘅現行盤</span></div>' if zh else '<div class="price"><small>eBay</small><strong>—</strong><br /><span class="meta">No live below-market listing in the latest scan</span></div>')
        rows = ""
        image = card["image_url"]
    # Official card art (verified per card in card_content.json) wins over
    # seller slab photos; cards without it fall back to the eBay image.
    official_image = (content or {}).get("official_image_url") or ""
    image_credit = ""
    if official_image:
        image = official_image
        src_url = (content or {}).get("official_image_source_url") or ""
        src_label = (content or {}).get("official_image_source_label") or "official source"
        credit_text = "官方卡圖來源" if zh else "Official card image"
        image_credit = (f'<p class="img-credit">{credit_text}：<a href="{esc(src_url)}" target="_blank" rel="noopener">{esc(src_label)}</a></p>'
                        if src_url else f'<p class="img-credit">{credit_text}：{esc(src_label)}</p>')
    all_history = history_by_url.get(card["snkr_url"], [])
    history = all_history[:5]
    if history:
        def hamount(h):
            amt = float(h.get('ebay_last_sold_hkd') or 0)
            if str(h.get('outcome', '')).lower() == 'unsold' or amt <= 0:
                return '—'
            return fmt(usd(amt, rate))
        sold_amounts = sorted(float(h['ebay_last_sold_hkd']) for h in all_history
                               if h.get('verified_sold')
                               and str(h.get('outcome', '')).lower() == 'sold'
                               and float(h.get('ebay_last_sold_hkd') or 0) > 0)
        summary = ""
        if sold_amounts:
            n = len(sold_amounts)
            median_hkd = (sold_amounts[n//2] if n % 2 else
                          (sold_amounts[n//2 - 1] + sold_amounts[n//2]) / 2)
            dates = sorted(str(h.get('closed_date') or '') for h in all_history if h.get('closed_date'))
            small = ("樣本少，只作初步參考。" if zh else "Small sample — treat as preliminary.") if n < 3 else ""
            summary = (f'<p class="note">已核實成交 {n} 宗（{dates[0]} 至 {dates[-1]}），中位成交價 {fmt(usd(median_hkd, rate))}。{small}早期紀錄只保存低過日本市價嘅成交，比例會偏高，唔代表之後必然低水。</p>' if zh else
                       f'<p class="note">{n} verified sales ({dates[0]} to {dates[-1]}), median {fmt(usd(median_hkd, rate))}. {small}Early records only kept sales below the Japan reference, so early ratios run high — not a hit-rate guarantee.</p>')
        hrows = "".join(
            f"<tr><td>{esc(h.get('closed_date',''))}</td><td>{hamount(h)}</td>"
            f"<td>{esc(h.get('outcome',''))}</td></tr>" for h in history)
        history_html = f"""<section class="block"><h2>{"近期成交紀錄" if zh else "Recent verified eBay outcomes"}</h2>
{summary}
<p class="note">{"SlabRadar 喺拍賣結標時記錄，係 eBay 結果，唔係日本成交價。" if zh else "Recorded by SlabRadar when auctions closed. These are eBay outcomes, not JP Sold prices."}</p>
<table><tr><th>{"日期" if zh else "Date"}</th><th>{"eBay 連運費" if zh else "eBay total"}</th><th>{"結果" if zh else "Outcome"}</th></tr>{hrows}</table></section>"""
    else:
        history_html = ('<p class="note history-note">成交紀錄：SlabRadar 仲累積緊呢張卡嘅已核實結標紀錄，有紀錄先顯示，唔作假歷史。</p>' if zh else '<p class="note history-note">Price history: SlabRadar is still accumulating verified eBay closing records for this card. Records appear here only when they exist — no invented history.</p>')

    related_html = ""
    if all_cards:
        by_slug = {o["slug"]: o for o in all_cards}
        wanted = (content or {}).get("related_zh" if zh else "related_en") or []
        thematic = [by_slug[s] for s in wanted if s in by_slug and s != card["slug"]]
        if thematic:
            tiles = "".join(card_tile(o, deals_by_url, rate, order=i, heading="h3",
                                      internal_cta=True, jp_by_url=jp_by_url, locale=locale)
                            for i, o in enumerate(thematic[:4]))
            related_html = (f'<section class="block related"><h2>{"相關卡" if zh else "Related cards"}</h2>'
                            f'<div class="grid">{tiles}</div></section>')
        else:
            cands = []
            for other in all_cards:
                if other["slug"] == card["slug"]:
                    continue
                odeal, _ob, obench, _oj, _oa, ototal = card_view(other, deals_by_url, rate, jp_by_url)
                if odeal and obench and ototal:
                    cands.append((ototal / obench, other))
            cands.sort(key=lambda z: z[0])
            tiles = "".join(card_tile(o, deals_by_url, rate, order=i, heading="h3",
                                      internal_cta=True, jp_by_url=jp_by_url, locale=locale)
                            for i, (_r, o) in enumerate(cands[:4]))
            if tiles:
                related_html = (f'<section class="block related"><h2>{"更多低水盤" if zh else "More below-market deals"}</h2>'
                                f'<div class="grid">{tiles}</div></section>')
    canonical = f"{SITE}/{'zh' if zh else 'en'}/cards/{card['slug']}/"
    alternates = ([("en", f"{SITE}/en/cards/{card['slug']}/"), ("zh-Hant", f"{SITE}/zh/cards/{card['slug']}/"), ("x-default", f"{SITE}/en/cards/{card['slug']}/")] if paired else None)
    home_url = f"{SITE}/" if zh else f"{SITE}/en/"
    breadcrumb_ld = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "首頁" if zh else "Home", "item": home_url},
            {"@type": "ListItem", "position": 2, "name": f"{name} PSA 10", "item": canonical},
        ],
    }
    content_html, faqs = content_sections(content, locale, pop)
    ladder_html = price_ladder(locale, bench, total, btype, rate, pop)
    ld = f'<script type="application/ld+json">{json.dumps(breadcrumb_ld, ensure_ascii=False)}</script>'
    if faqs:
        faq_ld = {"@context": "https://schema.org", "@type": "FAQPage",
                  "mainEntity": [{"@type": "Question", "name": q,
                                  "acceptedAnswer": {"@type": "Answer", "text": a}}
                                 for q, a in faqs]}
        ld += f'<script type="application/ld+json">{json.dumps(faq_ld, ensure_ascii=False)}</script>'
    return head(title, desc, canonical, image, extra=ld, alternates=alternates, lang="zh-Hant" if zh else "en") + header(locale, paired_slug=card["slug"] if paired else None) + f"""
<main>
<p class="crumb"><a href="{"／" if False else ("/" if zh else "/en/")}">{"首頁" if zh else "Home"}</a> / {esc(name)} PSA 10</p>
<div class="cardpage">
<div class="bigslab"><img src="{esc(image)}" alt="{esc(name)} Japanese PSA 10 {'official card image' if official_image else 'slab'}, {esc(setname)} {esc(card["card_number"])}" data-fallback-name="{esc(name)}" referrerpolicy="no-referrer" />{image_credit}</div>
<div>
<h1 class="cardtitle">{esc(name)} ({"日版" if zh else esc(setname) + " JP"}) PSA 10</h1>{f'<p class="meta">{esc(card.get("chinese_alias",""))} · {esc(card["english_name"])} · {esc(card["card_number"])}</p>' if zh else ""}{hub_links(card, locale)}
<div class="chips"><span class="chip">{"日版" if zh else "Japanese"}</span><span class="chip">{esc(setname)}</span><span class="chip">{esc(card['card_number'])}</span><span class="chip">PSA 10</span></div>
<div class="prices">
{deal_panel}
<div class="price price-jp"><small>{'日本掛盤價 · 非成交價' if zh and btype=='ASK' else '日本成交價' if zh else 'JP Ask' if btype=='ASK' else 'JP Sold'}</small><strong>{fmt(bench)}</strong>{'<br />' + badge(btype) if btype=='ASK' and not zh else ''}</div>
</div>
{banner}
<div class="cta">
<a class="btn" href="{esc(ebay)}" target="_blank" rel="sponsored noopener" data-track="ebay_click" data-page-type="card" data-slug="{card['slug']}" data-listing="{listing}" data-benchmark="{btype.lower()}">{"去 eBay 睇 ↗" if zh else "View on eBay ↗"}</a>
<a class="btn secondary" href="#alerts">{"設定低水提醒" if zh else "Get price alerts"}</a>
</div>
<table>
<tr><th>{"日本市價來源" if zh else "JP price source"}</th><td><a href="{esc(card['snkr_url'])}" target="_blank" rel="noopener" data-track="snkr_click" data-slug="{card['slug']}" data-benchmark="{btype.lower()}">SNKRDUNK</a> — {('最低掛盤價（未核實）' if btype=='ASK' else '最新成交價') if zh else ('unsold asking price' if btype=='ASK' else 'latest sold price')}</td></tr>
<tr><th>{"日本市價（日圓）" if zh else "JP price in JPY"}</th><td>¥{int(bench_jpy):,}</td></tr>
<tr><th>{"日本市價日期" if zh else "JP price as of"}</th><td>{esc((asof or generated or "")[:10])}</td></tr>
{rows}
<tr><th>{"匯率" if zh else "FX"}</th><td>{'以掃描時匯率換算港幣' if zh else 'JPY → USD at scan time' + (f' (~{rate/jpy_to_hkd:,.1f})' if jpy_to_hkd else '')}</td></tr>
<tr><th>{"最後掃描" if zh else "Last scan"}</th><td><span data-rel-time="{esc(generated)}">{"最近" if zh else "recently"}</span></td></tr>
</table>
<p class="disclosure">{"聯盟披露：上面 eBay 連結係聯盟連結，你經連結購買，SlabRadar 可能收到佣金，你唔使俾多啲。落標前請自行核對 slab、版本同賣家。" if zh else "Affiliate disclosure: the eBay link above is an affiliate link. SlabRadar may earn a commission if you buy, at no extra cost to you. Always verify the slab, edition and seller on eBay before bidding."}</p>
<div class="panel" id="alerts" style="margin-top:22px">
<h2>{"低水提醒" if zh else "Deal alerts"}</h2>
<p class="note">{("而家冇平過日本價 8% 嘅盤。跌到嗰陣 email 你：一口價盤，或者截標前 2 小時仍然低水嘅拍賣。免費追蹤最多 3 張卡，撳確認信先啟動，隨時一撳退訂。" if not deal else "呢張卡出現平過日本市價嘅盤嗰陣 email 通知你：一口價盤，或者截標前 2 小時仍然低水嘅拍賣。免費追蹤最多 3 張卡，撳確認信先啟動，隨時一撳退訂。") if zh else ("No deal at least 8% below the JP price right now — get emailed when one drops: a Buy It Now listing, or an auction still below it within 2 hours of closing. Confirm by email to activate; every alert email has an unsubscribe link." if not deal else "Alerts are live. We scan eBay about every 30 minutes and email you when this card is below the Japan Market Price as a Buy It Now listing, or an auction still below it within 2 hours of closing. Confirm by email to activate; every alert email has an unsubscribe link.")}</p>
{alert_form(card, jp_by_url, rate, locale, bench_usd=bench)}
</div>
</div>
</div>
{content_html}
{ladder_html}
{history_html}
{related_html}
</main>
""" + footer(locale)


def main():
    data = json.loads((ROOT / "deals_data.json").read_text())
    cards = json.loads((ROOT / "en_cards.json").read_text())
    zh_path = ROOT / "zh_cards.json"
    zh_cards = json.loads(zh_path.read_text()) if zh_path.exists() else []
    content_path = ROOT / "card_content.json"
    card_content = json.loads(content_path.read_text()) if content_path.exists() else {}
    pop_path = ROOT / "pop_registry.json"
    pop_registry = json.loads(pop_path.read_text()) if pop_path.exists() else {}
    zh_slugs = {c["slug"] for c in zh_cards}
    en_slugs = {c["slug"] for c in cards}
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

    jp_by_url = freshest_jp_by_url(data)
    en_dir = ROOT / "en"
    (en_dir / "cards").mkdir(parents=True, exist_ok=True)
    (en_dir / "index.html").write_text(home_page(cards, deals_by_url, rate, generated, all_deals=data.get("auction_deals", []), closed=data.get("closed_outcomes", []), jp_by_url=jp_by_url))
    urls = [(f"{SITE}/", generated), (f"{SITE}/en/", generated)]
    for card in cards:
        page_dir = en_dir / "cards" / card["slug"]
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(
            card_page(card, deals_by_url, history_by_url, rate, generated, all_cards=cards, paired=card["slug"] in zh_slugs,
                      jpy_to_hkd=float(data.get("rates", {}).get("jpy_to_hkd") or 0) or None,
                      jp_by_url=jp_by_url, content=card_content.get(card["slug"]),
                      pop=pop_registry.get(card["slug"])))
        # Truthful per-page lastmod: a live deal changes the page every scan;
        # otherwise the page last changed when its JP reference or closing
        # history last changed. Never stamp every URL with today's date.
        dates = [str(card.get("benchmark_asof") or "")[:10]]
        fresh = jp_by_url.get(card["snkr_url"])
        if fresh:
            dates.append(str(fresh["asof"])[:10])
        hist = history_by_url.get(card["snkr_url"], [])
        if hist:
            dates.append(str(hist[0].get("closed_date") or "")[:10])
        if deals_by_url.get(card["snkr_url"]):
            dates.append(str(generated)[:10])
        urls.append((f"{SITE}/en/cards/{card['slug']}/", max(d for d in dates if d)))
    zh_urls = []
    for card in zh_cards:
        page_dir = ROOT / "zh" / "cards" / card["slug"]
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(
            card_page(card, deals_by_url, history_by_url, rate, generated, all_cards=zh_cards,
                      jpy_to_hkd=float(data.get("rates", {}).get("jpy_to_hkd") or 0) or None,
                      jp_by_url=jp_by_url, locale="zh", paired=card["slug"] in en_slugs,
                      content=card_content.get(card["slug"]),
                      pop=pop_registry.get(card["slug"])))
        dates = [str(card.get("benchmark_asof") or "")[:10]]
        fresh = jp_by_url.get(card["snkr_url"])
        if fresh:
            dates.append(str(fresh["asof"])[:10])
        hist = history_by_url.get(card["snkr_url"], [])
        if hist:
            dates.append(str(hist[0].get("closed_date") or "")[:10])
        if deals_by_url.get(card["snkr_url"]):
            dates.append(str(generated)[:10])
        zh_urls.append((f"{SITE}/zh/cards/{card['slug']}/", max(d for d in dates if d)))
    hub_urls = []
    for hub in HUBS:
        page_dir = ROOT / "en" / "hubs" / hub[0]
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(hub_page(hub, cards, zh_cards, deals_by_url, rate, generated, jp_by_url))
        hub_urls.append((f"{SITE}/en/hubs/{hub[0]}/", str(generated)[:10]))
    fallback = (generated or datetime.now(timezone.utc).isoformat())[:10]
    # Sitemap index: sitemap.xml -> sitemap-core.xml (home pages) +
    # sitemap-en-cards.xml (the 20 curated card pages). Only canonical,
    # indexable URLs; lastmod is the truthful per-page change date above.
    def urlset(entries):
        lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                 '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for url, changed in entries:
            lines.append(f"  <url><loc>{url}</loc><lastmod>{str(changed or fallback)[:10]}</lastmod></url>")
        lines.append("</urlset>")
        return "\n".join(lines) + "\n"
    core, en_cards = urls[:2], urls[2:]
    (ROOT / "sitemap-core.xml").write_text(urlset(core))
    (ROOT / "sitemap-en-cards.xml").write_text(urlset(en_cards))
    (ROOT / "sitemap-zh-cards.xml").write_text(urlset(zh_urls))
    (ROOT / "sitemap-hubs.xml").write_text(urlset(hub_urls))
    def child_lastmod(entries):
        return max(str(c or fallback)[:10] for _u, c in entries)
    index = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
             f"  <sitemap><loc>{SITE}/sitemap-core.xml</loc><lastmod>{child_lastmod(core)}</lastmod></sitemap>",
             f"  <sitemap><loc>{SITE}/sitemap-en-cards.xml</loc><lastmod>{child_lastmod(en_cards)}</lastmod></sitemap>",
             f"  <sitemap><loc>{SITE}/sitemap-zh-cards.xml</loc><lastmod>{child_lastmod(zh_urls)}</lastmod></sitemap>",
             f"  <sitemap><loc>{SITE}/sitemap-hubs.xml</loc><lastmod>{child_lastmod(hub_urls)}</lastmod></sitemap>",
             "</sitemapindex>"]
    (ROOT / "sitemap.xml").write_text("\n".join(index) + "\n")
    (ROOT / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    print(f"Generated /en/ home + {len(cards)} EN + {len(zh_cards)} ZH card pages + {len(HUBS)} hubs + sitemap index "
          f"({len(core)} core + {len(en_cards)} EN + {len(zh_urls)} ZH + {len(hub_urls)} hub URLs)")


if __name__ == "__main__":
    main()
